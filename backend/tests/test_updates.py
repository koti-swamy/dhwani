"""Finding out that a newer Dhwani is out."""
from fastapi.testclient import TestClient
import httpx
import pytest

import conftest  # noqa: F401  sets up the temporary library

import importer  # noqa: E402
import loudness  # noqa: E402
import main  # noqa: E402
import updates  # noqa: E402

loudness.start = lambda: None  # no background work while testing
importer.start_worker = lambda: None

NOTES = """This version is faster.

## New

- **Lyrics** open [faster](https://example.com/a), with `less` waiting.
* A sleep timer

## Update

- **Windows:** run it again
"""


@pytest.fixture()
def github(monkeypatch):
    """Stands in for GitHub: set answer to a release or an exception, and see how often it was asked."""

    class Github:
        answer = {"tag_name": "v1.2.0", "body": NOTES}
        asked = 0

        def fetch(self):
            self.asked += 1
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    stand_in, clock = Github(), [1000.0]
    stand_in.clock = clock
    monkeypatch.setattr(updates, "_fetch", stand_in.fetch)
    monkeypatch.setattr(updates, "_release", None)
    monkeypatch.setattr(updates, "_next_check", float("-inf"))
    monkeypatch.setattr(updates, "VERSION", "1.1.1")
    monkeypatch.setattr(updates.time, "monotonic", lambda: clock[0])
    monkeypatch.delenv("DHWANI_UPDATE_CHECK", raising=False)
    return stand_in


def test_a_newer_release_is_reported_with_its_news_as_plain_text(github):
    found = updates.status()
    assert (found["current"], found["latest"]) == ("1.1.1", "1.2.0")
    assert found["news"] == ["Lyrics open faster, with less waiting.", "A sleep timer"]


@pytest.mark.parametrize("tag, newer", [("v1.1.1", False), ("v1.1.0", False), ("v1.10.0", True), ("v2.0.0", True), ("v1.2.0-beta.1", False), ("", False)])
def test_only_a_higher_finished_version_counts(github, tag, newer):
    github.answer = {"tag_name": tag, "body": None}
    assert bool(updates.status()["latest"]) == newer


def test_github_is_asked_once_a_day(github):
    updates.status(), updates.status()
    github.clock[0] += updates.DAY - 1
    updates.status()
    assert github.asked == 1
    github.clock[0] += 2
    updates.status()
    assert github.asked == 2


def test_without_internet_it_stays_quiet_and_tries_again_later(github):
    github.answer = httpx.ConnectError("no internet")
    assert updates.status()["latest"] is None
    updates.status()
    assert github.asked == 1
    github.answer = {"tag_name": "v1.2.0", "body": ""}
    github.clock[0] += updates.RETRY + 1
    assert updates.status()["latest"] == "1.2.0"


def test_a_failed_check_keeps_what_was_known(github):
    updates.status()
    github.answer = httpx.ReadTimeout("slow")
    github.clock[0] += updates.DAY + 1
    assert updates.status()["latest"] == "1.2.0"


def test_it_can_be_turned_off(github, monkeypatch):
    monkeypatch.setenv("DHWANI_UPDATE_CHECK", "0")
    assert updates.status()["latest"] is None and github.asked == 0


def test_the_page_can_ask_only_at_home(github, monkeypatch):
    monkeypatch.setenv("DHWANI_UPDATE_LINK", "1")
    with TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000)) as client:
        assert client.get("/api/update").json()["link"] is True
        assert client.get("/api/update", headers={"Host": "example.com"}).status_code == 403
