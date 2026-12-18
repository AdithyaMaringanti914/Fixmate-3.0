use serde::Serialize;
use std::collections::VecDeque;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::menu::{MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

const MAX_LOG_LINES: usize = 120;

#[derive(Clone, Serialize)]
pub struct BackendStatus {
    pub state: String, // "starting" | "ready" | "error"
    pub url: String,
    pub port: u16,
    pub python_path: String,
    pub netra_root: String,
    pub logs: Vec<String>,
    pub error: Option<String>,
}

struct BackendInner {
    child: Option<Child>,
    state: String,
    port: u16,
    url: String,
    python_path: String,
    netra_root: String,
    logs: VecDeque<String>,
    error: Option<String>,
    generation: u64,
}

impl BackendInner {
    fn new() -> Self {
        Self {
            child: None,
            state: "starting".to_string(),
            port: 5050,
            url: "http://127.0.0.1:5050".to_string(),
            python_path: String::new(),
            netra_root: String::new(),
            logs: VecDeque::with_capacity(MAX_LOG_LINES),
            error: None,
            generation: 0,
        }
    }

    fn push_log(&mut self, line: String) {
        if self.logs.len() >= MAX_LOG_LINES {
            self.logs.pop_front();
        }
        self.logs.push_back(line);
    }

    fn snapshot(&self) -> BackendStatus {
        BackendStatus {
            state: self.state.clone(),
            url: self.url.clone(),
            port: self.port,
            python_path: self.python_path.clone(),
            netra_root: self.netra_root.clone(),
            logs: self.logs.iter().cloned().collect(),
            error: self.error.clone(),
        }
    }
}

#[derive(Clone)]
struct BackendManager {
    inner: Arc<Mutex<BackendInner>>,
}

impl BackendManager {
    fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(BackendInner::new())),
        }
    }

    fn stop(&self) {
        let child_opt = {
            let mut guard = self.inner.lock().unwrap();
            guard.generation += 1;
            guard.child.take()
        };

        if let Some(mut child) = child_opt {
            let pid = child.id();
            #[cfg(windows)]
            {
                let _ = Command::new("taskkill")
                    .args(["/PID", &pid.to_string(), "/T", "/F"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .status();
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    fn start(&self, app: AppHandle) {
        self.stop();

        let netra_root = match find_netra_root() {
            Some(p) => p,
            None => {
                let msg = "Could not locate Netra backend (app.py). Set NETRA_ROOT environment variable.".to_string();
                let mut guard = self.inner.lock().unwrap();
                guard.state = "error".to_string();
                guard.error = Some(msg.clone());
                guard.push_log(format!("[ERROR] {}", msg));
                let _ = app.emit("backend-error", msg);
                return;
            }
        };

        let python_exe = find_python_exe(&netra_root);
        let port = pick_available_port(5050);
        let url = format!("http://127.0.0.1:{}", port);

        let generation = {
            let mut guard = self.inner.lock().unwrap();
            guard.generation += 1;
            guard.state = "starting".to_string();
            guard.port = port;
            guard.url = url.clone();
            guard.python_path = python_exe.to_string_lossy().to_string();
            guard.netra_root = netra_root.to_string_lossy().to_string();
            guard.error = None;
            guard.logs.clear();
            guard.push_log(format!("[BOOT] Netra root: {}", netra_root.display()));
            guard.push_log(format!("[BOOT] Python: {}", python_exe.display()));
            guard.push_log(format!("[BOOT] Binding local server on {}", url));
            guard.generation
        };

        let _ = app.emit(
            "backend-log",
            format!("[BOOT] Launching Flask AI Engine on {}...", url),
        );

        let mut cmd = Command::new(&python_exe);
        cmd.arg("app.py")
            .current_dir(&netra_root)
            .env("AI_TS_NO_ELEVATE", "1")
            .env("AI_TS_OPEN_BROWSER", "0")
            .env("AI_TS_DEBUG", "0")
            .env("AI_TS_RELOAD", "0")
            .env("AI_TS_PORT", port.to_string())
            .env("AI_TS_URL", &url)
            .env("PYTHONUNBUFFERED", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .env("TF_ENABLE_ONEDNN_OPTS", "0")
            .env("TF_CPP_MIN_LOG_LEVEL", "3")
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let msg = format!(
                    "Failed to spawn Python ({}): {}",
                    python_exe.display(),
                    e
                );
                let mut guard = self.inner.lock().unwrap();
                guard.state = "error".to_string();
                guard.error = Some(msg.clone());
                guard.push_log(format!("[ERROR] {}", msg));
                let _ = app.emit("backend-error", msg);
                return;
            }
        };

        if let Some(stdout) = child.stdout.take() {
            let inner = self.inner.clone();
            let app_handle = app.clone();
            thread::spawn(move || {
                let reader = BufReader::new(stdout);
                for line in reader.lines().map_while(Result::ok) {
                    let trimmed = line.trim().to_string();
                    if trimmed.is_empty() {
                        continue;
                    }
                    {
                        let mut guard = inner.lock().unwrap();
                        guard.push_log(trimmed.clone());
                    }
                    let _ = app_handle.emit("backend-log", trimmed);
                }
            });
        }

        if let Some(stderr) = child.stderr.take() {
            let inner = self.inner.clone();
            let app_handle = app.clone();
            thread::spawn(move || {
                let reader = BufReader::new(stderr);
                for line in reader.lines().map_while(Result::ok) {
                    let trimmed = line.trim().to_string();
                    if trimmed.is_empty() {
                        continue;
                    }
                    {
                        let mut guard = inner.lock().unwrap();
                        guard.push_log(trimmed.clone());
                    }
                    let _ = app_handle.emit("backend-log", trimmed);
                }
            });
        }

        {
            let mut guard = self.inner.lock().unwrap();
            guard.child = Some(child);
        }

        // Background health poller
        let inner = self.inner.clone();
        let app_handle = app.clone();
        thread::spawn(move || {
            let deadline = Instant::now() + Duration::from_secs(120);
            while Instant::now() < deadline {
                // Check generation & whether child exited early
                {
                    let mut guard = inner.lock().unwrap();
                    if guard.generation != generation {
                        return;
                    }
                    if let Some(ref mut child) = guard.child {
                        if let Ok(Some(status)) = child.try_wait() {
                            let msg = format!(
                                "Flask backend exited prematurely with status: {}",
                                status
                            );
                            guard.state = "error".to_string();
                            guard.error = Some(msg.clone());
                            guard.push_log(format!("[ERROR] {}", msg));
                            let _ = app_handle.emit("backend-error", msg);
                            return;
                        }
                    }
                }

                if check_health(port) {
                    let ready_url = {
                        let mut guard = inner.lock().unwrap();
                        if guard.generation != generation {
                            return;
                        }
                        guard.state = "ready".to_string();
                        let ready_url = guard.url.clone();
                        guard.push_log(format!("[READY] Netra AI Engine online at {}", ready_url));
                        ready_url
                    };

                    let _ = app_handle.emit("backend-ready", ready_url.clone());

                    // Give splash screen a brief moment to show READY state, then navigate
                    thread::sleep(Duration::from_millis(300));
                    if let Some(win) = app_handle.get_webview_window("main") {
                        if let Ok(parsed) = ready_url.parse() {
                            let _ = win.navigate(parsed);
                        }
                    }
                    return;
                }

                thread::sleep(Duration::from_millis(400));
            }

            let msg = "Timed out waiting for Netra Flask backend (/health) to become ready.".to_string();
            let mut guard = inner.lock().unwrap();
            if guard.generation == generation {
                guard.state = "error".to_string();
                guard.error = Some(msg.clone());
                guard.push_log(format!("[ERROR] {}", msg));
                let _ = app_handle.emit("backend-error", msg);
            }
        });
    }
}

fn find_netra_root() -> Option<PathBuf> {
    if let Ok(env_root) = std::env::var("NETRA_ROOT") {
        let p = PathBuf::from(env_root);
        if p.join("app.py").exists() {
            return Some(p);
        }
    }

    if let Ok(exe) = std::env::current_exe() {
        for ancestor in exe.ancestors() {
            if ancestor.join("app.py").exists() {
                return Some(ancestor.to_path_buf());
            }
        }
    }

    if let Ok(cwd) = std::env::current_dir() {
        for ancestor in cwd.ancestors() {
            if ancestor.join("app.py").exists() {
                return Some(ancestor.to_path_buf());
            }
        }
    }

    // Compile-time fallback: <netra>/desktop/src-tauri -> <netra>
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    if let Some(netra_dir) = manifest_dir.parent().and_then(|p| p.parent()) {
        if netra_dir.join("app.py").exists() {
            return Some(netra_dir.to_path_buf());
        }
    }

    None
}

fn python_has_modules(python_exe: &Path, modules: &str) -> bool {
    let mut cmd = Command::new(python_exe);
    cmd.args(["-c", modules])
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.status().map(|s| s.success()).unwrap_or(false)
}

fn find_python_exe(netra_root: &Path) -> PathBuf {
    if let Ok(py) = std::env::var("NETRA_PYTHON") {
        let p = PathBuf::from(py);
        if p.exists() {
            return p;
        }
    }

    let mut candidates: Vec<PathBuf> = Vec::new();
    let local_venv = netra_root.join(".venv").join("Scripts").join("python.exe");
    if local_venv.exists() {
        candidates.push(local_venv);
    }
    if let Some(parent_venv) = netra_root
        .parent()
        .map(|p| p.join(".venv").join("Scripts").join("python.exe"))
    {
        if parent_venv.exists() {
            candidates.push(parent_venv);
        }
    }
    let alt_venv = netra_root.join("venv").join("Scripts").join("python.exe");
    if alt_venv.exists() {
        candidates.push(alt_venv);
    }
    candidates.push(PathBuf::from("python"));

    // Prefer a Python environment that has the full Netra stack (Flask + Vision GUI automation)
    for c in &candidates {
        if python_has_modules(c, "import flask, pyautogui, mss") {
            return c.clone();
        }
    }
    // Fallback: any Python with Flask
    for c in &candidates {
        if python_has_modules(c, "import flask") {
            return c.clone();
        }
    }

    candidates.into_iter().next().unwrap_or_else(|| PathBuf::from("python"))
}

fn pick_available_port(preferred: u16) -> u16 {
    if TcpListener::bind(("127.0.0.1", preferred)).is_ok() {
        return preferred;
    }
    if let Ok(listener) = TcpListener::bind(("127.0.0.1", 0)) {
        if let Ok(addr) = listener.local_addr() {
            return addr.port();
        }
    }
    preferred
}

fn check_health(port: u16) -> bool {
    let addr: SocketAddr = ([127, 0, 0, 1], port).into();
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(600)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));

    let req = format!(
        "GET /health HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
        port
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }

    let mut resp = String::new();
    let _ = stream.read_to_string(&mut resp);
    resp.contains("200 OK") && resp.contains("healthy")
}

fn open_url_in_external_browser(url: &str) {
    #[cfg(windows)]
    {
        let _ = Command::new("cmd")
            .args(["/C", "start", "", url])
            .creation_flags(CREATE_NO_WINDOW)
            .spawn();
    }
    #[cfg(not(windows))]
    {
        let _ = Command::new("xdg-open").arg(url).spawn();
    }
}

#[tauri::command]
fn get_backend_status(manager: tauri::State<'_, BackendManager>) -> BackendStatus {
    manager.inner.lock().unwrap().snapshot()
}

#[tauri::command]
fn restart_backend(app: AppHandle, manager: tauri::State<'_, BackendManager>) {
    manager.start(app);
}

#[tauri::command]
fn open_in_browser(manager: tauri::State<'_, BackendManager>) {
    let url = manager.inner.lock().unwrap().url.clone();
    open_url_in_external_browser(&url);
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let show_item = MenuItemBuilder::with_id("show", "Show NETRA").build(app)?;
    let browser_item = MenuItemBuilder::with_id("open_browser", "Open in External Browser").build(app)?;
    let restart_item = MenuItemBuilder::with_id("restart", "Restart AI Engine").build(app)?;
    let quit_item = MenuItemBuilder::with_id("quit", "Quit NETRA").build(app)?;

    let menu = MenuBuilder::new(app)
        .item(&show_item)
        .item(&browser_item)
        .separator()
        .item(&restart_item)
        .separator()
        .item(&quit_item)
        .build()?;

    let mut tray_builder = TrayIconBuilder::new()
        .menu(&menu)
        .tooltip("NETRA — AI Windows Troubleshooter")
        .on_menu_event(|app, event| match event.id().as_ref() {
            "show" => {
                if let Some(win) = app.get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.unminimize();
                    let _ = win.set_focus();
                }
            }
            "open_browser" => {
                let manager = app.state::<BackendManager>();
                let url = manager.inner.lock().unwrap().url.clone();
                open_url_in_external_browser(&url);
            }
            "restart" => {
                let manager = app.state::<BackendManager>();
                manager.start(app.clone());
            }
            "quit" => {
                let manager = app.state::<BackendManager>();
                manager.stop();
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let app = tray.app_handle();
                if let Some(win) = app.get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.unminimize();
                    let _ = win.set_focus();
                }
            }
        });

    if let Some(icon) = app.default_window_icon() {
        tray_builder = tray_builder.icon(icon.clone());
    }

    tray_builder.build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let manager = BackendManager::new();
    let manager_for_exit = manager.clone();

    let app = tauri::Builder::default()
        .manage(manager.clone())
        .invoke_handler(tauri::generate_handler![
            get_backend_status,
            restart_backend,
            open_in_browser
        ])
        .setup(move |app| {
            let handle = app.handle().clone();
            let _ = setup_tray(&handle);
            manager.start(handle);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building NETRA desktop application");

    app.run(move |_app_handle, event| {
        if let RunEvent::Exit = event {
            manager_for_exit.stop();
        }
    });
}
