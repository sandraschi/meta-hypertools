# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the meta-mcp Tauri sidecar backend.

Entry is the dual-mode mcpb/run_server.py (frozen: MCP_PORT/PORT env wins,
else stdio). See MCPB_PACKAGING_STANDARDS.md section 2.5 and
TAURI_PRODUCTION_PITFALLS.md section E.
"""

import sys
from pathlib import Path

sys.setrecursionlimit(5000)

from PyInstaller.building.build_main import Analysis, EXE, PYZ
from PyInstaller.utils.hooks import collect_all, collect_submodules

# mypyc-compiled packages (tomli) import a shared top-level module whose name is a hash that changes
# with every release, so it is looked up here.
_mypyc_shared = [p.name.split(".")[0] for s in sys.path for p in Path(s).glob("*__mypyc*.pyd")]

_pydantic_all = []
try:
    _pydantic_all = collect_submodules("pydantic")
except Exception:
    _pydantic_all = [
        "pydantic.networks",
        "pydantic.color",
        "pydantic.types",
        "pydantic.v1",
    ]

_cachetools_datas, _cachetools_binaries, _cachetools_hidden = collect_all("cachetools")
_keyvalue_datas, _keyvalue_binaries, _keyvalue_hidden = collect_all("key_value")
_tomli_datas, _tomli_binaries, _tomli_hidden = collect_all("tomli")
_docket_datas, _docket_binaries, _docket_hidden = collect_all("docket")
_burner_datas, _burner_binaries, _burner_hidden = collect_all("burner_redis")

a = Analysis(
    ["mcpb/run_server.py"],
    pathex=["src", "mcpb"],
    # collect_all() yields (source file, target folder) pairs: only Analysis turns those into the right
    # entries. Added to a.datas by hand they landed under the wrong name (docket needs its lua files).
    binaries=_cachetools_binaries + _keyvalue_binaries + _tomli_binaries + _docket_binaries + _burner_binaries,
    datas=[("src/meta_mcp", "meta_mcp")]
    + _cachetools_datas
    + _keyvalue_datas
    + _tomli_datas
    + _docket_datas
    + _burner_datas,
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.httptools_impl",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "cachetools",
        "joserfc",
        "joserfc.jwk",
        "joserfc.jwt",
        "mcp.types",
        "fastmcp",
        "h11",
        "beartype",
        "websockets",
        "sqlite3",
        "jwt",
        "pytz",
        "jsonschema",
        # FastMCP tasks extra (docket): decorator-time require_docket.
        "docket",
        "docket.worker",
        "_strptime",
        "_datetime",
    ]
    + _pydantic_all
    + _cachetools_hidden
    + _keyvalue_hidden
    + _tomli_hidden
    + _mypyc_shared
    + _docket_hidden
    + _burner_hidden
    # key_value installs beartype's import hook, which loads its helpers by name.
    + collect_submodules("beartype"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["hooks/runtime-opentelemetry.py"],
    excludes=["tkinter", "setuptools", "pip", "wheel", "test", "tests", "unittest", "_distutils_hack"],
    noarchive=True,
    optimize=0,
)

# Strip .dist-info but preserve metadata for packages that read their own
# version at runtime. Match on separator-prefixed names so 'mcp-' does not
# swallow 'fastmcp-' (different package).
_keep_dist = ["\\mcp-", "/mcp-", "\\fastmcp-", "/fastmcp-", "\\fastapi-", "/fastapi-", "\\pydantic-", "/pydantic-"]
_keep_start = ("mcp-", "fastmcp-", "fastapi-", "pydantic-", "opentelemetry-", "opentelemetry_", "email_validator-", "email-validator-", "pydocket-", "docket-")
_saved = []
for e in a.datas:
    if not isinstance(e, tuple):
        continue
    dest = str(e[0])
    if ".dist-info" not in dest:
        continue
    if not (any(k in dest for k in _keep_dist) or dest.startswith(_keep_start)):
        continue
    # TOC entries must be (dest, src, typecode) triples; pad bare pairs.
    _saved.append(tuple(e) if len(e) > 2 else (tuple(e) + ("DATA",)))
for _list in [a.datas, a.binaries, a.zipfiles, a.scripts]:
    _list[:] = [e for e in _list if not (isinstance(e, tuple) and ".dist-info" in str(e[0]))]
a.datas.extend(_saved)


SKIP = [
    "torch", "playwright", "bitsandbytes", "llvmlite", "pyarrow", "pymupdf",
    "grpc", "numba", "Cython", "google", "azure", "boto3", "botocore",
    "matplotlib", "PIL", "pandas", "scipy", "sklearn", "onnxruntime",
]
# Compare the top-level package only: a substring match also drops unrelated files.
_skip = {s.lower() for s in SKIP}
a.binaries = [b for b in a.binaries if b[0].replace("\\", "/").split("/")[0].split(".")[0].lower() not in _skip]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="meta-mcp-backend",
    debug=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # console=True: with console=False sys.stderr is None and uvicorn
    # logging crashes (TAURI_PRODUCTION_PITFALLS). The Rust spawn uses
    # CREATE_NO_WINDOW, so no window flashes.
    console=True,
)
