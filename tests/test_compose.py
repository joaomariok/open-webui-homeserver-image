"""Tests for docker-compose.yml: services that must stay private keep their safe settings.

Run:  python -m pytest -q tests
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
ENV_EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
SERVICES = COMPOSE["services"]


@pytest.fixture
def sharp():
    return SERVICES["sharp-search"]


def test_sharp_search_image_is_pinned(sharp):
    image = sharp["image"]
    assert image.startswith("ghcr.io/belluxx/sharp-search-mcp:")
    assert ":-" in image, "the tag needs a pinned default, not latest"
    assert "latest" not in image


def test_sharp_search_serves_http(sharp):
    assert sharp["command"] == ["--http"]


@pytest.mark.parametrize("name", ["open-webui", "searxng", "sharp-search"])
def test_published_ports_are_loopback_only(name):
    # Docker-published ports bypass the host firewall; tailscale serve publishes them instead.
    for port in SERVICES[name].get("ports", []):
        assert port.startswith("127.0.0.1:"), f"{name} publishes {port} beyond this machine"


def test_seedream_is_not_published():
    assert "ports" not in SERVICES["seedream"]


def test_sharp_search_is_hardened(sharp):
    assert sharp["read_only"] is True
    assert "/tmp" in sharp["tmpfs"]
    assert sharp["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in sharp["security_opt"]
    assert sharp["mem_limit"]


def test_sharp_search_healthcheck_pings_mcp(sharp):
    test = " ".join(sharp["healthcheck"]["test"])
    assert "http://127.0.0.1:8080/mcp" in test
    assert '"method":"ping"' in test


def test_open_webui_starts_after_sharp_search():
    assert "sharp-search" in SERVICES["open-webui"]["depends_on"]


def test_env_example_has_empty_tunnel_token():
    # The template must never carry a real token: exactly one TUNNEL_TOKEN line, with no value.
    lines = [line for line in ENV_EXAMPLE if line.startswith("TUNNEL_TOKEN")]
    assert lines == ["TUNNEL_TOKEN="]


# --- Cloudflare Tunnel (claude.ai connector) -----------------------------------


def networks_of(service):
    """Network names of a service; Compose accepts a list or a map."""
    networks = service.get("networks", ["default"])
    return set(networks)


@pytest.fixture
def cloudflared():
    return SERVICES["cloudflared"]


def test_cloudflared_image_is_pinned(cloudflared):
    image = cloudflared["image"]
    assert image.startswith("cloudflare/cloudflared:${CLOUDFLARED_TAG:-")
    assert "latest" not in image
    default = image.split(":-", 1)[1].rstrip("}")
    version = tuple(int(part) for part in default.split("."))
    assert version >= (2025, 7, 0), f"cloudflared {default} is older than 2025.7.0"


def test_cloudflared_runs_the_remotely_managed_tunnel(cloudflared):
    assert cloudflared["command"] == ["tunnel", "--no-autoupdate", "run"]


def test_cloudflared_is_hardened(cloudflared):
    assert cloudflared["read_only"] is True
    assert cloudflared["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in cloudflared["security_opt"]
    assert cloudflared["mem_limit"]
    assert cloudflared["restart"] == "unless-stopped"


def test_cloudflared_publishes_no_ports(cloudflared):
    assert "ports" not in cloudflared
    assert "expose" not in cloudflared


def test_tunnel_token_comes_from_env(cloudflared):
    # Required variable, never a literal; and never on the command line, where ps shows it.
    assert cloudflared["environment"]["TUNNEL_TOKEN"].startswith("${TUNNEL_TOKEN:?")
    assert not any("token" in str(arg).lower() for arg in cloudflared["command"])


def test_only_cloudflared_and_sharp_search_join_tunnel():
    members = {name for name, service in SERVICES.items() if "tunnel" in networks_of(service)}
    assert members == {"cloudflared", "sharp-search"}


def test_cloudflared_is_only_on_tunnel(cloudflared):
    # Not on default, so it can't reach Open WebUI, Seedream or SearXNG.
    assert networks_of(cloudflared) == {"tunnel"}


def test_tunnel_network_is_not_internal():
    # cloudflared needs outbound internet (including UDP 7844 for QUIC).
    tunnel = COMPOSE["networks"]["tunnel"] or {}
    assert not tunnel.get("internal", False)


def test_sharp_search_keeps_default_network(sharp):
    # Open WebUI reaches it as sharp-search:8080 on the default network.
    assert "default" in networks_of(sharp)
