//! `thumb://` — images and audio for the UI, with a disk cache.
//!
//! The webview asks for `thumb://localhost/<encoded source>` where the source is
//!   `srv:<path>`   a path on the active media server (sent with its auth headers)
//!   `https://…`    a public image (YouTube thumbnails, MediUX cards)
//!   `file:<path>`  a local asset file (posters on disk, theme.mp3 previews)
//!
//! Remote images are cached under the app cache folder keyed by a hash of the
//! full URL, so scrolling a 3,000-poster library is served from disk after the
//! first pass. A semaphore keeps the media server from being flooded.

use std::path::{Path, PathBuf};
use std::sync::{Arc, OnceLock};

use percent_encoding::percent_decode_str;
use sha2::{Digest, Sha256};
use tauri::http::{header, Request, Response, StatusCode};
use tokio::sync::Semaphore;

use crate::engine::Engine;

static CLIENT: OnceLock<reqwest::Client> = OnceLock::new();
static LIMIT: OnceLock<Semaphore> = OnceLock::new();

fn client() -> &'static reqwest::Client {
    CLIENT.get_or_init(|| {
        reqwest::Client::builder()
            .user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AssetManager/2.0")
            .timeout(std::time::Duration::from_secs(30))
            .pool_max_idle_per_host(16)
            .build()
            .expect("http client")
    })
}

fn limit() -> &'static Semaphore {
    LIMIT.get_or_init(|| Semaphore::new(12))
}

fn respond(status: StatusCode, mime: &str, body: Vec<u8>) -> Response<Vec<u8>> {
    Response::builder()
        .status(status)
        .header(header::CONTENT_TYPE, mime)
        .header(header::CACHE_CONTROL, "max-age=86400")
        .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")
        .body(body)
        .unwrap()
}

fn not_found() -> Response<Vec<u8>> {
    respond(StatusCode::NOT_FOUND, "text/plain", b"not found".to_vec())
}

/// Content type from the first bytes; servers are not always truthful.
fn sniff(bytes: &[u8]) -> &'static str {
    match bytes {
        [0xFF, 0xD8, ..] => "image/jpeg",
        [0x89, b'P', b'N', b'G', ..] => "image/png",
        [b'G', b'I', b'F', ..] => "image/gif",
        [b'R', b'I', b'F', b'F', _, _, _, _, b'W', b'E', b'B', b'P', ..] => "image/webp",
        [b'I', b'D', b'3', ..] | [0xFF, 0xFB, ..] | [0xFF, 0xF3, ..] | [0xFF, 0xF2, ..] => "audio/mpeg",
        _ => "application/octet-stream",
    }
}

fn local_mime(path: &Path) -> Option<&'static str> {
    let ext = path.extension()?.to_str()?.to_ascii_lowercase();
    Some(match ext.as_str() {
        "jpg" | "jpeg" => "image/jpeg",
        "png" => "image/png",
        "webp" => "image/webp",
        "mp3" => "audio/mpeg",
        "m4a" => "audio/mp4",
        // YouTube previews (downloaded by the engine) and trailers.
        "mp4" | "m4v" => "video/mp4",
        "webm" => "video/webm",
        _ => return None, // only media assets, never arbitrary files
    })
}

pub fn cache_dir(app: &tauri::AppHandle) -> PathBuf {
    use tauri::Manager;
    app.path()
        .app_cache_dir()
        .unwrap_or_else(|_| std::env::temp_dir().join("AssetManager"))
        .join("thumbs")
}

pub async fn handle(engine: Arc<Engine>, cache: PathBuf, request: Request<Vec<u8>>) -> Response<Vec<u8>> {
    let raw = request.uri().path().trim_start_matches('/');
    let source = percent_decode_str(raw).decode_utf8_lossy().into_owned();
    if let Some(path) = source.strip_prefix("file:") {
        let range = request
            .headers()
            .get(header::RANGE)
            .and_then(|v| v.to_str().ok())
            .map(String::from);
        return serve_file(Path::new(path), range).await;
    }
    let (url, headers) = if let Some(path) = source.strip_prefix("srv:") {
        let Ok(auth) = engine.auth().await else { return not_found() };
        let base = auth.get("base_url").and_then(|v| v.as_str()).unwrap_or_default();
        if base.is_empty() {
            return not_found();
        }
        let headers: Vec<(String, String)> = auth
            .get("headers")
            .and_then(|h| h.as_object())
            .map(|h| {
                h.iter()
                    .filter_map(|(k, v)| v.as_str().map(|v| (k.clone(), v.to_string())))
                    .collect()
            })
            .unwrap_or_default();
        (format!("{base}{path}"), headers)
    } else if source.starts_with("https://") || source.starts_with("http://") {
        (source.clone(), vec![])
    } else {
        return not_found();
    };

    let key = format!("{:x}", Sha256::digest(url.as_bytes()));
    let file = cache.join(&key[..2]).join(&key);
    if let Ok(bytes) = tokio::fs::read(&file).await {
        let mime = sniff(&bytes);
        return respond(StatusCode::OK, mime, bytes);
    }

    let _permit = limit().acquire().await;
    // Another request may have filled the cache while this one waited.
    if let Ok(bytes) = tokio::fs::read(&file).await {
        return respond(StatusCode::OK, sniff(&bytes), bytes);
    }
    let mut req = client().get(&url);
    for (k, v) in &headers {
        req = req.header(k, v);
    }
    let Ok(resp) = req.send().await else { return not_found() };
    if !resp.status().is_success() {
        return not_found();
    }
    let Ok(bytes) = resp.bytes().await else { return not_found() };
    let bytes = bytes.to_vec();
    if bytes.is_empty() {
        return not_found();
    }
    if let Some(parent) = file.parent() {
        let _ = tokio::fs::create_dir_all(parent).await;
    }
    let tmp = file.with_extension("part");
    if tokio::fs::write(&tmp, &bytes).await.is_ok() {
        let _ = tokio::fs::rename(&tmp, &file).await;
    }
    respond(StatusCode::OK, sniff(&bytes), bytes)
}

/// Largest slice returned for an open-ended range ("bytes=N-"). Players ask
/// for the rest as they go, so a preview never has to sit in memory whole.
const MAX_RANGE: u64 = 4 * 1024 * 1024;

async fn serve_file(path: &Path, range: Option<String>) -> Response<Vec<u8>> {
    use tokio::io::{AsyncReadExt, AsyncSeekExt};

    let Some(mime) = local_mime(path) else { return not_found() };
    let Ok(mut file) = tokio::fs::File::open(path).await else { return not_found() };
    let Ok(meta) = file.metadata().await else { return not_found() };
    let total = meta.len();
    // Audio and video elements seek with Range requests.
    if let Some(spec) = range.as_deref().and_then(|r| r.strip_prefix("bytes=")) {
        let mut parts = spec.splitn(2, '-');
        let start: u64 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(0);
        let last = total.saturating_sub(1);
        let end: u64 = match parts.next().and_then(|s| s.parse::<u64>().ok()) {
            Some(end) => end.min(last),
            None => (start + MAX_RANGE - 1).min(last),
        };
        if start <= end && start < total {
            let mut body = vec![0u8; (end - start + 1) as usize];
            if file.seek(std::io::SeekFrom::Start(start)).await.is_err()
                || file.read_exact(&mut body).await.is_err()
            {
                return not_found();
            }
            return Response::builder()
                .status(StatusCode::PARTIAL_CONTENT)
                .header(header::CONTENT_TYPE, mime)
                .header(header::ACCEPT_RANGES, "bytes")
                .header(header::CONTENT_RANGE, format!("bytes {start}-{end}/{total}"))
                .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                .body(body)
                .unwrap();
        }
    }
    let mut body = Vec::with_capacity(total as usize);
    if file.read_to_end(&mut body).await.is_err() {
        return not_found();
    }
    Response::builder()
        .status(StatusCode::OK)
        .header(header::CONTENT_TYPE, mime)
        .header(header::ACCEPT_RANGES, "bytes")
        .header(header::CACHE_CONTROL, "no-cache")
        .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")
        .body(body)
        .unwrap()
}

/// Size of the image cache in bytes.
pub fn cache_size(dir: &Path) -> u64 {
    fn walk(dir: &Path) -> u64 {
        std::fs::read_dir(dir)
            .map(|entries| {
                entries
                    .flatten()
                    .map(|e| match e.metadata() {
                        Ok(m) if m.is_dir() => walk(&e.path()),
                        Ok(m) => m.len(),
                        Err(_) => 0,
                    })
                    .sum()
            })
            .unwrap_or(0)
    }
    walk(dir)
}
