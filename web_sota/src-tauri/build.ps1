$ErrorActionPreference = "Stop"
# src-tauri lives under web_sota/, so the repo root is two levels up.
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$BackendExe = "meta-mcp-backend.exe"
$BackendPort = 11220
$Triple = "x86_64-pc-windows-msvc"
$ResourceDir = "$PSScriptRoot\resources"
$DevDir = "$PSScriptRoot\binaries"
New-Item -ItemType Directory -Force -Path $ResourceDir, $DevDir | Out-Null

Write-Host "=== meta-mcp Tauri Release Build ===" -ForegroundColor Cyan

# Step 0: the Rust shell and this script must agree on the installed app's port. The dev default
# (relative /api through the Vite proxy to 10718) differs on purpose.
if (-not (Select-String -Path "$PSScriptRoot\src\backend.rs" -SimpleMatch "BACKEND_PORT: u16 = $BackendPort;" -Quiet)) {
    throw "BACKEND_PORT in src-tauri/src/backend.rs is not $BackendPort"
}
$Version = (Get-Content "$PSScriptRoot\tauri.conf.json" -Raw | ConvertFrom-Json).version

# Step 1: TypeScript lint gate + React frontend build (production API base)
Write-Host "-> [1/4] Building frontend (web_sota)..." -ForegroundColor Yellow
Push-Location (Join-Path $Root "web_sota")
Write-Host "  tsc --noEmit..." -ForegroundColor Gray
npm ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
$tscOut = npx tsc --noEmit 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host $tscOut
    throw "TypeScript compilation failed - fix all errors before building NSIS installer"
}
$env:VITE_API_BASE_URL = "http://127.0.0.1:$BackendPort"
npm run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
if (-not (Select-String -Path "$Root\web_sota\dist\assets\*.js" -SimpleMatch "127.0.0.1:$BackendPort" -Quiet)) {
    throw "Frontend bundle does not contain the installed app's port $BackendPort"
}
Remove-Item Env:\VITE_API_BASE_URL -ErrorAction SilentlyContinue
Pop-Location

# Step 2: PyInstaller backend (onefile)
Write-Host "-> [2/4] PyInstaller backend..." -ForegroundColor Yellow
$specFile = "$Root\meta-mcp-backend.spec"
if (-not (Test-Path $specFile)) { throw "Backend spec file not found at $specFile" }
Push-Location $Root
$fm = "$Root\.venv\Lib\site-packages\fastmcp\__init__.py"
if (Test-Path $fm) {
    $c = Get-Content $fm -Raw
    if ($c -match 'except PackageNotFoundError:\s+    __version__ = _version\("fastmcp"\)') {
        $c = $c -replace 'except PackageNotFoundError:\s+    __version__ = _version\("fastmcp"\)', 'except PackageNotFoundError:
    try:
        __version__ = _version("fastmcp")
    except PackageNotFoundError:
        __version__ = "0.0.0"'
        Set-Content $fm -Value $c -Encoding utf8
        Write-Host "  Patched fastmcp metadata fallback" -ForegroundColor Yellow
    }
}
$pyiExe = "$Root\.venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $pyiExe)) { throw "pyinstaller missing at $pyiExe - run: uv sync --group dev" }
Remove-Item "$Root\dist\$BackendExe" -Force -ErrorAction SilentlyContinue
& $pyiExe "$specFile" --clean --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
Pop-Location

# Gate: smoke-test the frozen binary on an ephemeral port (proves serving,
# not just starting - hits /health and one real JSON route).
$frozenExe = "$Root\dist\$BackendExe"
Write-Host "  Smoke-testing frozen binary (HTTP)..." -ForegroundColor Yellow
# Free ephemeral port and real answers: "still alive after 5 s" proved nothing.
$probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$probe.Start(); $testPort = $probe.LocalEndpoint.Port; $probe.Stop()
$crashLog = "$Root\dist\pyi-crash.log"
# USERPROFILE: the backend keeps its data in ~/.meta_mcp, and the test must not touch the real one.
$smokeHome = "$Root\dist\smoke-home"
New-Item -ItemType Directory -Force -Path $smokeHome | Out-Null
$smokeEnv = @{ PORT = "$testPort"; META_MCP_TAURI = "1"; MCP_PORT = $null; USERPROFILE = $smokeHome }
$oldEnv = @{}
foreach ($k in $smokeEnv.Keys) {
    $oldEnv[$k] = [Environment]::GetEnvironmentVariable($k)
    [Environment]::SetEnvironmentVariable($k, $smokeEnv[$k])
}
$testProc = Start-Process -FilePath $frozenExe -NoNewWindow -PassThru -RedirectStandardError $crashLog -RedirectStandardOutput "$crashLog.out"
foreach ($k in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($k, $oldEnv[$k]) }
$failure = "no HTTP 200 from /health on port $testPort"
try {
    for ($i = 0; $i -lt 90 -and -not $testProc.HasExited; $i++) {
        Start-Sleep -Seconds 1
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$testPort/health" -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -ne 200) { continue }
        } catch { continue }
        $caps = Invoke-RestMethod "http://127.0.0.1:$testPort/api/v1/chat/context" -TimeoutSec 15
        if ([int]$caps.data.tool_count -lt 1) { $failure = "/api/v1/chat/context lists no tools" } else { $failure = $null }
        break
    }
} finally {
    if (-not $testProc.HasExited) { cmd.exe /c "taskkill /F /T /PID $($testProc.Id) >nul 2>&1" }  # /T: the onefile child too
}
if ($failure) { throw "Frozen binary smoke failed: ${failure}`n$(Get-Content $crashLog -Raw -ErrorAction SilentlyContinue)" }
Remove-Item $crashLog, "$crashLog.out" -Force -ErrorAction SilentlyContinue
Write-Host "  HTTP smoke PASSED (health and /api/v1/chat/context on port $testPort)" -ForegroundColor Green

Write-Host "  Smoke-testing frozen binary (stdio MCP handshake)..." -ForegroundColor Yellow
$smokeEnv = @{ PORT = $null; MCP_PORT = $null; USERPROFILE = $smokeHome }
$oldEnv = @{}
foreach ($k in $smokeEnv.Keys) {
    $oldEnv[$k] = [Environment]::GetEnvironmentVariable($k)
    [Environment]::SetEnvironmentVariable($k, $smokeEnv[$k])
}
& "$Root\.venv\Scripts\python.exe" "$Root\scripts\smoke_stdio.py" $frozenExe
$stdioExit = $LASTEXITCODE
foreach ($k in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($k, $oldEnv[$k]) }
if ($stdioExit -ne 0) { throw "Frozen binary failed the stdio MCP handshake" }

# Step 3: Embed in Tauri resources (+ dev fallback) with size gate
Write-Host "-> [3/4] Embedding backend..." -ForegroundColor Yellow
$src = "$Root\dist\$BackendExe"
$sizeMB = (Get-Item $src).Length / 1MB
if ($sizeMB -lt 5) {
    throw "Backend exe is only $([math]::Round($sizeMB, 1)) MB - PyInstaller produced an empty/broken binary. Check build\meta-mcp-backend\warn-*.txt for hidden import warnings."
}
Copy-Item $src "$ResourceDir\$BackendExe" -Force
Copy-Item $src "$DevDir\meta-mcp-backend-$Triple.exe" -Force
Write-Host "  Backend exe: $([math]::Round($sizeMB, 1)) MB" -ForegroundColor Green
$envExample = "$Root\.env.example"
if (Test-Path $envExample) {
    Copy-Item $envExample "$ResourceDir\.env.example" -Force
    Write-Host "  Bundled .env.example (never .env) OK" -ForegroundColor Green
}
Remove-Item "$PSScriptRoot\target\release\$BackendExe" -Force -ErrorAction SilentlyContinue

# Step 4: Single NSIS installer
Write-Host "-> [4/4] Tauri NSIS bundle..." -ForegroundColor Yellow
Push-Location $PSScriptRoot
$env:Path = "$env:USERPROFILE\.cargo\bin;$env:Path"
npx @tauri-apps/cli build --bundles nsis
if ($LASTEXITCODE -ne 0) { throw "Tauri build failed with exit code $LASTEXITCODE" }
Pop-Location

$distDir = Join-Path $Root "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$nsisDir = "$PSScriptRoot\target\release\bundle\nsis"
$installer = "$nsisDir\Meta Hypertools_${Version}_x64-setup.exe"
if (-not (Test-Path $installer)) { throw "Installer not found at $installer" }
Copy-Item $installer "$distDir\meta_mcp-$Version-setup.exe" -Force

Write-Host "=== Build complete ===" -ForegroundColor Green
Write-Host "Ship: $distDir\meta_mcp-$Version-setup.exe"
