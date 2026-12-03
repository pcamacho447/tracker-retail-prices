use std::num::NonZeroU32;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use anyhow::{anyhow, Context};
use governor::clock::DefaultClock;
use governor::state::{InMemoryState, NotKeyed};
use governor::{Quota, RateLimiter};
use reqwest::header::{HeaderMap, HeaderValue, ACCEPT, ACCEPT_LANGUAGE, RETRY_AFTER};

pub const DEFAULT_USER_AGENT: &str = concat!(
    "retail-intel-pe/",
    env!("CARGO_PKG_VERSION"),
    " (proyecto personal no comercial; +https://github.com/pcamacho447/tracker-retail-prices)"
);

pub const HTTP_5XX_MIN_BASE_BACKOFF_MS: u64 = 4_000;

pub(crate) fn compute_backoff_ms(
    base_backoff_ms: u64,
    attempt: u32,
    is_server_error: bool,
    retry_after_ms: Option<u64>,
) -> u64 {
    let shift = attempt.min(16);
    let effective_base = if is_server_error && base_backoff_ms >= 500 {
        base_backoff_ms.max(HTTP_5XX_MIN_BASE_BACKOFF_MS)
    } else {
        base_backoff_ms
    };
    effective_base
        .saturating_mul(1u64 << shift)
        .max(retry_after_ms.unwrap_or(0))
}

fn default_jitter_sample() -> u64 {
    let bytes = uuid::Uuid::new_v4().into_bytes();
    u64::from_le_bytes([
        bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[9], bytes[10],
    ])
}

#[must_use]
pub(crate) fn apply_upward_jitter_ms(floor_ms: u64, sample: u64) -> u64 {
    if floor_ms < 4 {
        return floor_ms;
    }
    let max_extra = floor_ms / 4;
    let extra = u64::try_from((u128::from(sample) * u128::from(max_extra)) / u128::from(u64::MAX))
        .unwrap_or(max_extra);
    floor_ms.saturating_add(extra)
}

#[must_use]
pub(crate) fn compute_backoff_with_jitter_ms(
    base_backoff_ms: u64,
    attempt: u32,
    is_server_error: bool,
    retry_after_ms: Option<u64>,
    jitter_sample: u64,
) -> u64 {
    let exp_ms = compute_backoff_ms(base_backoff_ms, attempt, is_server_error, None);
    let jittered = apply_upward_jitter_ms(exp_ms, jitter_sample);
    jittered.max(retry_after_ms.unwrap_or(0))
}

#[derive(Debug)]
pub struct HttpStatusError {
    pub url: String,
    pub status: u16,
    pub retries: Option<u32>,
    pub body_snippet: String,
}

impl std::fmt::Display for HttpStatusError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self.retries {
            Some(n) => write!(
                f,
                "HTTP request to {} failed with status {} after {} retries: {:?}",
                self.url, self.status, n, self.body_snippet
            ),
            None => write!(
                f,
                "HTTP request to {} failed with non-retryable status {}: {:?}",
                self.url, self.status, self.body_snippet
            ),
        }
    }
}

impl std::error::Error for HttpStatusError {}

/// Some(403|429) si la cadena del error contiene un HttpStatusError con ese estado.
pub fn blocking_status(err: &anyhow::Error) -> Option<u16> {
    for cause in err.chain() {
        if let Some(http_err) = cause.downcast_ref::<HttpStatusError>() {
            if http_err.status == 403 || http_err.status == 429 {
                return Some(http_err.status);
            }
        }
    }
    None
}

#[derive(Debug, Clone)]
pub struct HttpResponseData {
    pub status: u16,
    pub body: String,
    pub bytes: usize,
    pub latency_ms: f64,
    pub headers: HeaderMap,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct HttpStats {
    pub requests_ok: u64,
    pub requests_error: u64,
}

pub struct RateLimitedHttpClient {
    client: reqwest::Client,
    limiter: RateLimiter<NotKeyed, InMemoryState, DefaultClock>,
    max_retries: u32,
    base_backoff_ms: u64,
    jitter_source: fn() -> u64,
    requests_ok: AtomicU64,
    requests_error: AtomicU64,
}

impl RateLimitedHttpClient {
    /// Creates an HTTP client enforcing <= 2 req/s, max 3 retries with 500ms*2^attempt backoff,
    /// 20s timeout, and the default identified project User-Agent.
    pub fn new() -> anyhow::Result<Self> {
        Self::with_config(
            NonZeroU32::new(2).expect("2 is non-zero"),
            3,
            500,
            Duration::from_secs(20),
        )
    }

    pub fn with_user_agent(user_agent: &str) -> anyhow::Result<Self> {
        Self::with_config_and_user_agent(
            NonZeroU32::new(2).expect("2 is non-zero"),
            3,
            500,
            Duration::from_secs(20),
            user_agent,
        )
    }

    pub fn with_config(
        requests_per_second: NonZeroU32,
        max_retries: u32,
        base_backoff_ms: u64,
        timeout: Duration,
    ) -> anyhow::Result<Self> {
        Self::with_config_and_user_agent(
            requests_per_second,
            max_retries,
            base_backoff_ms,
            timeout,
            DEFAULT_USER_AGENT,
        )
    }

    pub fn with_config_and_user_agent(
        requests_per_second: NonZeroU32,
        max_retries: u32,
        base_backoff_ms: u64,
        timeout: Duration,
        user_agent: &str,
    ) -> anyhow::Result<Self> {
        let mut headers = HeaderMap::new();
        headers.insert(
            ACCEPT,
            HeaderValue::from_static(
                "application/json, text/html, application/xhtml+xml;q=0.9, */*;q=0.8",
            ),
        );
        headers.insert(
            ACCEPT_LANGUAGE,
            HeaderValue::from_static("es-PE,es;q=0.9,en;q=0.8"),
        );

        let client = reqwest::Client::builder()
            .timeout(timeout)
            .user_agent(user_agent)
            .default_headers(headers)
            .build()
            .context("failed to build reqwest HTTP client")?;

        let quota = Quota::per_second(requests_per_second)
            .allow_burst(NonZeroU32::new(1).expect("1 is non-zero"));
        let limiter = RateLimiter::direct(quota);

        Ok(Self {
            client,
            limiter,
            max_retries,
            base_backoff_ms,
            jitter_source: default_jitter_sample,
            requests_ok: AtomicU64::new(0),
            requests_error: AtomicU64::new(0),
        })
    }

    #[cfg(test)]
    pub(crate) fn with_jitter_source(mut self, source: fn() -> u64) -> Self {
        self.jitter_source = source;
        self
    }

    pub async fn get_text(&self, url: &str) -> anyhow::Result<HttpResponseData> {
        for attempt in 0..=self.max_retries {
            self.limiter.until_ready().await;
            let req_start = Instant::now();

            match self.client.get(url).send().await {
                Ok(resp) => {
                    let status = resp.status().as_u16();
                    if resp.status().is_success() {
                        let headers = resp.headers().clone();
                        let content_len = resp
                            .content_length()
                            .and_then(|n| usize::try_from(n).ok())
                            .filter(|&n| n > 0);
                        match resp.bytes().await {
                            Ok(raw_bytes) => {
                                let bytes = content_len.unwrap_or(raw_bytes.len());
                                let body = String::from_utf8_lossy(&raw_bytes).into_owned();
                                let latency_ms = req_start.elapsed().as_secs_f64() * 1000.0;
                                self.requests_ok.fetch_add(1, Ordering::Relaxed);
                                return Ok(HttpResponseData {
                                    status,
                                    body,
                                    bytes,
                                    latency_ms,
                                    headers,
                                });
                            }
                            Err(err) => {
                                self.requests_error.fetch_add(1, Ordering::Relaxed);
                                if attempt < self.max_retries {
                                    self.sleep_backoff(
                                        attempt,
                                        url,
                                        &format!("body read error: {err}"),
                                        false,
                                        None,
                                    )
                                    .await;
                                    continue;
                                }
                                return Err(anyhow!(
                                    "HTTP response body error from {url} (status {status}) after {} retries: {err:#}",
                                    self.max_retries
                                ));
                            }
                        }
                    } else if status == 429 || (500..=599).contains(&status) {
                        self.requests_error.fetch_add(1, Ordering::Relaxed);
                        let retry_after_ms = if status == 429 || status == 503 {
                            resp.headers()
                                .get(RETRY_AFTER)
                                .and_then(|h| h.to_str().ok())
                                .and_then(|s| s.trim().parse::<u64>().ok())
                                .map(|secs| secs.min(30).saturating_mul(1000))
                        } else {
                            None
                        };
                        let body_snippet: String = resp
                            .text()
                            .await
                            .unwrap_or_default()
                            .chars()
                            .take(200)
                            .collect();
                        if attempt < self.max_retries {
                            self.sleep_backoff(
                                attempt,
                                url,
                                &format!("HTTP {status}"),
                                (500..=599).contains(&status),
                                retry_after_ms,
                            )
                            .await;
                            continue;
                        }
                        return Err(anyhow::Error::new(HttpStatusError {
                            url: url.to_string(),
                            status,
                            retries: Some(self.max_retries),
                            body_snippet,
                        }));
                    }

                    self.requests_error.fetch_add(1, Ordering::Relaxed);
                    let body_snippet: String = resp
                        .text()
                        .await
                        .unwrap_or_default()
                        .chars()
                        .take(200)
                        .collect();
                    return Err(anyhow::Error::new(HttpStatusError {
                        url: url.to_string(),
                        status,
                        retries: None,
                        body_snippet,
                    }));
                }
                Err(err) => {
                    self.requests_error.fetch_add(1, Ordering::Relaxed);
                    if attempt < self.max_retries {
                        self.sleep_backoff(
                            attempt,
                            url,
                            &format!("transport error: {err}"),
                            false,
                            None,
                        )
                        .await;
                        continue;
                    }
                    return Err(anyhow!(
                        "HTTP request to {url} failed after {} retries: {err:#}",
                        self.max_retries
                    ));
                }
            }
        }

        unreachable!("retry loop returns on final attempt")
    }

    async fn sleep_backoff(
        &self,
        attempt: u32,
        url: &str,
        reason: &str,
        is_server_error: bool,
        retry_after_ms: Option<u64>,
    ) {
        let unperturbed_backoff_ms = compute_backoff_ms(
            self.base_backoff_ms,
            attempt,
            is_server_error,
            retry_after_ms,
        );
        let backoff_ms = compute_backoff_with_jitter_ms(
            self.base_backoff_ms,
            attempt,
            is_server_error,
            retry_after_ms,
            (self.jitter_source)(),
        );
        tracing::warn!(
            url = url,
            attempt = attempt + 1,
            max_retries = self.max_retries,
            backoff_ms = backoff_ms,
            unperturbed_backoff_ms = unperturbed_backoff_ms,
            reason = reason,
            "Retrying HTTP request with exponential backoff"
        );
        tokio::time::sleep(Duration::from_millis(backoff_ms)).await;
    }

    #[must_use]
    pub fn stats(&self) -> HttpStats {
        HttpStats {
            requests_ok: self.requests_ok.load(Ordering::Relaxed),
            requests_error: self.requests_error.load(Ordering::Relaxed),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use std::time::Instant;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;

    async fn spawn_mock_server(responses: Vec<(u16, &'static str)>) -> String {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let responses = Arc::new(responses);
        let idx = Arc::new(AtomicU64::new(0));

        tokio::spawn(async move {
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let responses = responses.clone();
                let idx = idx.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let _ = socket.read(&mut buf).await;
                    let i = usize::try_from(idx.fetch_add(1, std::sync::atomic::Ordering::SeqCst))
                        .unwrap_or(0);
                    let (status, body) = responses
                        .get(i)
                        .copied()
                        .unwrap_or_else(|| *responses.last().unwrap());
                    let reason = match status {
                        200 => "OK",
                        206 => "Partial Content",
                        404 => "Not Found",
                        429 => "Too Many Requests",
                        500 => "Internal Server Error",
                        503 => "Service Unavailable",
                        _ => "Status",
                    };
                    let raw = format!(
                        "HTTP/1.1 {status} {reason}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                        body.len()
                    );
                    let _ = socket.write_all(raw.as_bytes()).await;
                });
            }
        });

        format!("http://{addr}")
    }

    async fn spawn_mock_server_raw(responses: Vec<String>) -> String {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let responses = Arc::new(responses);
        let idx = Arc::new(AtomicU64::new(0));

        tokio::spawn(async move {
            loop {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let responses = responses.clone();
                let idx = idx.clone();
                tokio::spawn(async move {
                    let mut buf = [0u8; 2048];
                    let _ = socket.read(&mut buf).await;
                    let i = usize::try_from(idx.fetch_add(1, std::sync::atomic::Ordering::SeqCst))
                        .unwrap_or(0);
                    let raw = responses
                        .get(i)
                        .cloned()
                        .unwrap_or_else(|| responses.last().cloned().unwrap_or_default());
                    let _ = socket.write_all(raw.as_bytes()).await;
                });
            }
        });

        format!("http://{addr}")
    }

    #[tokio::test]
    async fn http_client_honors_retry_after_header_on_429() {
        let base_url = spawn_mock_server_raw(vec![
            "HTTP/1.1 429 Too Many Requests\r\nRetry-After: 1\r\nContent-Length: 12\r\nConnection: close\r\n\r\nrate limited".to_string(),
            "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok".to_string(),
        ])
        .await;
        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(50).unwrap(),
            3,
            5,
            Duration::from_secs(5),
        )
        .unwrap();

        let start = Instant::now();
        let resp = client
            .get_text(&format!("{base_url}/retry_after"))
            .await
            .unwrap();
        let elapsed = start.elapsed();

        assert_eq!(resp.status, 200);
        assert_eq!(resp.body, "ok");
        assert!(
            elapsed >= Duration::from_millis(900),
            "expected >= 900ms delay due to Retry-After: 1, got {elapsed:?}"
        );
    }

    #[tokio::test]
    async fn http_client_enforces_rate_limit_at_most_2_req_per_sec() {
        let base_url = spawn_mock_server(vec![(200, "ok")]).await;
        let client = RateLimitedHttpClient::new().unwrap();

        let start = Instant::now();
        for _ in 0..3 {
            let resp = client.get_text(&format!("{base_url}/test")).await.unwrap();
            assert_eq!(resp.status, 200);
        }
        let elapsed = start.elapsed();
        assert!(
            elapsed >= Duration::from_millis(900),
            "expected >= 900ms for 3 requests at <=2 req/s, got {elapsed:?}"
        );
    }

    #[tokio::test]
    async fn http_client_retries_429_and_503_with_backoff_and_succeeds() {
        let base_url = spawn_mock_server(vec![
            (429, "rate limited"),
            (503, "busy"),
            (200, "recovered"),
        ])
        .await;
        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(20).unwrap(),
            3,
            10,
            Duration::from_secs(5),
        )
        .unwrap();

        let resp = client.get_text(&format!("{base_url}/retry")).await.unwrap();
        assert_eq!(resp.status, 200);
        assert_eq!(resp.body, "recovered");
        assert_eq!(resp.bytes, 9);
        assert_eq!(
            client.stats(),
            HttpStats {
                requests_ok: 1,
                requests_error: 2,
            }
        );
    }

    #[tokio::test]
    async fn http_client_fails_after_exhausting_retries_on_persistent_500() {
        let base_url = spawn_mock_server(vec![(500, "boom")]).await;
        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(20).unwrap(),
            3,
            5,
            Duration::from_secs(5),
        )
        .unwrap();

        let err = client
            .get_text(&format!("{base_url}/fail"))
            .await
            .unwrap_err();
        let msg = format!("{err:#}");
        assert!(msg.contains("500"), "expected status 500 in error: {msg}");
        assert_eq!(
            client.stats(),
            HttpStats {
                requests_ok: 0,
                requests_error: 4,
            }
        );
    }

    #[tokio::test]
    async fn http_client_does_not_retry_non_429_4xx_errors() {
        let base_url = spawn_mock_server(vec![(404, "not found"), (200, "should not reach")]).await;
        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(20).unwrap(),
            3,
            5,
            Duration::from_secs(5),
        )
        .unwrap();

        let err = client
            .get_text(&format!("{base_url}/missing"))
            .await
            .unwrap_err();
        assert!(format!("{err:#}").contains("404"));
        assert_eq!(
            client.stats(),
            HttpStats {
                requests_ok: 0,
                requests_error: 1,
            }
        );
    }

    #[tokio::test]
    async fn http_client_accepts_206_partial_content() {
        let base_url = spawn_mock_server(vec![(206, "[]")]).await;
        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(20).unwrap(),
            3,
            5,
            Duration::from_secs(5),
        )
        .unwrap();

        let resp = client.get_text(&format!("{base_url}/vtex")).await.unwrap();
        assert_eq!(resp.status, 206);
        assert_eq!(resp.body, "[]");
    }

    #[tokio::test]
    async fn http_client_reports_wire_content_length_and_chunked_fallback() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        tokio::spawn(async move {
            for idx in 0..3 {
                let Ok((mut socket, _)) = listener.accept().await else {
                    break;
                };
                let mut buf = [0u8; 2048];
                let _ = socket.read(&mut buf).await;
                match idx {
                    0 => {
                        let header = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=iso-8859-1\r\nContent-Length: 4\r\nConnection: close\r\n\r\n";
                        let _ = socket.write_all(header).await;
                        let _ = socket.write_all(b"caf\xe9").await;
                    }
                    1 => {
                        let header = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n";
                        let _ = socket.write_all(header).await;
                        let _ = socket.write_all(b"4\r\nok\xff!\r\n0\r\n\r\n").await;
                    }
                    _ => {
                        let raw = b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\nhello world";
                        let _ = socket.write_all(raw).await;
                    }
                }
            }
        });

        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(50).unwrap(),
            1,
            5,
            Duration::from_secs(5),
        )
        .unwrap();
        let base_url = format!("http://{addr}");

        let cl_resp = client
            .get_text(&format!("{base_url}/wire-len"))
            .await
            .unwrap();
        assert_eq!(cl_resp.status, 200);
        assert_eq!(cl_resp.bytes, 4);

        let chunked_resp = client
            .get_text(&format!("{base_url}/chunked"))
            .await
            .unwrap();
        assert_eq!(chunked_resp.status, 200);
        assert_eq!(chunked_resp.bytes, 4);
        assert_eq!(chunked_resp.body, "ok\u{FFFD}!");

        let ascii_resp = client.get_text(&format!("{base_url}/ascii")).await.unwrap();
        assert_eq!(ascii_resp.status, 200);
        assert_eq!(ascii_resp.bytes, 11);
        assert_eq!(ascii_resp.body, "hello world");
    }

    #[tokio::test]
    async fn http_client_returns_response_headers() {
        let raw_response = "HTTP/1.1 200 OK\r\nresources: 0-49/1234\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok".to_string();
        let base_url = spawn_mock_server_raw(vec![raw_response]).await;
        let client = RateLimitedHttpClient::new().unwrap();
        let resp = client.get_text(&base_url).await.unwrap();
        assert_eq!(
            resp.headers.get("resources").and_then(|v| v.to_str().ok()),
            Some("0-49/1234")
        );
    }

    #[tokio::test]
    async fn http_client_sends_configured_user_agent() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let (req_tx, mut req_rx) = tokio::sync::mpsc::channel::<String>(1);

        tokio::spawn(async move {
            if let Ok((mut socket, _)) = listener.accept().await {
                let mut buf = [0u8; 2048];
                let n = socket.read(&mut buf).await.unwrap_or(0);
                let req_str = String::from_utf8_lossy(&buf[..n]).to_string();
                let _ = req_tx.send(req_str).await;
                let resp = "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok";
                let _ = socket.write_all(resp.as_bytes()).await;
            }
        });

        let client = RateLimitedHttpClient::with_user_agent("retail-intel-test/1.0").unwrap();
        let _ = client.get_text(&format!("http://{addr}")).await.unwrap();

        let req = req_rx.recv().await.unwrap();
        let req_lower = req.to_lowercase();
        assert!(
            req_lower.contains("user-agent: retail-intel-test/1.0"),
            "expected user-agent: retail-intel-test/1.0 in request, got:\n{req}"
        );
    }

    #[test]
    fn default_user_agent_identifies_project() {
        let prefix = concat!("retail-intel-pe/", env!("CARGO_PKG_VERSION"), " (");
        assert!(
            DEFAULT_USER_AGENT.starts_with(prefix),
            "expected prefix {prefix}, got {DEFAULT_USER_AGENT}"
        );
        assert!(
            DEFAULT_USER_AGENT.contains("+https://github.com/pcamacho447/tracker-retail-prices"),
            "expected repo url in user agent, got {DEFAULT_USER_AGENT}"
        );
        assert!(DEFAULT_USER_AGENT.is_ascii());
        assert!(HeaderValue::from_str(DEFAULT_USER_AGENT).is_ok());
    }

    #[tokio::test]
    async fn http_client_sends_default_user_agent() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let (req_tx, mut req_rx) = tokio::sync::mpsc::channel::<String>(1);

        tokio::spawn(async move {
            if let Ok((mut socket, _)) = listener.accept().await {
                let mut buf = [0u8; 2048];
                let n = socket.read(&mut buf).await.unwrap_or(0);
                let req_str = String::from_utf8_lossy(&buf[..n]).to_string();
                let _ = req_tx.send(req_str).await;
                let resp = "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok";
                let _ = socket.write_all(resp.as_bytes()).await;
            }
        });

        let client = RateLimitedHttpClient::new().unwrap();
        let _ = client.get_text(&format!("http://{addr}")).await.unwrap();

        let req = req_rx.recv().await.unwrap();
        let req_lower = req.to_lowercase();
        assert!(
            req_lower.contains("user-agent: retail-intel-pe/"),
            "expected user-agent: retail-intel-pe/ in request, got:\n{req}"
        );
    }

    #[tokio::test]
    async fn blocking_status_detects_403_and_429_but_not_500() {
        // 1. 403 forbidden (non-retryable)
        let base_403 = spawn_mock_server(vec![(403, "forbidden")]).await;
        let client_fast = RateLimitedHttpClient::with_config(
            NonZeroU32::new(50).unwrap(),
            1,
            5,
            Duration::from_secs(5),
        )
        .unwrap();

        let err_403 = client_fast
            .get_text(&format!("{base_403}/test-403"))
            .await
            .unwrap_err();
        assert_eq!(blocking_status(&err_403), Some(403));

        // Wrapped in .context("x")
        let err_403_ctx = err_403.context("wrapping context");
        assert_eq!(blocking_status(&err_403_ctx), Some(403));

        // 2. 429 too many requests (retryable, repeated on all retries)
        let base_429 = spawn_mock_server(vec![(429, "rate limited"), (429, "rate limited")]).await;
        let err_429 = client_fast
            .get_text(&format!("{base_429}/test-429"))
            .await
            .unwrap_err();
        assert_eq!(blocking_status(&err_429), Some(429));

        // 3. 500 internal server error (retryable, repeated on all retries) -> should be None
        let base_500 = spawn_mock_server(vec![(500, "server error"), (500, "server error")]).await;
        let err_500 = client_fast
            .get_text(&format!("{base_500}/test-500"))
            .await
            .unwrap_err();
        assert_eq!(blocking_status(&err_500), None);
    }

    #[test]
    fn compute_backoff_ms_uses_4s_base_for_5xx_and_keeps_500ms_for_other_errors() {
        assert_eq!(HTTP_5XX_MIN_BASE_BACKOFF_MS, 4_000);

        // 5xx with production base (500ms): 4s, 8s, 16s (28s total to clear CDN negative-cache TTL)
        assert_eq!(compute_backoff_ms(500, 0, true, None), 4_000);
        assert_eq!(compute_backoff_ms(500, 1, true, None), 8_000);
        assert_eq!(compute_backoff_ms(500, 2, true, None), 16_000);

        // 429 or transport error with production base (500ms): keeps 500ms, 1000ms, 2000ms
        assert_eq!(compute_backoff_ms(500, 0, false, None), 500);
        assert_eq!(compute_backoff_ms(500, 1, false, None), 1_000);
        assert_eq!(compute_backoff_ms(500, 2, false, None), 2_000);

        // Test clients with small base (<500ms) remain fast
        assert_eq!(compute_backoff_ms(5, 0, true, None), 5);
        assert_eq!(compute_backoff_ms(5, 2, true, None), 20);

        // Retry-After overrides if larger
        assert_eq!(compute_backoff_ms(500, 0, true, Some(10_000)), 10_000);
        assert_eq!(compute_backoff_ms(500, 0, true, Some(1_000)), 4_000);
    }

    #[test]
    fn apply_upward_jitter_ms_bounds_and_monotonicity() {
        // Below 4ms: no jitter
        assert_eq!(apply_upward_jitter_ms(0, u64::MAX), 0);
        assert_eq!(apply_upward_jitter_ms(3, u64::MAX), 3);

        // 4_000ms -> [4_000, 5_000]
        assert_eq!(apply_upward_jitter_ms(4_000, 0), 4_000);
        assert_eq!(apply_upward_jitter_ms(4_000, u64::MAX), 5_000);

        let low = apply_upward_jitter_ms(4_000, u64::MAX / 4);
        let mid = apply_upward_jitter_ms(4_000, u64::MAX / 2);
        let high = apply_upward_jitter_ms(4_000, (u64::MAX / 4) * 3);
        assert!(4_000 <= low && low <= mid && mid <= high && high <= 5_000);
    }

    #[test]
    fn compute_backoff_with_jitter_ms_never_undercuts_retry_after() {
        // Even with sample = 0, Retry-After is respected
        assert_eq!(
            compute_backoff_with_jitter_ms(500, 0, false, Some(12_000), 0),
            12_000
        );
        // If jittered backoff exceeds Retry-After, jittered value wins
        assert_eq!(
            compute_backoff_with_jitter_ms(500, 0, true, Some(4_500), u64::MAX),
            5_000
        );
        // If Retry-After is smaller than floor, floor is preserved
        assert_eq!(
            compute_backoff_with_jitter_ms(500, 0, true, Some(1_000), 0),
            4_000
        );
    }

    #[test]
    fn compute_backoff_with_jitter_ms_5xx_preserves_cdn_ttl_floor() {
        for sample in [0, 1, u64::MAX / 2, u64::MAX - 1, u64::MAX] {
            let a0 = compute_backoff_with_jitter_ms(500, 0, true, None, sample);
            let a1 = compute_backoff_with_jitter_ms(500, 1, true, None, sample);
            let a2 = compute_backoff_with_jitter_ms(500, 2, true, None, sample);
            assert!((4_000..=5_000).contains(&a0));
            assert!((8_000..=10_000).contains(&a1));
            assert!((16_000..=20_000).contains(&a2));
            let sum = a0 + a1 + a2;
            assert!((28_000..=35_000).contains(&sum));
        }
    }

    #[tokio::test]
    async fn http_client_sleep_uses_injected_jitter_source() {
        fn fixed_max_jitter() -> u64 {
            u64::MAX
        }

        let client = RateLimitedHttpClient::with_config(
            NonZeroU32::new(100).unwrap(),
            1,
            40,
            Duration::from_secs(2),
        )
        .unwrap()
        .with_jitter_source(fixed_max_jitter);

        let start = Instant::now();
        client
            .sleep_backoff(0, "https://example.test", "test", false, None)
            .await;
        // 40ms + 25% = 50ms
        assert!(start.elapsed() >= Duration::from_millis(45));
    }

    #[test]
    fn default_jitter_sample_produces_varying_values() {
        let samples: Vec<u64> = (0..16).map(|_| default_jitter_sample()).collect();
        let first = samples[0];
        assert!(samples.iter().any(|&s| s != first));
    }
}
