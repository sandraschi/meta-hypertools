"""HTTP port precedence: MCP_PORT (fleet-wide), then PORT, then 10718."""

from meta_mcp.main import default_port


def test_default():
    assert default_port({}) == 10718


def test_port():
    assert default_port({"PORT": "12000"}) == 12000


def test_mcp_port_wins():
    assert default_port({"MCP_PORT": "39812", "PORT": "12000"}) == 39812
