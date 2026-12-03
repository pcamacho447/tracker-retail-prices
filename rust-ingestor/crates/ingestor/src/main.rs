#![allow(
    clippy::missing_errors_doc,
    clippy::missing_panics_doc,
    clippy::too_many_lines
)]

use std::path::PathBuf;
use std::sync::Arc;

use anyhow::bail;
use clap::{Parser, ValueEnum};

use ingestor::adapter::RetailerAdapter;
use ingestor::adapters::falabella::FalabellaListingAdapter;
use ingestor::adapters::vtex::{VtexAdapter, VtexRetailer};
use ingestor::domain::normalize_opt_string;
use ingestor::http::{RateLimitedHttpClient, DEFAULT_USER_AGENT};
use ingestor::runner::{run_ingest, IngestConfig};

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum RetailerArg {
    #[value(name = "plazavea")]
    PlazaVea,
    #[value(name = "metro")]
    Metro,
    #[value(name = "wong")]
    Wong,
    #[value(name = "tottus")]
    Tottus,
}

impl RetailerArg {
    #[must_use]
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::PlazaVea => "plazavea",
            Self::Metro => "metro",
            Self::Wong => "wong",
            Self::Tottus => "tottus",
        }
    }
}

#[derive(Debug, Parser)]
#[command(
    name = "ingestor",
    version,
    about = "Retail Pricing Intelligence Peru (E1) multi-retailer Bronze ingestor"
)]
pub struct Cli {
    #[arg(long, value_enum)]
    pub retailer: RetailerArg,

    #[arg(
        long,
        value_delimiter = ',',
        conflicts_with = "categories_file",
        required_unless_present_any = ["categories_file", "discover_categories"]
    )]
    pub categories: Vec<String>,

    #[arg(long, conflicts_with = "categories")]
    pub categories_file: Option<PathBuf>,

    #[arg(long)]
    pub discover_categories: Option<PathBuf>,

    #[arg(long, default_value_t = 3)]
    pub discover_levels: u8,

    #[arg(long, requires = "discover_categories")]
    pub scope_file: Option<PathBuf>,

    #[arg(long, default_value_t = 20)]
    pub page_size: usize,

    #[arg(long, default_value_t = 2)]
    pub max_pages: usize,

    #[arg(long, default_value = "data/bronze")]
    pub output_dir: PathBuf,

    #[arg(long, default_value_t = false)]
    pub resume: bool,

    #[arg(long, default_value = "PE")]
    pub market_id: String,

    /// Requested postal code recorded in run metrics for traceability; only sent and stamped on Bronze rows when the adapter supports geo context (applies_geo_context)
    #[arg(long)]
    pub postal_code: Option<String>,

    #[arg(long, default_value_t = false)]
    pub enrich_tottus_pdp: bool,

    #[arg(long, default_value_t = 250)]
    pub max_pdp_requests: usize,

    #[arg(long, default_value = "state/tottus_ean_cache.json")]
    pub tottus_ean_cache: PathBuf,

    #[arg(long)]
    pub user_agent: Option<String>,
}

pub fn build_adapter(
    retailer: RetailerArg,
    http: Arc<RateLimitedHttpClient>,
) -> Box<dyn RetailerAdapter> {
    match retailer {
        RetailerArg::PlazaVea => Box::new(VtexAdapter::new(VtexRetailer::PlazaVea, http)),
        RetailerArg::Metro => Box::new(VtexAdapter::new(VtexRetailer::Metro, http)),
        RetailerArg::Wong => Box::new(VtexAdapter::new(VtexRetailer::Wong, http)),
        RetailerArg::Tottus => Box::new(FalabellaListingAdapter::new_tottus(http)),
    }
}

pub fn build_adapter_for_cli(
    cli: &Cli,
    http: Arc<RateLimitedHttpClient>,
) -> Box<dyn RetailerAdapter> {
    match cli.retailer {
        RetailerArg::Tottus => {
            let cache_path = (!cli.tottus_ean_cache.as_os_str().is_empty())
                .then(|| cli.tottus_ean_cache.clone());
            Box::new(
                FalabellaListingAdapter::new_tottus_with_enrichment(
                    http,
                    cli.enrich_tottus_pdp,
                    cache_path,
                )
                .with_max_pdp_requests(cli.max_pdp_requests),
            )
        }
        other => build_adapter(other, http),
    }
}

pub fn cli_to_config(cli: &Cli) -> anyhow::Result<IngestConfig> {
    if cli.enrich_tottus_pdp && cli.max_pdp_requests == 0 {
        bail!("--max-pdp-requests must be > 0 when --enrich-tottus-pdp is enabled");
    }
    if cli.discover_categories.is_some() && cli.retailer == RetailerArg::Tottus {
        bail!("Tottus catalog is configured manually in config/catalog/tottus.json");
    }

    let categories: Vec<String> = if let Some(path) = &cli.categories_file {
        let plan = ingestor::catalog::load_catalog_plan(path, cli.retailer.as_str())?;
        plan.queries.into_iter().map(|q| q.query).collect()
    } else {
        cli.categories
            .iter()
            .filter_map(|c| normalize_opt_string(Some(c)))
            .collect()
    };

    if categories.is_empty() && cli.discover_categories.is_none() {
        bail!("--categories or --categories-file must contain at least one non-empty category or query");
    }
    if cli.page_size == 0 {
        bail!("--page-size must be greater than 0");
    }
    if cli.max_pages == 0 {
        bail!("--max-pages must be greater than 0");
    }
    let market_id = cli.market_id.trim();
    if market_id.is_empty() {
        bail!("--market-id must not be empty");
    }

    Ok(IngestConfig {
        retailer: cli.retailer.as_str().to_string(),
        categories,
        page_size: cli.page_size,
        max_pages: cli.max_pages,
        output_dir: cli.output_dir.clone(),
        resume: cli.resume,
        market_id: market_id.to_string(),
        postal_code: normalize_opt_string(cli.postal_code.as_deref()),
    })
}

#[must_use]
pub fn exit_code_for_status(status: &str) -> u8 {
    if status == "blocked" {
        3
    } else if status == "partial_error" {
        2
    } else {
        0
    }
}

#[must_use]
pub fn exit_code_for_error(err: &anyhow::Error, default: u8) -> u8 {
    if ingestor::http::blocking_status(err).is_some() {
        3
    } else {
        default
    }
}

#[must_use]
pub fn exit_code_for_ingest_error(err: &anyhow::Error) -> u8 {
    if ingestor::runner::is_retailer_blocked(err) {
        3
    } else {
        2
    }
}

async fn run_cli() -> anyhow::Result<u8> {
    let cli = Cli::parse();
    let config = cli_to_config(&cli)?;
    let user_agent = cli.user_agent.as_deref().unwrap_or(DEFAULT_USER_AGENT);
    let http = Arc::new(RateLimitedHttpClient::with_user_agent(user_agent)?);

    if let Some(out_path) = &cli.discover_categories {
        let vtex_retailer = match cli.retailer {
            RetailerArg::PlazaVea => VtexRetailer::PlazaVea,
            RetailerArg::Metro => VtexRetailer::Metro,
            RetailerArg::Wong => VtexRetailer::Wong,
            RetailerArg::Tottus => {
                bail!("Tottus catalog is configured manually in config/catalog/tottus.json");
            }
        };
        let scope = match &cli.scope_file {
            Some(path) => Some(ingestor::catalog::load_scope(path, cli.retailer.as_str())?),
            None => None,
        };
        let adapter = VtexAdapter::new(vtex_retailer, http.clone());
        let plan = ingestor::catalog::discover_vtex(
            &adapter,
            &http,
            cli.discover_levels,
            scope.as_deref(),
        )
        .await?;
        ingestor::catalog::write_catalog_plan(out_path, &plan)?;

        let queries_count = plan.queries.len();
        let checks_count = plan.checks.len();
        let checks_with_total = plan.checks.iter().filter(|c| c.total.is_some()).count();
        let requests_ok = plan
            .discovery_requests
            .unwrap_or(1 + checks_with_total as u64);
        println!(
            "queries={queries_count} slices={queries_count} checks={checks_count} checks_with_total={checks_with_total} requests_ok={requests_ok}"
        );
        return Ok(0);
    }

    let adapter = build_adapter_for_cli(&cli, http.clone());

    match run_ingest(adapter.as_ref(), &http, &config).await {
        Ok(metrics) => {
            println!("{}", serde_json::to_string_pretty(&metrics)?);
            Ok(exit_code_for_status(&metrics.status))
        }
        Err(err) => {
            eprintln!("{err:#}");
            Ok(exit_code_for_ingest_error(&err))
        }
    }
}

#[tokio::main]
async fn main() -> std::process::ExitCode {
    tracing_subscriber::fmt()
        .json()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();

    match run_cli().await {
        Ok(code) => std::process::ExitCode::from(code),
        Err(err) => {
            eprintln!("{err:#}");
            std::process::ExitCode::from(exit_code_for_error(&err, 1))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cli_parses_required_and_optional_flags() {
        let cli = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "lacteos, abarrotes",
            "--page-size",
            "15",
            "--max-pages",
            "3",
            "--output-dir",
            "/tmp/bronze",
            "--resume",
            "--market-id",
            "PE",
            "--postal-code",
            "150101",
        ])
        .unwrap();

        let cfg = cli_to_config(&cli).unwrap();
        assert_eq!(cfg.retailer, "plazavea");
        assert_eq!(cfg.categories, vec!["lacteos", "abarrotes"]);
        assert_eq!(cfg.page_size, 15);
        assert_eq!(cfg.max_pages, 3);
        assert_eq!(cfg.output_dir, PathBuf::from("/tmp/bronze"));
        assert!(cfg.resume);
        assert_eq!(cfg.market_id, "PE");
        assert_eq!(cfg.postal_code.as_deref(), Some("150101"));
    }

    #[test]
    fn cli_uses_expected_defaults() {
        let cli =
            Cli::try_parse_from(["ingestor", "--retailer", "tottus", "--categories", "leche"])
                .unwrap();
        let cfg = cli_to_config(&cli).unwrap();
        assert_eq!(cfg.retailer, "tottus");
        assert_eq!(cfg.page_size, 20);
        assert_eq!(cfg.max_pages, 2);
        assert_eq!(cfg.output_dir, PathBuf::from("data/bronze"));
        assert!(!cfg.resume);
        assert_eq!(cfg.market_id, "PE");
        assert_eq!(cfg.postal_code, None);
    }

    #[test]
    fn build_adapter_instantiates_all_four_retailers() {
        let http = Arc::new(RateLimitedHttpClient::new().unwrap());
        assert_eq!(
            build_adapter(RetailerArg::PlazaVea, http.clone()).retailer_slug(),
            "plazavea"
        );
        assert_eq!(
            build_adapter(RetailerArg::Metro, http.clone()).retailer_slug(),
            "metro"
        );
        assert_eq!(
            build_adapter(RetailerArg::Wong, http.clone()).retailer_slug(),
            "wong"
        );
        assert_eq!(
            build_adapter(RetailerArg::Tottus, http).retailer_slug(),
            "tottus"
        );
    }

    #[test]
    fn cli_rejects_zero_max_pages_and_blank_market_id() {
        let zero_pages = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "lacteos",
            "--max-pages",
            "0",
        ])
        .unwrap();
        assert!(cli_to_config(&zero_pages).is_err());

        let blank_market = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "lacteos",
            "--market-id",
            "   ",
        ])
        .unwrap();
        assert!(cli_to_config(&blank_market).is_err());
    }

    #[test]
    fn cli_parses_tottus_enrichment_flags_and_builds_adapter() {
        let default_cli =
            Cli::try_parse_from(["ingestor", "--retailer", "tottus", "--categories", "leche"])
                .unwrap();
        assert!(!default_cli.enrich_tottus_pdp);
        assert_eq!(default_cli.max_pdp_requests, 250);
        assert_eq!(
            default_cli.tottus_ean_cache,
            PathBuf::from("state/tottus_ean_cache.json")
        );

        let enriched_cli = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "tottus",
            "--categories",
            "leche,abarrotes",
            "--enrich-tottus-pdp",
            "--max-pdp-requests",
            "40",
            "--tottus-ean-cache",
            "/tmp/custom_tottus_cache.json",
        ])
        .unwrap();
        assert!(enriched_cli.enrich_tottus_pdp);
        assert_eq!(enriched_cli.max_pdp_requests, 40);

        let zero_budget_cli = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "tottus",
            "--categories",
            "leche",
            "--enrich-tottus-pdp",
            "--max-pdp-requests",
            "0",
        ])
        .unwrap();
        assert!(cli_to_config(&zero_budget_cli).is_err());
        assert_eq!(
            enriched_cli.tottus_ean_cache,
            PathBuf::from("/tmp/custom_tottus_cache.json")
        );

        let http = Arc::new(RateLimitedHttpClient::new().unwrap());
        let adapter = build_adapter_for_cli(&enriched_cli, http);
        assert_eq!(adapter.retailer_slug(), "tottus");
    }

    #[test]
    fn postal_code_help_explains_geo_context_gating() {
        use clap::CommandFactory;
        let help = Cli::command().render_long_help().to_string();
        assert!(help.contains("--postal-code"));
        assert!(help.contains("applies_geo_context"));
        assert!(help.contains("traceability"));
    }

    #[test]
    fn cli_parses_optional_user_agent() {
        let with_ua = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "lacteos",
            "--user-agent",
            "x/1",
        ])
        .unwrap();
        assert_eq!(with_ua.user_agent.as_deref(), Some("x/1"));

        let without_ua = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "lacteos",
        ])
        .unwrap();
        assert_eq!(without_ua.user_agent, None);
    }

    #[test]
    fn cli_accepts_categories_file_instead_of_categories() {
        let dir = tempfile::tempdir().unwrap();
        let plan_path = dir.path().join("plan.json");
        let plan = ingestor::catalog::CatalogPlan {
            retailer: "plazavea".to_string(),
            generated_at: chrono::Utc::now(),
            source: "test".to_string(),
            queries: vec![ingestor::catalog::CatalogQuery {
                query: "C:/1/".to_string(),
                label: "Lácteos".to_string(),
            }],
            checks: vec![],
            discovery_requests: None,
        };
        ingestor::catalog::write_catalog_plan(&plan_path, &plan).unwrap();

        let cli = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories-file",
            plan_path.to_str().unwrap(),
        ])
        .unwrap();
        let cfg = cli_to_config(&cli).unwrap();
        assert_eq!(cfg.categories, vec!["C:/1/"]);
    }

    #[test]
    fn cli_rejects_categories_with_categories_file() {
        let res = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "C:/1/",
            "--categories-file",
            "/tmp/plan.json",
        ]);
        assert!(res.is_err());
    }

    #[test]
    fn cli_rejects_discover_for_tottus() {
        let cli = Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "tottus",
            "--discover-categories",
            "/tmp/out.json",
        ])
        .unwrap();
        let err = cli_to_config(&cli).unwrap_err().to_string();
        assert!(err.contains("Tottus catalog is configured manually in config/catalog/tottus.json"));
    }

    #[test]
    fn exit_code_for_status_cases() {
        assert_eq!(exit_code_for_status("partial_error"), 2);
        assert_eq!(exit_code_for_status("success"), 0);
        assert_eq!(exit_code_for_status("truncated"), 0);
    }

    #[test]
    fn exit_code_for_status_maps_blocked_to_3() {
        assert_eq!(exit_code_for_status("blocked"), 3);
    }

    #[test]
    fn exit_code_for_error_uses_3_for_blocking_errors() {
        let err_403 = anyhow::Error::new(ingestor::http::HttpStatusError {
            url: "https://example.com".to_string(),
            status: 403,
            retries: None,
            body_snippet: "forbidden".to_string(),
        });
        assert_eq!(exit_code_for_error(&err_403, 1), 3);
        assert_eq!(exit_code_for_error(&err_403, 2), 3);

        let err_generic = anyhow::anyhow!("some generic error");
        assert_eq!(exit_code_for_error(&err_generic, 1), 1);
        assert_eq!(exit_code_for_error(&err_generic, 2), 2);
    }

    #[test]
    fn exit_code_for_ingest_error_is_3_only_when_retailer_blocked() {
        use ingestor::http::HttpStatusError;
        use ingestor::runner::RetailerBlocked;

        let status_err = anyhow::Error::new(HttpStatusError {
            url: "https://example.com".to_string(),
            status: 403,
            retries: None,
            body_snippet: "forbidden".to_string(),
        });
        assert_eq!(exit_code_for_ingest_error(&status_err), 2);

        let blocked_err = status_err.context(RetailerBlocked { consecutive: 2 });
        assert_eq!(exit_code_for_ingest_error(&blocked_err), 3);

        let generic_err = anyhow::anyhow!("x");
        assert_eq!(exit_code_for_ingest_error(&generic_err), 2);
    }

    #[test]
    fn cli_scope_file_requires_discover() {
        assert!(Cli::try_parse_from([
            "ingestor",
            "--retailer",
            "plazavea",
            "--categories",
            "C:/1/10/",
            "--scope-file",
            "config/catalog/scope.json"
        ])
        .is_err());
    }
}
