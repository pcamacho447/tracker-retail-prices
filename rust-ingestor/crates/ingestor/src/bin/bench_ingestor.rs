use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use anyhow::{bail, Context};
use clap::Parser;
use ingestor::adapter::RetailerAdapter;
use ingestor::adapters::falabella::FalabellaListingAdapter;
use ingestor::adapters::vtex::{VtexAdapter, VtexRetailer};
use ingestor::http::RateLimitedHttpClient;
use ingestor::runner::{run_ingest, IngestConfig};
use tokio::sync::Barrier;

#[derive(Parser, Debug)]
#[command(
    name = "bench_ingestor",
    about = "Local loopback benchmark runner & jitter-storm verifier"
)]
struct Cli {
    #[arg(long, default_value = "http://127.0.0.1:18080")]
    base_url: String,

    #[arg(long, default_value = "wong")]
    retailer: String,

    #[arg(long, default_value = "bench-0")]
    categories: String,

    #[arg(long, default_value_t = 50)]
    page_size: usize,

    #[arg(long, default_value_t = 50)]
    max_pages: usize,

    #[arg(long, default_value = "data/bench/runs/default")]
    output_dir: PathBuf,

    #[arg(long, default_value_t = 10000)]
    rps: u32,

    #[arg(long, default_value_t = false)]
    jitter_storm: bool,
}

fn validate_loopback_url(url: &str) -> anyhow::Result<()> {
    let ok = url.starts_with("http://127.0.0.1:")
        || url.starts_with("http://localhost:")
        || url.starts_with("http://[::1]:");
    if !ok {
        bail!(
            "SECURITY GUARD (Rule 4): --base-url must be loopback (http://127.0.0.1:*, http://localhost:*, or http://[::1]:*), got: {url}"
        );
    }
    Ok(())
}

async fn run_jitter_storm(base_url: &str) -> anyhow::Result<()> {
    const CLIENTS: usize = 24;
    const BASE_BACKOFF_MS: u64 = 200;
    const FAILURES: usize = 2;
    // With 2 failures and exponential backoff (200ms * 2^0 + 200ms * 2^1 = 600ms)
    // Minimum floor for attempt 1 + attempt 2 is 200ms + 400ms = 600ms
    let floor_ms: f64 = (BASE_BACKOFF_MS + BASE_BACKOFF_MS * 2) as f64;

    let barrier = Arc::new(Barrier::new(CLIENTS));
    let mut handles = Vec::with_capacity(CLIENTS);

    for i in 0..CLIENTS {
        let b = Arc::clone(&barrier);
        let url = format!(
            "{}/fault/jitter/client-{i}?status=429&failures={FAILURES}",
            base_url.trim_end_matches('/')
        );
        handles.push(tokio::spawn(async move {
            let rps = std::num::NonZeroU32::new(10_000).context("rps must be > 0")?;
            let client = RateLimitedHttpClient::with_config(
                rps,
                4,
                BASE_BACKOFF_MS,
                Duration::from_secs(10),
            )?;
            b.wait().await;
            let t0 = tokio::time::Instant::now();
            let resp = client.get_text(&url).await?;
            let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
            anyhow::ensure!(resp.status == 200, "expected 200, got {}", resp.status);
            Ok::<f64, anyhow::Error>(elapsed_ms)
        }));
    }

    let mut elapsed_list = Vec::with_capacity(CLIENTS);
    for h in handles {
        let ms = h.await.context("jitter task panicked")??;
        elapsed_list.push(ms);
    }

    let min_ms = elapsed_list.iter().copied().fold(f64::INFINITY, f64::min);
    let max_ms = elapsed_list.iter().copied().fold(0.0_f64, f64::max);
    let mean_ms = elapsed_list.iter().sum::<f64>() / elapsed_list.len() as f64;
    let variance = elapsed_list
        .iter()
        .map(|x| (x - mean_ms).powi(2))
        .sum::<f64>()
        / elapsed_list.len() as f64;
    let stddev_ms = variance.sqrt();

    // Check 10ms sliding window concentration
    let mut sorted = elapsed_list.clone();
    sorted.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mut max_in_10ms_window = 0usize;
    for (idx, &start_t) in sorted.iter().enumerate() {
        let count = sorted[idx..]
            .iter()
            .take_while(|&&t| t <= start_t + 10.0)
            .count();
        if count > max_in_10ms_window {
            max_in_10ms_window = count;
        }
    }
    let max_window_pct = (max_in_10ms_window as f64) / (CLIENTS as f64);

    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "clients": CLIENTS,
            "floor_ms": floor_ms,
            "min_ms": min_ms,
            "mean_ms": mean_ms,
            "max_ms": max_ms,
            "stddev_ms": stddev_ms,
            "stddev_ratio": stddev_ms / floor_ms,
            "max_in_10ms_window": max_in_10ms_window,
            "max_window_pct": max_window_pct,
        }))?
    );

    anyhow::ensure!(
        min_ms >= floor_ms - 5.0,
        "floor violation: min_ms={min_ms:.2} < floor_ms-5={:.2}",
        floor_ms - 5.0
    );
    anyhow::ensure!(
        stddev_ms > 0.04 * floor_ms,
        "insufficient jitter: stddev_ms={stddev_ms:.2} <= 0.04*floor_ms={:.2}",
        0.04 * floor_ms
    );
    anyhow::ensure!(
        max_window_pct <= 0.40,
        "thundering herd detected: {max_in_10ms_window}/{CLIENTS} ({:.1}%) in 10ms window",
        max_window_pct * 100.0
    );

    Ok(())
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let cli = Cli::parse();
    validate_loopback_url(&cli.base_url)?;

    if cli.jitter_storm {
        return run_jitter_storm(&cli.base_url).await;
    }

    let rps = std::num::NonZeroU32::new(cli.rps).context("rps must be > 0")?;
    let http = Arc::new(RateLimitedHttpClient::with_config(
        rps,
        2,
        50,
        Duration::from_secs(30),
    )?);

    let adapter: Box<dyn RetailerAdapter> = match cli.retailer.as_str() {
        "wong" => Box::new(VtexAdapter::with_base_url(
            VtexRetailer::Wong,
            cli.base_url.clone(),
            Arc::clone(&http),
        )),
        "metro" => Box::new(VtexAdapter::with_base_url(
            VtexRetailer::Metro,
            cli.base_url.clone(),
            Arc::clone(&http),
        )),
        "plazavea" => Box::new(VtexAdapter::with_base_url(
            VtexRetailer::PlazaVea,
            cli.base_url.clone(),
            Arc::clone(&http),
        )),
        "tottus" => Box::new(FalabellaListingAdapter::with_base_url(
            cli.base_url.clone(),
            Arc::clone(&http),
        )),
        other => bail!("unsupported retailer: {other}"),
    };

    let categories: Vec<String> = cli
        .categories
        .split(',')
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();

    let ingest_cfg = IngestConfig {
        retailer: cli.retailer,
        categories,
        page_size: cli.page_size,
        max_pages: cli.max_pages,
        output_dir: cli.output_dir,
        resume: false,
        market_id: "PE".to_string(),
        postal_code: None,
    };

    let _ = Duration::from_millis(0);
    let metrics = run_ingest(adapter.as_ref(), &http, &ingest_cfg).await?;
    println!("{}", serde_json::to_string_pretty(&metrics)?);
    Ok(())
}
