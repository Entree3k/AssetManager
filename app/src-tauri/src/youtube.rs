//! "Sign in to YouTube": Google's sign-in page in a private app window.
//!
//! Once the account lands on YouTube, the window's cookies are handed to the
//! engine (which keeps them as the cookies.txt yt-dlp uses) and the window
//! closes. The window is private (InPrivate on Windows), so the session lives
//! on only in that file — no browser keeps using it and rotating the cookies
//! out from under yt-dlp. The page is remote content and gets no IPC access:
//! the capability file grants permissions to the main window only.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use serde_json::{json, Value};
use tauri::webview::PageLoadEvent;
use tauri::{AppHandle, Emitter, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

use crate::engine::Engine;

const LABEL: &str = "youtube-signin";
const SIGN_IN_URL: &str = "https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true\
&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue%26app%3Ddesktop%26next%3D%252F";

fn is_youtube(url: &tauri::Url) -> bool {
    url.host_str()
        .is_some_and(|h| h == "youtube.com" || h.ends_with(".youtube.com"))
}

fn wanted(domain: &str) -> bool {
    let d = domain.trim_start_matches('.');
    ["youtube.com", "google.com"]
        .iter()
        .any(|w| d == *w || d.ends_with(&format!(".{w}")))
}

/// Cookies as plain JSON for the engine. Must not run on the main thread
/// (WebView2 deadlocks), so it is always called from a spawned task.
fn collect(window: &WebviewWindow) -> Result<Vec<Value>, String> {
    let cookies = window.cookies().map_err(|e| format!("Could not read the sign-in cookies: {e}"))?;
    Ok(cookies
        .iter()
        .filter(|c| c.domain().is_some_and(wanted))
        .map(|c| {
            json!({
                "name": c.name(),
                "value": c.value(),
                "domain": c.domain().unwrap_or_default(),
                "path": c.path().unwrap_or("/"),
                "secure": c.secure().unwrap_or(false),
                "http_only": c.http_only().unwrap_or(false),
                "expires": c.expires_datetime().map(|d| d.unix_timestamp()).unwrap_or(0),
            })
        })
        .collect())
}

fn signed_in(cookies: &[Value]) -> bool {
    cookies.iter().any(|c| {
        c["name"] == "LOGIN_INFO" && c["domain"].as_str().is_some_and(|d| d.contains("youtube.com"))
    })
}

/// Called after each YouTube page load: save the account once it is there.
async fn try_finish(app: AppHandle, window: WebviewWindow, done: Arc<AtomicBool>) {
    if done.load(Ordering::SeqCst) {
        return;
    }
    let cookies = match tauri::async_runtime::spawn_blocking({
        let window = window.clone();
        move || collect(&window)
    })
    .await
    {
        Ok(Ok(cookies)) => cookies,
        Ok(Err(e)) => {
            let _ = app.emit("youtube-account", json!({"signed_in": false, "error": e}));
            return;
        }
        Err(_) => return,
    };
    if !signed_in(&cookies) || done.swap(true, Ordering::SeqCst) {
        return; // still on the sign-in pages, or already saved
    }
    let engine = app.state::<Arc<Engine>>().inner().clone();
    let payload = match engine.call("youtube.account_save", json!({"cookies": cookies})).await {
        Ok(status) => status,
        Err(e) => {
            done.store(false, Ordering::SeqCst);
            json!({"signed_in": false, "error": e})
        }
    };
    let _ = app.emit("youtube-account", payload);
    let _ = window.close();
}

#[tauri::command]
pub async fn youtube_sign_in(app: AppHandle) -> Result<(), String> {
    if let Some(existing) = app.get_webview_window(LABEL) {
        let _ = existing.unminimize();
        let _ = existing.set_focus();
        return Ok(());
    }
    let done = Arc::new(AtomicBool::new(false));
    let url = SIGN_IN_URL.parse().map_err(|e| format!("{e}"))?;
    let handle = app.clone();
    let flag = done.clone();
    let window = WebviewWindowBuilder::new(&app, LABEL, WebviewUrl::External(url))
        .title("Sign in to YouTube — this window closes by itself when you're done")
        .inner_size(520.0, 760.0)
        .min_inner_size(420.0, 560.0)
        .center()
        .incognito(true)
        .on_page_load(move |window, payload| {
            if payload.event() == PageLoadEvent::Finished && is_youtube(payload.url()) {
                tauri::async_runtime::spawn(try_finish(handle.clone(), window, flag.clone()));
            }
        })
        .build()
        .map_err(|e| format!("Could not open the sign-in window: {e}"))?;
    let handle = app.clone();
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::Destroyed = event {
            if !done.load(Ordering::SeqCst) {
                let _ = handle.emit("youtube-account", json!({"signed_in": false, "cancelled": true}));
            }
        }
    });
    Ok(())
}
