//! Asset Manager desktop shell: window, engine supervision, and image cache.

mod engine;
mod thumbs;
mod youtube;

use std::sync::Arc;

use serde_json::Value;
use tauri::{Manager, RunEvent};

use engine::Engine;

#[tauri::command]
async fn engine_call(
    engine: tauri::State<'_, Arc<Engine>>,
    method: String,
    params: Option<Value>,
) -> Result<Value, String> {
    engine.call(&method, params.unwrap_or(Value::Null)).await
}

#[tauri::command]
async fn engine_restart(engine: tauri::State<'_, Arc<Engine>>) -> Result<(), String> {
    engine.restart().await
}

#[tauri::command]
fn image_cache_size(app: tauri::AppHandle) -> u64 {
    thumbs::cache_size(&thumbs::cache_dir(&app))
}

#[tauri::command]
async fn image_cache_clear(app: tauri::AppHandle) -> Result<(), String> {
    let dir = thumbs::cache_dir(&app);
    match tokio::fs::remove_dir_all(&dir).await {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(format!("Could not clear the image cache: {e}")),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let engine = Arc::new(Engine::new(app.handle().clone()));
            app.manage(engine.clone());
            tauri::async_runtime::spawn(async move {
                if let Err(e) = engine.ensure_started().await {
                    eprintln!("{e}");
                }
            });
            Ok(())
        })
        .register_asynchronous_uri_scheme_protocol("thumb", |ctx, request, responder| {
            let app = ctx.app_handle().clone();
            let engine = app.state::<Arc<Engine>>().inner().clone();
            let cache = thumbs::cache_dir(&app);
            tauri::async_runtime::spawn(async move {
                responder.respond(thumbs::handle(engine, cache, request).await);
            });
        })
        .invoke_handler(tauri::generate_handler![
            engine_call,
            engine_restart,
            image_cache_size,
            image_cache_clear,
            youtube::youtube_sign_in
        ])
        .build(tauri::generate_context!())
        .expect("error while building Asset Manager");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            let engine = handle.state::<Arc<Engine>>().inner().clone();
            tauri::async_runtime::block_on(engine.stop());
        }
    });
}
