"""The page and address for setting up a phone."""
from fastapi.testclient import TestClient
import pytest

import conftest  # noqa: F401  sets up the temporary library

import importer  # noqa: E402
import loudness  # noqa: E402
import main  # noqa: E402

loudness.start = lambda: None  # no background work while testing
importer.start_worker = lambda: None


@pytest.fixture()
def client():
    with TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000)) as c:
        yield c


@pytest.fixture(autouse=True)
def docker(monkeypatch):
    monkeypatch.setenv("DHWANI_HOST", "192.168.1.20")
    monkeypatch.setenv("DHWANI_PHONE_PORTS", "8001,8444")


def test_a_phone_gets_both_addresses_with_the_ports_in_use(client, monkeypatch):
    expected = {"start": "http://192.168.1.20:8001/phone", "app": "https://192.168.1.20:8444"}
    assert client.get("/api/phone").json() == {"addresses": expected}
    monkeypatch.setenv("DHWANI_HOST", "192.168.1.20, 10.0.0.5")
    assert client.get("/api/phone").json() == {"addresses": expected}


def test_the_page_leads_to_the_certificate_and_the_app(client):
    page = client.get("/phone")
    assert page.status_code == 200
    assert 'href="/dhwani-ca.crt"' in page.text and 'href="https://192.168.1.20:8444"' in page.text


@pytest.mark.parametrize("name", ["DHWANI_HOST", "DHWANI_PHONE_PORTS"])
def test_without_an_address_or_docker_there_is_nothing_to_show(client, monkeypatch, name):
    monkeypatch.setenv(name, "")
    assert client.get("/api/phone").json() == {"addresses": None}
    assert client.get("/phone").status_code == 404


def test_only_at_home(client):
    assert client.get("/phone", headers={"Host": "example.com"}).status_code == 403
