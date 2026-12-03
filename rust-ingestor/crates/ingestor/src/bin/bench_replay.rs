use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::{SystemTime, UNIX_EPOCH};

use clap::Parser;
use serde::Serialize;
use serde_json::Value;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader as TokioBufReader};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::Mutex;

#[derive(Parser, Debug)]
#[command(
    name = "bench_replay",
    about = "Local HTTP/1.1 keep-alive replay server for benchmarks"
)]
struct Cli {
    #[arg(long, default_value = "127.0.0.1:18080")]
    listen: String,

    #[arg(long, default_value = "data/bench/corpus/vtex-heavy.jsonl")]
    vtex_corpus: PathBuf,

    #[arg(long, default_value = "data/bench/corpus/tottus-ssr.jsonl")]
    tottus_corpus: PathBuf,

    #[arg(long, default_value_t = 2500)]
    vtex_query_total: usize,

    #[arg(long, default_value_t = 25000)]
    tottus_total: usize,
}

#[derive(Debug, Default, Clone, Serialize)]
struct JitterClientRecord {
    attempts: usize,
    timestamps_ms: Vec<u128>,
}

struct AppState {
    vtex_seeds: Vec<Value>,
    tottus_seeds: Vec<Value>,
    vtex_query_total: usize,
    tottus_total: usize,
    jitter: Mutex<HashMap<String, JitterClientRecord>>,
}

fn now_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn load_jsonl(path: &PathBuf) -> anyhow::Result<Vec<Value>> {
    let file = File::open(path)?;
    let reader = BufReader::new(file);
    let mut out = Vec::new();
    for line in reader.lines() {
        let line = line?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        out.push(serde_json::from_str::<Value>(trimmed)?);
    }
    Ok(out)
}

fn parse_query_params(query: &str) -> HashMap<String, String> {
    let mut map = HashMap::new();
    for pair in query.split('&') {
        if pair.is_empty() {
            continue;
        }
        let mut parts = pair.splitn(2, '=');
        let k = parts.next().unwrap_or("");
        let v = parts.next().unwrap_or("");
        map.insert(k.to_string(), v.to_string());
    }
    map
}

fn mutate_vtex_product(seed: &Value, global_idx: usize) -> Value {
    if global_idx < 2000 {
        return seed.clone();
    }
    let mut val = seed.clone();
    if let Some(obj) = val.as_object_mut() {
        obj.insert(
            "productId".to_string(),
            Value::String(format!("bench-p-{global_idx}")),
        );
        obj.insert(
            "PriceToken".to_string(),
            Value::String(format!("tok-{global_idx}")),
        );
        if let Some(Value::Array(items)) = obj.get_mut("items") {
            for (s_idx, item) in items.iter_mut().enumerate() {
                if let Some(item_obj) = item.as_object_mut() {
                    item_obj.insert(
                        "itemId".to_string(),
                        Value::String(format!("bench-sku-{global_idx}-{s_idx}")),
                    );
                    item_obj.insert(
                        "ean".to_string(),
                        Value::String(format!("{:013}", 7750000000000u64 + global_idx as u64)),
                    );
                }
            }
        }
    }
    val
}

fn mutate_tottus_item(seed: &Value, global_idx: usize) -> Value {
    if global_idx < 2000 {
        return seed.clone();
    }
    let mut val = seed.clone();
    if let Some(obj) = val.as_object_mut() {
        let pid = format!("tottus-bench-{global_idx}");
        obj.insert("productId".to_string(), Value::String(pid.clone()));
        obj.insert("skuId".to_string(), Value::String(pid));
        obj.insert(
            "ean".to_string(),
            Value::String(format!("{:013}", 7790000000000u64 + global_idx as u64)),
        );
    }
    val
}

async fn handle_connection(stream: TcpStream, state: Arc<AppState>) {
    let (reader_half, mut writer_half) = stream.into_split();
    let mut reader = TokioBufReader::new(reader_half);
    let mut line = String::new();

    loop {
        line.clear();
        let n = match reader.read_line(&mut line).await {
            Ok(n) => n,
            Err(_) => break,
        };
        if n == 0 {
            break;
        }
        let req_line = line.trim_end_matches(&['\r', '\n'][..]);
        if req_line.is_empty() {
            continue;
        }
        let mut parts = req_line.split_whitespace();
        let _method = parts.next().unwrap_or("GET");
        let target = parts.next().unwrap_or("/").to_string();

        // Drain headers
        loop {
            line.clear();
            match reader.read_line(&mut line).await {
                Ok(0) | Err(_) => return,
                Ok(_) => {
                    if line == "\r\n" || line == "\n" {
                        break;
                    }
                }
            }
        }

        let (path, query) = match target.split_once('?') {
            Some((p, q)) => (p, q),
            None => (target.as_str(), ""),
        };
        let params = parse_query_params(query);

        // We need a mutable TcpStream for write_response; reunite or write directly to writer_half.
        // Using writer_half directly:
        type HttpResp = (
            u16,
            &'static str,
            &'static str,
            Vec<(&'static str, String)>,
            Vec<u8>,
        );
        let (status, reason, ctype, extra, body): HttpResp = if path == "/fault/jitter/stats" {
            let guard = state.jitter.lock().await;
            let body = serde_json::to_vec(&*guard).unwrap_or_else(|_| b"{}".to_vec());
            (200, "OK", "application/json", vec![], body)
        } else if let Some(client_id) = path.strip_prefix("/fault/jitter/") {
            let fail_status: u16 = params
                .get("status")
                .and_then(|s| s.parse().ok())
                .unwrap_or(429);
            let failures: usize = params
                .get("failures")
                .and_then(|s| s.parse().ok())
                .unwrap_or(2);
            let retry_after = params.get("retry_after").cloned();

            let mut guard = state.jitter.lock().await;
            let rec = guard.entry(client_id.to_string()).or_default();
            rec.attempts += 1;
            rec.timestamps_ms.push(now_ms());
            if rec.attempts <= failures {
                let mut hdrs = Vec::new();
                if let Some(ra) = retry_after {
                    hdrs.push(("Retry-After", ra));
                }
                (
                    fail_status,
                    "Too Many Requests",
                    "application/json",
                    hdrs,
                    b"{\"error\":\"injected\"}".to_vec(),
                )
            } else {
                (
                    200,
                    "OK",
                    "application/json",
                    vec![],
                    b"{\"ok\":true}".to_vec(),
                )
            }
        } else if path.starts_with("/api/catalog_system/pub/products/search") {
            let from: usize = params
                .get("_from")
                .and_then(|s| s.parse().ok())
                .unwrap_or(0);
            let to: usize = params
                .get("_to")
                .and_then(|s| s.parse().ok())
                .unwrap_or(from + 49);
            let q_offset: usize = params
                .get("fq")
                .and_then(|fq| fq.strip_prefix("C:/"))
                .and_then(|s| s.strip_suffix('/'))
                .and_then(|q| q.strip_prefix("bench-"))
                .and_then(|n| n.parse::<usize>().ok())
                .unwrap_or(0)
                * state.vtex_query_total;

            let total = state.vtex_query_total;
            let mut items = Vec::new();
            if from < total && !state.vtex_seeds.is_empty() {
                let end = to.min(total - 1);
                for i in from..=end {
                    let global_idx = q_offset + i;
                    let seed = &state.vtex_seeds[global_idx % state.vtex_seeds.len()];
                    items.push(mutate_vtex_product(seed, global_idx));
                }
            }
            let actual_to = if items.is_empty() {
                from
            } else {
                from + items.len() - 1
            };
            let body = serde_json::to_vec(&items).unwrap_or_else(|_| b"[]".to_vec());
            (
                200,
                "OK",
                "application/json",
                vec![("resources", format!("{from}-{actual_to}/{total}"))],
                body,
            )
        } else if path.starts_with("/tottus-pe/category/") || path.starts_with("/tottus-pe/search")
        {
            let page: usize = params.get("page").and_then(|s| s.parse().ok()).unwrap_or(1);
            let per_page = 48usize;
            let total = state.tottus_total;
            let start = page.saturating_sub(1) * per_page;
            let mut results = Vec::new();
            if start < total && !state.tottus_seeds.is_empty() {
                let end = (start + per_page).min(total);
                for i in start..end {
                    let seed = &state.tottus_seeds[i % state.tottus_seeds.len()];
                    results.push(mutate_tottus_item(seed, i));
                }
            }
            let next_data = serde_json::json!({
                "props": {
                    "pageProps": {
                        "results": results,
                        "pagination": {
                            "count": total,
                            "perPage": per_page,
                            "currentPage": page
                        }
                    }
                }
            });
            let html = format!(
                    "<!DOCTYPE html><html><head></head><body><script id=\"__NEXT_DATA__\" type=\"application/json\">{}</script></body></html>",
                    next_data
                );
            (
                200,
                "OK",
                "text/html; charset=utf-8",
                vec![],
                html.into_bytes(),
            )
        } else {
            (
                404,
                "Not Found",
                "text/plain",
                vec![],
                b"not found".to_vec(),
            )
        };

        let mut head = format!(
            "HTTP/1.1 {status} {reason}\r\nContent-Type: {ctype}\r\nContent-Length: {}\r\nConnection: keep-alive\r\n",
            body.len()
        );
        for (k, v) in extra {
            head.push_str(&format!("{k}: {v}\r\n"));
        }
        head.push_str("\r\n");
        if writer_half.write_all(head.as_bytes()).await.is_err() {
            break;
        }
        if writer_half.write_all(&body).await.is_err() {
            break;
        }
        if writer_half.flush().await.is_err() {
            break;
        }
    }
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let cli = Cli::parse();
    let vtex_seeds = load_jsonl(&cli.vtex_corpus)?;
    let tottus_seeds = load_jsonl(&cli.tottus_corpus)?;
    let state = Arc::new(AppState {
        vtex_seeds,
        tottus_seeds,
        vtex_query_total: cli.vtex_query_total,
        tottus_total: cli.tottus_total,
        jitter: Mutex::new(HashMap::new()),
    });

    let listener = TcpListener::bind(&cli.listen).await?;
    eprintln!("bench_replay listening on http://{}", cli.listen);
    loop {
        let (stream, _) = listener.accept().await?;
        let _ = stream.set_nodelay(true);
        let st = Arc::clone(&state);
        tokio::spawn(async move {
            handle_connection(stream, st).await;
        });
    }
}
