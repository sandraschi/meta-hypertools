"""Sampling through a real client with a sampling handler (fleet BUG-118)."""

import importlib
import json
import re
import sys
from unittest.mock import AsyncMock

import httpx2 as httpx  # the HTTP client the openai SDK uses
import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.sampling import SamplingResult
from mcp.types import SamplingCapability, SamplingToolsCapability

from meta_mcp.services.repo_inspiration_service import InspirationContext, RepoInspirationService
from meta_mcp.tools.registries.repo_inspiration import register_repo_inspiration_tools
from meta_mcp.tools.server_builder_sota import generate_sota_package_files
from meta_mcp.utils.github_inspiration import parse_github_url
from meta_mcp.utils.repo_inspiration_profiles import get_profile_limits
from meta_mcp.utils.repo_inspiration_workflow import extract_sampling_text


@pytest.fixture
def generated_server(tmp_path, monkeypatch):
    """A server written by the generator, imported from disk."""
    package = "bug118_demo_mcp"
    for name, content in generate_sota_package_files("bug118-demo-mcp", package, "Demo", "Tester").items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    yield importlib.import_module(f"{package}.mcp_instance").get_mcp()
    for module in [m for m in sys.modules if m.split(".")[0] == package]:
        del sys.modules[module]


async def _run_generated(server, arguments):
    seen = []

    async def llm(messages, params, context) -> str:
        seen.append((messages[0].content.text, sorted(t.name for t in params.tools or [])))
        return "plan ready"

    # Without the tools capability FastMCP skips the client and uses the server's own LLM handler
    caps = SamplingCapability(tools=SamplingToolsCapability())
    async with Client(server, sampling_handler=llm, sampling_capabilities=caps) as client:
        result = await client.call_tool("agentic_bug118_demo_mcp_workflow", arguments)
    return result.data, seen


async def test_generated_workflow_samples_the_host_llm(generated_server):
    out, seen = await _run_generated(generated_server, {"workflow_prompt": "inspect"})
    assert out["sampling_used"] is True
    assert out["result"] == "plan ready"
    assert seen == [("inspect", ["help", "status"])]


async def test_generated_workflow_names_unknown_tools(generated_server):
    out, seen = await _run_generated(
        generated_server, {"workflow_prompt": "inspect", "available_tools": ["no_such_tool"]}
    )
    assert out["success"] is False
    assert "no_such_tool" in out["error"]
    assert not seen


async def _run_with_servers_own_llm(server, monkeypatch, answer, **arguments):
    """Call the workflow from a client without sampling; ``answer`` replaces the LLM's network."""
    handler = server.sampling_handler
    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(handler, "client", handler.client.with_options(http_client=http))
    async with Client(server) as client:
        return (await client.call_tool("agentic_bug118_demo_mcp_workflow", arguments)).data


def _llm_reply(**message):
    reason = "tool_calls" if "tool_calls" in message else "stop"
    choice = {"index": 0, "message": {"role": "assistant", "content": None, **message}, "finish_reason": reason}
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [choice]}
    return httpx.Response(200, json=body)


_CALL_STATUS = [{"id": "c1", "type": "function", "function": {"name": "status", "arguments": "{}"}}]


async def test_generated_server_uses_its_own_llm_without_client_sampling(generated_server, monkeypatch):
    """Fleet BUG-135."""
    seen = []

    def answer(request):
        seen.append(json.loads(request.content)["messages"])
        return _llm_reply(tool_calls=_CALL_STATUS) if len(seen) == 1 else _llm_reply(content="All good.")

    out = await _run_with_servers_own_llm(generated_server, monkeypatch, answer, workflow_prompt="check")
    assert out["sampling_used"] is True, out
    assert out["result"] == "All good."
    assert seen[1][-1]["role"] == "tool"  # the tool ran and its result went back


async def test_generated_workflow_stops_at_max_iterations(generated_server, monkeypatch):
    out = await _run_with_servers_own_llm(
        generated_server,
        monkeypatch,
        lambda request: _llm_reply(tool_calls=_CALL_STATUS),
        workflow_prompt="loop",
        max_iterations=2,
    )
    assert out["success"] is False
    assert "2 iterations" in out["error"]


async def test_generated_workflow_reports_an_llm_failure(generated_server, monkeypatch):
    out = await _run_with_servers_own_llm(
        generated_server,
        monkeypatch,
        lambda request: httpx.Response(404, json={"error": {"message": "model not found"}}),
        workflow_prompt="x",
    )
    assert out["sampling_used"] is False
    assert "model not found" in out["error"]


def test_generated_web_app_allows_lan_origins(generated_server):
    web = importlib.import_module("bug118_demo_mcp.web")
    pattern = next(m.kwargs["allow_origin_regex"] for m in web.app.user_middleware if "allow_origin_regex" in m.kwargs)
    for host in ("192.168.1.20", "10.0.0.5", "100.101.102.103"):
        assert re.fullmatch(pattern, f"http://{host}:10800"), host
    assert not re.fullmatch(pattern, "http://192.168.1.20.evil.com")


async def test_inspire_repo_workflow_uses_the_paths_and_synthesis_from_the_llm(monkeypatch):
    paths = ["src/a.py", "src/b.py"]
    loaded = InspirationContext(
        ref=parse_github_url("https://github.com/o/r"),
        branch="main",
        tree=[{"path": p, "type": "blob", "size": 10} for p in paths],
        truncated=False,
        paths=paths,
        profile="brief",
        limits=get_profile_limits("brief"),
        subpath=None,
        tree_cached=False,
    )
    block = {"success": True, "data": {"text": "src/a.py\nsrc/b.py", "chapters": []}}
    monkeypatch.setattr(RepoInspirationService, "_load_context", AsyncMock(return_value=loaded))
    for step in ("inspire_structure", "inspire_files", "inspire_patterns"):
        monkeypatch.setattr(RepoInspirationService, step, AsyncMock(return_value=block))
    seen = []

    async def llm(messages, params, context) -> str:
        seen.append((params.systemPrompt, messages[0].content.text))
        return "src/b.py" if len(seen) == 1 else "A layered design."

    server = FastMCP("test")
    register_repo_inspiration_tools(server)
    async with Client(server, sampling_handler=llm) as client:
        result = await client.call_tool("inspire_repo_workflow", {"goal": "learn", "url": "https://github.com/o/r"})
    data = result.data["data"]
    assert data["path_pick_sampling"] is True
    assert data["selected_files"] == ["src/b.py"]
    assert data["text"].startswith("A layered design.")
    assert "file paths" in seen[0][0]
    assert "Goal: learn" in seen[0][1]


def test_extract_sampling_text_of_an_empty_result():
    assert extract_sampling_text(SamplingResult(text=None, result=None, history=[])) == ""
