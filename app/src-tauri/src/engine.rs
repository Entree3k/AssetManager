//! Supervises the Python engine process and speaks its line-delimited JSON
//! protocol (see `core/rpc.py`).
//!
//! Requests from the UI get an id, are written to the engine's stdin, and
//! resolve when the matching response line arrives. Lines without an id are
//! events; they are forwarded to the webview as `engine` events.

use std::collections::HashMap;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use serde_json::{json, Value};
use tauri::{AppHandle, Emitter};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStdin, Command};
use tokio::sync::{oneshot, Mutex, RwLock};

type Reply = oneshot::Sender<Result<Value, String>>;

/// How the engine process is launched.
#[derive(Clone, Debug)]
struct Launch {
    program: PathBuf,
    args: Vec<String>,
    cwd: Option<PathBuf>,
}

struct Running {
    stdin: ChildStdin,
    child: Child,
    generation: u64,
}

pub struct Engine {
    app: AppHandle,
    running: Mutex<Option<Running>>,
    pending: Arc<Mutex<HashMap<u64, Reply>>>,
    next_id: AtomicU64,
    generation: AtomicU64,
    /// Server address + auth headers for image requests, fetched on demand and
    /// dropped whenever settings change.
    pub image_auth: RwLock<Option<Value>>,
}

const ENGINE_NAME: &str = "assetmanager-engine";

fn locate() -> Result<Launch, String> {
    // 1. Explicit override, e.g. ASSETMANAGER_ENGINE="C:\py\python.exe C:\src\engine.py"
    if let Ok(cmd) = std::env::var("ASSETMANAGER_ENGINE") {
        let mut parts = cmd.split_whitespace().map(String::from);
        if let Some(program) = parts.next() {
            return Ok(Launch { program: program.into(), args: parts.collect(), cwd: None });
        }
    }
    // 2. Bundled sidecar next to the app executable (release builds).
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let name = if cfg!(windows) { format!("{ENGINE_NAME}.exe") } else { ENGINE_NAME.into() };
            let candidate = dir.join(name);
            if candidate.is_file() {
                return Ok(Launch { program: candidate, args: vec![], cwd: None });
            }
        }
    }
    // 3. Development: run engine.py from the source checkout with Python.
    let script = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("engine.py");
    if script.is_file() {
        let root = script.parent().map(PathBuf::from);
        let python = std::env::var("ASSETMANAGER_PYTHON")
            .unwrap_or_else(|_| if cfg!(windows) { "python".into() } else { "python3".into() });
        return Ok(Launch {
            program: python.into(),
            args: vec!["-u".into(), script.to_string_lossy().into_owned()],
            cwd: root,
        });
    }
    Err("The Asset Manager engine was not found. Reinstall the app.".into())
}

impl Engine {
    pub fn new(app: AppHandle) -> Self {
        Self {
            app,
            running: Mutex::new(None),
            pending: Arc::new(Mutex::new(HashMap::new())),
            next_id: AtomicU64::new(1),
            generation: AtomicU64::new(0),
            image_auth: RwLock::new(None),
        }
    }

    /// Start the engine if it is not running.
    pub async fn ensure_started(self: &Arc<Self>) -> Result<(), String> {
        let mut guard = self.running.lock().await;
        if guard.is_some() {
            return Ok(());
        }
        let launch = locate()?;
        let mut cmd = Command::new(&launch.program);
        cmd.args(&launch.args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .kill_on_drop(true);
        if let Some(cwd) = &launch.cwd {
            cmd.current_dir(cwd);
        }
        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Could not start the engine ({}): {e}", launch.program.display()))?;
        let stdin = child.stdin.take().ok_or("engine stdin unavailable")?;
        let stdout = child.stdout.take().ok_or("engine stdout unavailable")?;
        let generation = self.generation.fetch_add(1, Ordering::SeqCst) + 1;
        *guard = Some(Running { stdin, child, generation });
        drop(guard);

        let this = Arc::clone(self);
        tauri::async_runtime::spawn(async move {
            let mut lines = BufReader::new(stdout).lines();
            while let Ok(Some(line)) = lines.next_line().await {
                this.on_line(&line).await;
            }
            this.on_exit(generation).await;
        });
        Ok(())
    }

    async fn on_line(&self, line: &str) {
        let Ok(message) = serde_json::from_str::<Value>(line) else {
            return;
        };
        if let Some(id) = message.get("id").and_then(Value::as_u64) {
            if let Some(reply) = self.pending.lock().await.remove(&id) {
                let result = match message.get("error") {
                    Some(err) => Err(err
                        .get("message")
                        .and_then(Value::as_str)
                        .unwrap_or("Engine error")
                        .to_string()),
                    None => Ok(message.get("result").cloned().unwrap_or(Value::Null)),
                };
                let _ = reply.send(result);
            }
            return;
        }
        if let Some(event) = message.get("event").and_then(Value::as_str) {
            if event == "config" {
                *self.image_auth.write().await = None;
            }
            let _ = self.app.emit("engine", &message);
        }
    }

    async fn on_exit(&self, generation: u64) {
        {
            let mut guard = self.running.lock().await;
            if guard.as_ref().map(|r| r.generation) == Some(generation) {
                *guard = None;
            }
        }
        for (_, reply) in self.pending.lock().await.drain() {
            let _ = reply.send(Err("The engine stopped unexpectedly.".into()));
        }
        let _ = self.app.emit("engine", json!({"event": "exit", "data": null}));
    }

    pub async fn call(self: &Arc<Self>, method: &str, params: Value) -> Result<Value, String> {
        self.ensure_started().await?;
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = oneshot::channel();
        self.pending.lock().await.insert(id, tx);
        let line = json!({"id": id, "method": method, "params": params}).to_string() + "\n";
        {
            let mut guard = self.running.lock().await;
            let Some(running) = guard.as_mut() else {
                self.pending.lock().await.remove(&id);
                return Err("The engine is not running.".into());
            };
            if let Err(e) = running.stdin.write_all(line.as_bytes()).await {
                self.pending.lock().await.remove(&id);
                return Err(format!("Could not reach the engine: {e}"));
            }
            let _ = running.stdin.flush().await;
        }
        // Generous: a YouTube search or an unreachable server can take a while,
        // and a preview is a whole (small) video download.
        let limit = if method == "youtube.preview" { 600 } else { 180 };
        match tokio::time::timeout(Duration::from_secs(limit), rx).await {
            Ok(Ok(result)) => result,
            Ok(Err(_)) => Err("The engine stopped unexpectedly.".into()),
            Err(_) => {
                self.pending.lock().await.remove(&id);
                Err(format!("The engine did not answer '{method}' in time."))
            }
        }
    }

    pub async fn restart(self: &Arc<Self>) -> Result<(), String> {
        self.stop().await;
        *self.image_auth.write().await = None;
        self.ensure_started().await
    }

    /// Ask the engine to finish up, then make sure it is gone.
    pub async fn stop(&self) {
        let taken = self.running.lock().await.take();
        if let Some(mut running) = taken {
            let bye = json!({"id": 0, "method": "engine.shutdown"}).to_string() + "\n";
            let _ = running.stdin.write_all(bye.as_bytes()).await;
            let _ = running.stdin.flush().await;
            drop(running.stdin);
            if tokio::time::timeout(Duration::from_secs(6), running.child.wait()).await.is_err() {
                let _ = running.child.kill().await;
            }
        }
    }

    /// Image server address and headers, cached until settings change.
    pub async fn auth(self: &Arc<Self>) -> Result<Value, String> {
        if let Some(auth) = self.image_auth.read().await.clone() {
            return Ok(auth);
        }
        let auth = self.call("image.auth", Value::Null).await?;
        *self.image_auth.write().await = Some(auth.clone());
        Ok(auth)
    }
}
