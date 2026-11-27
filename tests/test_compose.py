"""Checks on docker-compose.yml that protect the server's exposure. No Docker needed.

Run:  python -m pytest -q tests
"""

import re
from pathlib import Path

import pytest
import yaml

COMPOSE = yaml.safe_load((Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]


def published_ports():
    for name, svc in SERVICES.items():
        for port in svc.get("ports", []):
            yield name, str(port)


@pytest.mark.parametrize("name,port", list(published_ports()))
def test_published_ports_bind_to_loopback_only(name, port):
    # Docker-published ports bypass the host firewall: only tailscale serve may expose them.
    assert port.startswith("127.0.0.1:"), f"{name} publishes {port} beyond this machine"


def test_hermes_requires_an_api_key():
    key = SERVICES["hermes"]["environment"]["API_SERVER_KEY"]
    assert re.fullmatch(r"\$\{HERMES_API_KEY:\?.+\}", key), key


def test_hermes_api_server_listens_inside_the_network():
    env = SERVICES["hermes"]["environment"]
    assert env["API_SERVER_ENABLED"] == "true"
    assert env["API_SERVER_HOST"] == "0.0.0.0"
    assert "API_SERVER_CORS_ORIGINS" not in env


def test_hermes_image_is_pinned():
    image = SERVICES["hermes"]["image"]
    m = re.fullmatch(r"docker\.io/nousresearch/hermes-agent:\$\{HERMES_TAG:-(v\d+\.\d+\.\d+)\}", image)
    assert m, f"hermes image must default to a vX.Y.Z tag, not latest/stable/main: {image}"


def test_hermes_state_lives_in_data():
    assert "./data/hermes:/opt/data" in SERVICES["hermes"]["volumes"]


def test_open_webui_starts_after_hermes():
    assert "hermes" in SERVICES["open-webui"]["depends_on"]
