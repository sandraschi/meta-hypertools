# Development

## Start from source

```powershell
git clone https://github.com/sandraschi/meta-hypertools.git
cd meta-hypertools
uv sync --group dev
.\start.ps1
```

uv uses Python 3.13 here (`.python-version`): `lupa<2.6` has no wheels for 3.14.
Dashboard: http://127.0.0.1:10719, REST API: http://127.0.0.1:10718.

## Checks

```powershell
just test      # pytest
just lint      # ruff
just vitest    # dashboard unit tests
just bootstrap # dev dependencies + pre-commit hook
```

## Release builds

```powershell
just build-native  # Windows installer -> dist/meta_mcp-<version>-setup.exe
just mcpb-pack     # Claude Desktop bundle -> dist/
```

The released desktop app is `web_sota/src-tauri/`. `native/` is an older shell that is not
shipped; its recipes are `just legacy-native-build` and `just legacy-native-sidecar`.
Details: [TAURI.md](TAURI.md), [BUILD_LOG.md](../BUILD_LOG.md).
