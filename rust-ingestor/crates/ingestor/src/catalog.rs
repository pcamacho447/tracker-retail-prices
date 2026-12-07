use std::collections::HashSet;
use std::path::Path;

use anyhow::{anyhow, bail, Context};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::adapter::{FetchContext, RetailerAdapter};
use crate::adapters::vtex::VtexAdapter;
use crate::http::RateLimitedHttpClient;
use crate::price_slices::{
    format_cents, slice_query, split_by_price, PriceRange, MAX_COUNT_PROBES_PER_RETAILER,
};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CatalogQuery {
    pub query: String,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CatalogCheck {
    pub query: String,
    pub label: String,
    pub total: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub total_all: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CatalogPlan {
    pub retailer: String,
    pub generated_at: DateTime<Utc>,
    pub source: String,
    pub queries: Vec<CatalogQuery>,
    #[serde(default)]
    pub checks: Vec<CatalogCheck>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery_requests: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ScopeDepartment {
    pub query: String,
    pub label: String,
}

#[derive(Debug, Deserialize)]
struct ScopeFile {
    #[allow(dead_code)]
    pub version: u32,
    #[allow(dead_code)]
    pub criterion: Option<String>,
    pub retailers: std::collections::HashMap<String, Vec<ScopeDepartment>>,
}

#[must_use]
pub fn is_vtex_department_filter(s: &str) -> bool {
    if !s.starts_with("C:/") || !s.ends_with('/') || s.len() < 5 {
        return false;
    }
    let inner = &s[3..s.len() - 1];
    !inner.is_empty() && !inner.contains('/') && inner.chars().all(|c| c.is_ascii_digit())
}

pub fn load_scope(path: &Path, retailer: &str) -> anyhow::Result<Vec<ScopeDepartment>> {
    let content = std::fs::read_to_string(path)
        .with_context(|| format!("failed to read scope file from {}", path.display()))?;
    let scope_file: ScopeFile = serde_json::from_str(&content)
        .with_context(|| format!("failed to parse scope file from {}", path.display()))?;

    let depts = scope_file
        .retailers
        .get(retailer)
        .with_context(|| format!("scope file missing retailer '{retailer}'"))?;

    if depts.is_empty() {
        bail!("scope for retailer '{retailer}' must not be empty");
    }

    let mut seen = HashSet::new();
    for dept in depts {
        if !seen.insert(&dept.query) {
            bail!(
                "duplicate query in scope for '{retailer}': '{}'",
                dept.query
            );
        }
        if !is_vtex_department_filter(&dept.query) {
            bail!(
                "query '{}' is not a valid first-level department (must match C:/<digits>/)",
                dept.query
            );
        }
    }

    Ok(depts.clone())
}

pub fn apply_scope(
    queries: Vec<CatalogQuery>,
    checks: Vec<CatalogCheck>,
    scope: &[ScopeDepartment],
) -> anyhow::Result<(Vec<CatalogQuery>, Vec<CatalogCheck>)> {
    let check_set: HashSet<&str> = checks.iter().map(|c| c.query.as_str()).collect();
    for dept in scope {
        if !check_set.contains(dept.query.as_str()) {
            bail!(
                "scope department '{}' ({}) missing from category tree checks",
                dept.query,
                dept.label
            );
        }
    }

    let filtered_queries = queries
        .into_iter()
        .filter(|q| scope.iter().any(|d| q.query.starts_with(&d.query)))
        .collect();

    let scope_queries: HashSet<&str> = scope.iter().map(|d| d.query.as_str()).collect();
    let filtered_checks = checks
        .into_iter()
        .filter(|c| scope_queries.contains(c.query.as_str()))
        .collect();

    Ok((filtered_queries, filtered_checks))
}

#[must_use]
pub fn is_vtex_category_filter(s: &str) -> bool {
    if !s.starts_with("C:/") || !s.ends_with('/') || s.len() < 5 {
        return false;
    }
    let inner = &s[3..s.len() - 1];
    if inner.is_empty() {
        return false;
    }
    for segment in inner.split('/') {
        if segment.is_empty() || !segment.chars().all(|c| c.is_ascii_digit()) {
            return false;
        }
    }
    true
}

#[must_use]
pub fn is_vtex_plan_query(s: &str) -> bool {
    if is_vtex_category_filter(s) {
        return true;
    }
    if let Some((cat, _)) = crate::price_slices::parse_slice_query(s) {
        return is_vtex_category_filter(cat);
    }
    false
}

pub fn vtex_leaf_queries(tree: &serde_json::Value) -> anyhow::Result<Vec<CatalogQuery>> {
    let arr = tree
        .as_array()
        .context("category tree must be a JSON array")?;
    let mut leaves = Vec::new();

    fn walk(
        node: &serde_json::Value,
        path_ids: &mut Vec<i64>,
        path_names: &mut Vec<String>,
        leaves: &mut Vec<CatalogQuery>,
    ) -> anyhow::Result<()> {
        let id = node
            .get("id")
            .and_then(serde_json::Value::as_i64)
            .context("node missing id")?;
        let name = node
            .get("name")
            .and_then(serde_json::Value::as_str)
            .context("node missing name")?;

        path_ids.push(id);
        path_names.push(name.to_string());

        let children = node.get("children").and_then(serde_json::Value::as_array);
        let is_leaf = match children {
            None => true,
            Some(arr) => arr.is_empty(),
        };

        if is_leaf {
            let id_str = path_ids
                .iter()
                .map(std::string::ToString::to_string)
                .collect::<Vec<_>>()
                .join("/");
            let query = format!("C:/{id_str}/");
            let label = path_names.join(" > ");
            leaves.push(CatalogQuery { query, label });
        } else if let Some(arr) = children {
            for child in arr {
                walk(child, path_ids, path_names, leaves)?;
            }
        }

        path_names.pop();
        path_ids.pop();
        Ok(())
    }

    for root_node in arr {
        let mut path_ids = Vec::new();
        let mut path_names = Vec::new();
        walk(root_node, &mut path_ids, &mut path_names, &mut leaves)?;
    }

    leaves.sort_by(|a, b| a.query.cmp(&b.query));
    leaves.dedup_by(|a, b| a.query == b.query);
    Ok(leaves)
}

#[must_use]
pub fn vtex_department_checks(tree: &serde_json::Value) -> Vec<CatalogCheck> {
    let Some(arr) = tree.as_array() else {
        return Vec::new();
    };
    let mut checks = Vec::new();
    for node in arr {
        if let (Some(id), Some(name)) = (
            node.get("id").and_then(serde_json::Value::as_i64),
            node.get("name").and_then(serde_json::Value::as_str),
        ) {
            checks.push(CatalogCheck {
                query: format!("C:/{id}/"),
                label: name.to_string(),
                total: None,
                total_all: None,
            });
        }
    }
    checks
}

pub fn load_catalog_plan(path: &Path, expected_retailer: &str) -> anyhow::Result<CatalogPlan> {
    let content = std::fs::read_to_string(path)
        .with_context(|| format!("failed to read catalog plan from {}", path.display()))?;
    let plan: CatalogPlan = serde_json::from_str(&content)
        .with_context(|| format!("failed to parse catalog plan from {}", path.display()))?;

    if plan.retailer != expected_retailer {
        bail!(
            "catalog plan retailer mismatch: expected '{expected_retailer}', got '{}'",
            plan.retailer
        );
    }
    if plan.queries.is_empty() {
        bail!("catalog plan queries must not be empty");
    }

    let mut seen = HashSet::new();
    let is_vtex = matches!(expected_retailer, "plazavea" | "metro" | "wong");

    for q in &plan.queries {
        if !seen.insert(&q.query) {
            bail!("duplicate query in catalog plan: '{}'", q.query);
        }
        if is_vtex && !is_vtex_plan_query(&q.query) {
            bail!(
                "query '{}' is not a valid VTEX category filter or price slice query (must match C:/<digits>/.../ or C:/<digits>/.../ P:[lo TO hi])",
                q.query
            );
        }
    }

    Ok(plan)
}

pub fn write_catalog_plan(path: &Path, plan: &CatalogPlan) -> anyhow::Result<()> {
    let json_bytes = serde_json::to_vec_pretty(plan)?;
    crate::atomic_write(path, &json_bytes)?;
    Ok(())
}

async fn vtex_count(adapter: &VtexAdapter, query: &str, ctx: &FetchContext) -> anyhow::Result<u64> {
    let batch = adapter.fetch_page(query, 0, 1, ctx).await?;
    batch
        .total_available
        .ok_or_else(|| anyhow!("VTEX count without resources header for {query}"))
}

pub async fn discover_vtex(
    adapter: &VtexAdapter,
    http: &RateLimitedHttpClient,
    levels: u8,
    scope: Option<&[ScopeDepartment]>,
) -> anyhow::Result<CatalogPlan> {
    let tree_url = adapter.category_tree_url(levels);
    let resp = http.get_text(&tree_url).await?;
    let tree: serde_json::Value = serde_json::from_str(&resp.body)
        .with_context(|| format!("failed to parse VTEX category tree JSON from {tree_url}"))?;

    let raw_checks = vtex_department_checks(&tree);

    let (mut checks, source) = match scope {
        Some(sc) => {
            let (_, c) = apply_scope(Vec::new(), raw_checks, sc)?;
            (c, "vtex-price-slices-v1+scope".to_string())
        }
        None => (raw_checks, "vtex-price-slices-v1".to_string()),
    };

    let ctx = FetchContext::for_run(Uuid::new_v4(), "PE", None);
    let mut probes_left = MAX_COUNT_PROBES_PER_RETAILER;
    let mut queries = Vec::new();

    for check in &mut checks {
        let total_all = vtex_count(adapter, &check.query, &ctx).await?;
        let priced_query = slice_query(&check.query, PriceRange::PRICED);
        let total = vtex_count(adapter, &priced_query, &ctx).await?;
        check.total_all = Some(total_all);
        check.total = Some(total);

        let slices = split_by_price(
            total,
            |range| {
                let q = slice_query(&check.query, range);
                let ctx_clone = ctx.clone();
                async move { vtex_count(adapter, &q, &ctx_clone).await }
            },
            &mut probes_left,
        )
        .await?;

        for slice in slices {
            let q = slice_query(&check.query, slice.range);
            let lo_fmt = format_cents(slice.range.lo_cents);
            let hi_fmt = format_cents(slice.range.hi_cents);
            queries.push(CatalogQuery {
                query: q,
                label: format!("{} · S/ {} a {}", check.label, lo_fmt, hi_fmt),
            });
        }
    }

    let probes_used = (MAX_COUNT_PROBES_PER_RETAILER - probes_left) as u64;
    let discovery_requests = Some(1 + 2 * (checks.len() as u64) + probes_used);

    Ok(CatalogPlan {
        retailer: adapter.retailer_slug().to_string(),
        generated_at: Utc::now(),
        source,
        queries,
        checks,
        discovery_requests,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;

    fn fixture_tree() -> serde_json::Value {
        serde_json::json!([
            {
                "id": 1,
                "name": "Lácteos",
                "hasChildren": true,
                "children": [
                    {"id": 10, "name": "Leche", "hasChildren": false, "children": []},
                    {
                        "id": 11,
                        "name": "Yogurt",
                        "hasChildren": true,
                        "children": [{"id": 110, "name": "Bebible", "children": []}]
                    }
                ]
            },
            {"id": 2, "name": "Abarrotes", "hasChildren": false, "children": []}
        ])
    }

    #[test]
    fn vtex_leaf_queries_builds_id_paths_and_labels() {
        let tree = fixture_tree();
        let leaves = vtex_leaf_queries(&tree).unwrap();
        assert_eq!(
            leaves,
            vec![
                CatalogQuery {
                    query: "C:/1/10/".to_string(),
                    label: "Lácteos > Leche".to_string(),
                },
                CatalogQuery {
                    query: "C:/1/11/110/".to_string(),
                    label: "Lácteos > Yogurt > Bebible".to_string(),
                },
                CatalogQuery {
                    query: "C:/2/".to_string(),
                    label: "Abarrotes".to_string(),
                },
            ]
        );
    }

    #[test]
    fn vtex_department_checks_lists_top_level_nodes() {
        let tree = fixture_tree();
        let checks = vtex_department_checks(&tree);
        assert_eq!(
            checks,
            vec![
                CatalogCheck {
                    query: "C:/1/".to_string(),
                    label: "Lácteos".to_string(),
                    total: None,
                    total_all: None,
                },
                CatalogCheck {
                    query: "C:/2/".to_string(),
                    label: "Abarrotes".to_string(),
                    total: None,
                    total_all: None,
                },
            ]
        );
    }

    #[test]
    fn is_vtex_category_filter_cases() {
        assert!(is_vtex_category_filter("C:/1/"));
        assert!(is_vtex_category_filter("C:/1/22/333/"));
        assert!(!is_vtex_category_filter("C:/"));
        assert!(!is_vtex_category_filter("C:/a/"));
        assert!(!is_vtex_category_filter("C:/1"));
        assert!(!is_vtex_category_filter("lacteos"));
        assert!(!is_vtex_category_filter("C:1/"));
    }

    #[test]
    fn load_catalog_plan_rejects_invalid_plans() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("plan.json");

        let valid_plan = CatalogPlan {
            retailer: "plazavea".to_string(),
            generated_at: Utc::now(),
            source: "test".to_string(),
            queries: vec![CatalogQuery {
                query: "C:/1/".to_string(),
                label: "Lácteos".to_string(),
            }],
            checks: vec![],
            discovery_requests: None,
        };

        // Roundtrip test
        write_catalog_plan(&path, &valid_plan).unwrap();
        let reloaded = load_catalog_plan(&path, "plazavea").unwrap();
        assert_eq!(valid_plan, reloaded);

        // Retailer mismatch
        assert!(load_catalog_plan(&path, "metro").is_err());

        // Empty queries
        let mut empty_queries = valid_plan.clone();
        empty_queries.queries.clear();
        write_catalog_plan(&path, &empty_queries).unwrap();
        assert!(load_catalog_plan(&path, "plazavea").is_err());

        // Duplicate queries
        let mut dup_queries = valid_plan.clone();
        dup_queries.queries.push(CatalogQuery {
            query: "C:/1/".to_string(),
            label: "Duplicate".to_string(),
        });
        write_catalog_plan(&path, &dup_queries).unwrap();
        assert!(load_catalog_plan(&path, "plazavea").is_err());

        // Invalid query for VTEX
        let mut invalid_vtex = valid_plan;
        invalid_vtex.queries = vec![CatalogQuery {
            query: "lacteos".to_string(),
            label: "Lácteos".to_string(),
        }];
        write_catalog_plan(&path, &invalid_vtex).unwrap();
        assert!(load_catalog_plan(&path, "plazavea").is_err());
    }

    #[test]
    fn load_catalog_plan_accepts_price_slices_and_leaf_plans() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("plan.json");

        let valid_plan = CatalogPlan {
            retailer: "plazavea".to_string(),
            generated_at: Utc::now(),
            source: "vtex-price-slices-v1".to_string(),
            queries: vec![
                CatalogQuery {
                    query: "C:/620/ P:[0.01 TO 25.40]".to_string(),
                    label: "Abarrotes · S/ 0.01 a 25.40".to_string(),
                },
                CatalogQuery {
                    query: "C:/1/10/".to_string(),
                    label: "Lácteos".to_string(),
                },
            ],
            checks: vec![],
            discovery_requests: None,
        };

        write_catalog_plan(&path, &valid_plan).unwrap();
        let reloaded = load_catalog_plan(&path, "plazavea").unwrap();
        assert_eq!(valid_plan, reloaded);

        // Malformed decimal fails
        let mut malformed_decimal = valid_plan.clone();
        malformed_decimal.queries = vec![CatalogQuery {
            query: "C:/620/ P:[1 TO 2]".to_string(),
            label: "Malformed".to_string(),
        }];
        write_catalog_plan(&path, &malformed_decimal).unwrap();
        assert!(load_catalog_plan(&path, "plazavea").is_err());

        // Non-VTEX category fails
        let mut invalid_cat = valid_plan;
        invalid_cat.queries = vec![CatalogQuery {
            query: "lacteos P:[0.01 TO 1.00]".to_string(),
            label: "Invalid Cat".to_string(),
        }];
        write_catalog_plan(&path, &invalid_cat).unwrap();
        assert!(load_catalog_plan(&path, "plazavea").is_err());
    }

    #[tokio::test]
    async fn discover_vtex_splits_departments_by_price_and_records_priced_totals() {
        let tree_body = serde_json::json!([
            {"id": 1, "name": "Lácteos", "hasChildren": false, "children": []}
        ])
        .to_string();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let paths = Arc::new(tokio::sync::Mutex::new(Vec::new()));
        let paths_clone = paths.clone();
        let req_count = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let rc_clone = req_count.clone();

        tokio::spawn(async move {
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let count = rc_clone.fetch_add(1, std::sync::atomic::Ordering::SeqCst) + 1;
                let tree = tree_body.clone();
                let p_clone = paths_clone.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let n = socket.read(&mut buf).await.unwrap_or(0);
                    let req_str = String::from_utf8_lossy(&buf[..n]);
                    let path = req_str.lines().next().unwrap_or("").to_string();
                    p_clone.lock().await.push(path);

                    let (status, headers, body) = match count {
                        1 => (200, "Content-Type: application/json\r\n", tree),
                        2 => (206, "resources: 0-0/5000\r\n", "[]".to_string()),
                        3 => (206, "resources: 0-0/3000\r\n", "[]".to_string()),
                        4 => (206, "resources: 0-0/2000\r\n", "[]".to_string()),
                        _ => (404, "", "{}".to_string()),
                    };
                    let resp = format!(
                        "HTTP/1.1 {status} OK\r\n{headers}Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
                        body.len()
                    );
                    let _ = socket.write_all(resp.as_bytes()).await;
                });
            }
        });

        let http = Arc::new(RateLimitedHttpClient::new().unwrap());
        let adapter = VtexAdapter::with_base_url(
            crate::adapters::vtex::VtexRetailer::PlazaVea,
            format!("http://{addr}"),
            http.clone(),
        );

        let plan = discover_vtex(&adapter, &http, 1, None).await.unwrap();
        let query_strs: Vec<&str> = plan.queries.iter().map(|q| q.query.as_str()).collect();
        assert_eq!(
            query_strs,
            vec!["C:/1/ P:[0.01 TO 100.00]", "C:/1/ P:[100.01 TO 999999.99]"]
        );
        assert_eq!(plan.checks.len(), 1);
        assert_eq!(plan.checks[0].total, Some(3000));
        assert_eq!(plan.checks[0].total_all, Some(5000));
        assert_eq!(plan.discovery_requests, Some(4));

        let recorded_paths = paths.lock().await;
        assert_eq!(recorded_paths.len(), 4);
        assert!(recorded_paths[2].contains("fq=P:%5B0.01%20TO%20999999.99%5D"));
        assert!(recorded_paths[3].contains("fq=P:%5B0.01%20TO%20100.00%5D"));
    }

    #[tokio::test]
    async fn discover_vtex_fails_without_resources_header() {
        let tree_body = serde_json::json!([
            {"id": 1, "name": "Lácteos", "hasChildren": false, "children": []}
        ])
        .to_string();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let req_count = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let rc_clone = req_count.clone();

        tokio::spawn(async move {
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let count = rc_clone.fetch_add(1, std::sync::atomic::Ordering::SeqCst) + 1;
                let tree = tree_body.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let _ = socket.read(&mut buf).await;
                    let (status, headers, body) = match count {
                        1 => (200, "Content-Type: application/json\r\n", tree),
                        2 => (206, "resources: 0-0/5000\r\n", "[]".to_string()),
                        3 => (200, "Content-Type: application/json\r\n", "[]".to_string()),
                        _ => (404, "", "{}".to_string()),
                    };
                    let resp = format!(
                        "HTTP/1.1 {status} OK\r\n{headers}Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
                        body.len()
                    );
                    let _ = socket.write_all(resp.as_bytes()).await;
                });
            }
        });

        let http = Arc::new(RateLimitedHttpClient::new().unwrap());
        let adapter = VtexAdapter::with_base_url(
            crate::adapters::vtex::VtexRetailer::PlazaVea,
            format!("http://{addr}"),
            http.clone(),
        );

        let err = discover_vtex(&adapter, &http, 1, None).await.unwrap_err();
        assert!(err.to_string().contains("resources"));
    }

    #[test]
    fn repo_tottus_plan_is_loadable() {
        let path =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../config/catalog/tottus.json");
        let plan = load_catalog_plan(&path, "tottus").unwrap();
        let expected_queries = [
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2Fcat13380487%7C%7CDespensa&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2Fcat13380487%7C%7CDespensa&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2Fcat13380485%7C%7CDulces+y+snacks&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2Fcat13380485%7C%7CDulces+y+snacks&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11959%7C%7CL%C3%A1cteos+y+frescos&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11959%7C%7CL%C3%A1cteos+y+frescos&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11957%7C%7CDesayunos+y+panader%C3%ADa&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11957%7C%7CDesayunos+y+panader%C3%ADa&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11954%7C%7CBebidas+y+licores&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11954%7C%7CBebidas+y+licores&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11956%7C%7CCongelados&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11960%7C%7CPanader%C3%ADa+y+pasteler%C3%ADa&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11955%7C%7CCarnes&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?f.product.L1_category_paths=cat7040473%7C%7CAlimentos+y+bebidas%2FCATG11958%7C%7CFrutas+y+verduras&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2FCATG11986%7C%7CCuidado+personal&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2FCATG11986%7C%7CCuidado+personal&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat5130510%7C%7CCuidado+capilar&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat5130510%7C%7CCuidado+capilar&sortBy=derived.price.search%2Cdesc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2FCATG11985%7C%7CCuidado+de+la+piel&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat40567%7C%7CTecnolog%C3%ADa+para+la+Belleza&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat2600464%7C%7CSalud&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat40727%7C%7CPerfumes&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat6520594%7C%7CCuidado+de+manos+y+pies&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat40498/Belleza-higiene-y-salud?f.product.L1_category_paths=cat40498%7C%7CBelleza%2C+higiene+y+salud%2Fcat560663%7C%7CMaquillaje&sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat8050466/Mascotas?sortBy=derived.price.search%2Casc",
            "/tottus-pe/category/cat8050466/Mascotas?sortBy=derived.price.search%2Cdesc",
        ];
        let actual_queries: Vec<&str> = plan.queries.iter().map(|q| q.query.as_str()).collect();
        assert_eq!(actual_queries, expected_queries);

        assert_eq!(plan.checks.len(), 19);
        assert!(plan
            .checks
            .iter()
            .all(|c| c.total.is_some_and(|t| t <= 2500)));
    }

    #[test]
    fn apply_scope_keeps_only_in_scope_leaves_and_checks() {
        let tree = fixture_tree();
        let queries = vtex_leaf_queries(&tree).unwrap();
        let checks = vtex_department_checks(&tree);
        let scope = vec![ScopeDepartment {
            query: "C:/1/".to_string(),
            label: "Lácteos".to_string(),
        }];

        let (filtered_queries, filtered_checks) = apply_scope(queries, checks, &scope).unwrap();
        let query_strs: Vec<&str> = filtered_queries.iter().map(|q| q.query.as_str()).collect();
        assert_eq!(query_strs, vec!["C:/1/10/", "C:/1/11/110/"]);
        let check_strs: Vec<&str> = filtered_checks.iter().map(|c| c.query.as_str()).collect();
        assert_eq!(check_strs, vec!["C:/1/"]);
    }

    #[test]
    fn apply_scope_prefix_does_not_capture_longer_ids() {
        let queries = vec![
            CatalogQuery {
                query: "C:/2/".to_string(),
                label: "Q1".to_string(),
            },
            CatalogQuery {
                query: "C:/210/5/".to_string(),
                label: "Q2".to_string(),
            },
        ];
        let checks = vec![
            CatalogCheck {
                query: "C:/2/".to_string(),
                label: "C1".to_string(),
                total: None,
                total_all: None,
            },
            CatalogCheck {
                query: "C:/210/".to_string(),
                label: "C2".to_string(),
                total: None,
                total_all: None,
            },
        ];
        let scope = vec![ScopeDepartment {
            query: "C:/2/".to_string(),
            label: "D2".to_string(),
        }];

        let (filtered_queries, filtered_checks) = apply_scope(queries, checks, &scope).unwrap();
        let query_strs: Vec<&str> = filtered_queries.iter().map(|q| q.query.as_str()).collect();
        assert_eq!(query_strs, vec!["C:/2/"]);
        let check_strs: Vec<&str> = filtered_checks.iter().map(|c| c.query.as_str()).collect();
        assert_eq!(check_strs, vec!["C:/2/"]);
    }

    #[test]
    fn apply_scope_rejects_department_missing_from_tree() {
        let queries = vec![];
        let checks = vec![CatalogCheck {
            query: "C:/1/".to_string(),
            label: "Lácteos".to_string(),
            total: None,
            total_all: None,
        }];
        let scope = vec![ScopeDepartment {
            query: "C:/9/".to_string(),
            label: "Missing".to_string(),
        }];

        let err = apply_scope(queries, checks, &scope).unwrap_err();
        assert!(err.to_string().contains("C:/9/"));
    }

    #[test]
    fn load_scope_rejects_invalid_files() {
        let dir = tempfile::TempDir::new().unwrap();

        // missing retailer
        let p1 = dir.path().join("missing_retailer.json");
        std::fs::write(
            &p1,
            r#"{"version":1,"retailers":{"plazavea":[{"query":"C:/1/","label":"L"}]}}"#,
        )
        .unwrap();
        assert!(load_scope(&p1, "metro").is_err());

        // empty list
        let p2 = dir.path().join("empty_list.json");
        std::fs::write(&p2, r#"{"version":1,"retailers":{"plazavea":[]}}"#).unwrap();
        assert!(load_scope(&p2, "plazavea").is_err());

        // duplicate query
        let p3 = dir.path().join("dup_query.json");
        std::fs::write(&p3, r#"{"version":1,"retailers":{"plazavea":[{"query":"C:/1/","label":"L"},{"query":"C:/1/","label":"L2"}]}}"#).unwrap();
        assert!(load_scope(&p3, "plazavea").is_err());

        // not first-level (contains multiple segments)
        let p4 = dir.path().join("not_first_level.json");
        std::fs::write(
            &p4,
            r#"{"version":1,"retailers":{"plazavea":[{"query":"C:/1/10/","label":"Sub"}]}}"#,
        )
        .unwrap();
        assert!(load_scope(&p4, "plazavea").is_err());
    }

    #[tokio::test]
    async fn discover_vtex_with_scope_counts_only_in_scope_departments() {
        let tree_body = serde_json::to_string(&fixture_tree()).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let req_count = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let rc_clone = req_count.clone();

        tokio::spawn(async move {
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let count = rc_clone.fetch_add(1, std::sync::atomic::Ordering::SeqCst) + 1;
                let tree = tree_body.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let _ = socket.read(&mut buf).await;
                    let (status, headers, body) = match count {
                        1 => (200, "Content-Type: application/json\r\n", tree),
                        2 => (206, "resources: 0-0/40\r\n", "[]".to_string()),
                        3 => (206, "resources: 0-0/30\r\n", "[]".to_string()),
                        _ => (404, "", "{}".to_string()),
                    };
                    let resp = format!(
                        "HTTP/1.1 {status} OK\r\n{headers}Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
                        body.len()
                    );
                    let _ = socket.write_all(resp.as_bytes()).await;
                });
            }
        });

        let http = Arc::new(RateLimitedHttpClient::new().unwrap());
        let adapter = VtexAdapter::with_base_url(
            crate::adapters::vtex::VtexRetailer::PlazaVea,
            format!("http://{addr}"),
            http.clone(),
        );
        let scope = vec![ScopeDepartment {
            query: "C:/1/".to_string(),
            label: "Lácteos".to_string(),
        }];

        let plan = discover_vtex(&adapter, &http, 3, Some(&scope))
            .await
            .unwrap();
        assert_eq!(req_count.load(std::sync::atomic::Ordering::SeqCst), 3);
        assert_eq!(plan.source, "vtex-price-slices-v1+scope");
        let query_strs: Vec<&str> = plan.queries.iter().map(|q| q.query.as_str()).collect();
        assert_eq!(query_strs, vec!["C:/1/ P:[0.01 TO 999999.99]"]);
    }

    #[test]
    fn repo_scope_file_is_loadable() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../config/catalog/scope.json");
        let pv = load_scope(&path, "plazavea").unwrap();
        assert_eq!(pv.len(), 16);
        let me = load_scope(&path, "metro").unwrap();
        assert_eq!(me.len(), 14);
        let wo = load_scope(&path, "wong").unwrap();
        assert_eq!(wo.len(), 16);
    }
}
