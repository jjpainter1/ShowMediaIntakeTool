fn main() {
    // These names become allow-<command> / deny-<command> permissions.
    // capabilities/default.json references allow-get-backend-config and
    // allow-open-log-folder, so the build fails if they are not declared here.
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(
            tauri_build::AppManifest::new().commands(&["get_backend_config", "open_log_folder"]),
        ),
    )
    .expect("failed to run tauri-build");
}
