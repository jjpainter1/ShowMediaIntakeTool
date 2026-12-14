use std::path::PathBuf;

use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![get_backend_config, open_log_folder])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

fn data_dir() -> Result<PathBuf, String> {
    let local = std::env::var("LOCALAPPDATA").map_err(|_| {
        "Show Media Intake Tool couldn't find its data folder. Open the app from its shortcut."
            .to_string()
    })?;
    if local.trim().is_empty() {
        return Err(
            "Show Media Intake Tool couldn't find its data folder. Open the app from its shortcut."
                .to_string(),
        );
    }
    Ok(PathBuf::from(local).join("ShowMediaIntakeTool"))
}

#[derive(serde::Serialize)]
struct BackendConfig {
    port: u16,
    token: String,
}

#[tauri::command]
fn get_backend_config() -> Result<BackendConfig, String> {
    let path = data_dir()?.join("runtime.json");
    let text = std::fs::read_to_string(&path).map_err(|_| {
        "The backend isn't running yet. Close this window and open the app from its shortcut."
            .to_string()
    })?;
    let value: serde_json::Value = serde_json::from_str(&text).map_err(|_| {
        "The backend's startup file is unreadable. Close the app and open it again.".to_string()
    })?;
    let port = value
        .get("port")
        .and_then(|item| item.as_u64())
        .and_then(|port| u16::try_from(port).ok())
        .ok_or_else(|| {
            "The backend's startup file is missing a port. Close the app and open it again."
                .to_string()
        })?;
    let token = value
        .get("token")
        .and_then(|item| item.as_str())
        .filter(|token| !token.is_empty())
        .ok_or_else(|| {
            "The backend's startup file is missing its token. Close the app and open it again."
                .to_string()
        })?;
    Ok(BackendConfig {
        port,
        token: token.to_string(),
    })
}

#[tauri::command]
fn open_log_folder() -> Result<(), String> {
    let dir = data_dir()?.join("logs");
    let _ = std::fs::create_dir_all(&dir);
    #[cfg(windows)]
    {
        std::process::Command::new("explorer")
            .arg(&dir)
            .spawn()
            .map_err(|_| "Couldn't open the log folder. The path is shown on the launch screen.".to_string())?;
        return Ok(());
    }
    #[cfg(not(windows))]
    {
        let _ = dir;
        Err("Couldn't open the log folder. The path is shown on the launch screen.".to_string())
    }
}
