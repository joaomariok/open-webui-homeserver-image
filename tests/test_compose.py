"""Tests for docker-compose.yml: services that must stay private keep their safe settings.

Run:  python -m pytest -q tests
"""

from pathlib import Path

import pytest
import yaml

COMPOSE = yaml.safe_load((Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text(encoding="utf-8"))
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
