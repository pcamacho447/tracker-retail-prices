use std::collections::HashSet;
use std::path::Path;

use anyhow::{bail, Context};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::adapter::{FetchContext, RetailerAdapter};
use crate::adapters::vtex::VtexAdapter;
use crate::http::RateLimitedHttpClient;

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
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CatalogPlan {
    pub retailer: String,
    pub generated_at: DateTime<Utc>,
    pub source: String,
    pub queries: Vec<CatalogQuery>,
    #[serde(default)]
    pub checks: Vec<CatalogCheck>,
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
        if is_vtex && !is_vtex_category_filter(&q.query) {
            bail!(
                "query '{}' is not a valid VTEX category filter (must match C:/<digits>/.../)",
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

pub async fn discover_vtex(
    adapter: &VtexAdapter,
    http: &RateLimitedHttpClient,
    levels: u8,
) -> anyhow::Result<CatalogPlan> {
    let tree_url = adapter.category_tree_url(levels);
    let resp = http.get_text(&tree_url).await?;
    let tree: serde_json::Value = serde_json::from_str(&resp.body)
        .with_context(|| format!("failed to parse VTEX category tree JSON from {tree_url}"))?;

    let queries = vtex_leaf_queries(&tree)?;
    let mut checks = vtex_department_checks(&tree);

    let ctx = FetchContext::for_run(Uuid::new_v4(), "PE", None);
    for check in &mut checks {
        match adapter.fetch_page(&check.query, 0, 1, &ctx).await {
            Ok(batch) => {
                check.total = batch.total_available;
            }
            Err(e) => {
                tracing::warn!(query = %check.query, error = %e, "Failed to fetch department check total");
            }
        }
    }

    Ok(CatalogPlan {
        retailer: adapter.retailer_slug().to_string(),
        generated_at: Utc::now(),
        source: format!("vtex-category-tree-v{levels}"),
        queries,
        checks,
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
                },
                CatalogCheck {
                    query: "C:/2/".to_string(),
                    label: "Abarrotes".to_string(),
                    total: None,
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

    #[tokio::test]
    async fn discover_vtex_writes_leaf_queries_and_department_totals() {
        let tree_body = serde_json::to_string(&fixture_tree()).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        tokio::spawn(async move {
            let mut req_count = 0;
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                req_count += 1;
                let tree = tree_body.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let _ = socket.read(&mut buf).await;
                    let (status, headers, body) = match req_count {
                        1 => (200, "Content-Type: application/json\r\n", tree),
                        2 => (206, "resources: 0-0/40\r\n", "[]".to_string()),
                        3 => (206, "resources: 0-0/7\r\n", "[]".to_string()),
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

        let plan = discover_vtex(&adapter, &http, 3).await.unwrap();
        assert_eq!(plan.queries.len(), 3);
        assert_eq!(plan.checks.len(), 2);
        assert_eq!(plan.checks[0].total, Some(40));
        assert_eq!(plan.checks[1].total, Some(7));
    }

    #[test]
    fn repo_tottus_plan_is_loadable() {
        let path =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../config/catalog/tottus.json");
        let plan = load_catalog_plan(&path, "tottus").unwrap();
        assert!(!plan.queries.is_empty());
    }
}
