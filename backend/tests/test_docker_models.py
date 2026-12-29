"""Getting the models for Indian-language lyrics in Docker, without downloading anything."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

import indic
import joint
import voice

spec = importlib.util.spec_from_file_location("docker_models", Path(__file__).resolve().parents[2] / "docker" / "models.py")
models = importlib.util.module_from_spec(spec)
spec.loader.exec_module(models)


@pytest.fixture()
def ready_to_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("DHWANI_INDIC_PYTHON", sys.executable)
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    monkeypatch.setattr(indic, "HOME", tmp_path)
    monkeypatch.setattr(voice, "has_graphics_card", lambda: True)
    return tmp_path


def test_which_python_the_models_use(monkeypatch, tmp_path):
    monkeypatch.setattr(indic, "HOME", tmp_path)
    monkeypatch.delenv("DHWANI_INDIC_PYTHON", raising=False)
    assert joint.python().relative_to(tmp_path).parts[0] == "venv"
    monkeypatch.setenv("DHWANI_INDIC_PYTHON", "/app/lyrics-python")
    assert joint.python() == Path("/app/lyrics-python")


@pytest.mark.parametrize("missing", ["packages", "card", "token"])
def test_nothing_is_fetched_without(ready_to_fetch, monkeypatch, capsys, missing):
    monkeypatch.setattr(models, "fetch_all", lambda *a: pytest.fail("fetched"))
    if missing == "packages":
        monkeypatch.setenv("DHWANI_INDIC_PYTHON", str(ready_to_fetch / "none"))
    elif missing == "card":
        monkeypatch.setattr(voice, "has_graphics_card", lambda: False)
    else:
        monkeypatch.setenv("HF_TOKEN", "")
    assert models.start(ready_to_fetch, lambda: pytest.fail("ready")) is None
    assert ("simpler lyrics" in capsys.readouterr().out) == (missing != "packages")


def test_fetched_once_and_then_used(ready_to_fetch, monkeypatch):
    def fetch(home, token):
        assert (home, token) == (ready_to_fetch, "hf_test")
        place = home / "hf" / "hub" / "models--bodhan-ai--indic-transcribe-core" / "snapshots" / "x"
        place.mkdir(parents=True)
        (place / "model.safetensors").write_bytes(b"x")

    monkeypatch.setattr(models, "fetch_all", fetch)
    told = []
    models.start(ready_to_fetch, lambda: told.append(joint.available())).join(5)
    assert told == [True]
    assert models.start(ready_to_fetch, lambda: None) is None


def test_refused_token_is_explained_and_not_tried_again(ready_to_fetch, monkeypatch, capsys):
    def refuse(*a):
        raise models.NoAccess

    monkeypatch.setattr(models, "fetch_all", refuse)
    thread = models.start(ready_to_fetch, lambda: pytest.fail("ready"))
    thread.join(5)
    said = capsys.readouterr().out
    assert not thread.is_alive() and "Accept the terms" in said and "hf_test" not in said


def test_lyrics_writer_ends_with_dhwani(tmp_path):
    """A writer that nobody waits for would keep the graphics card."""
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    code = f"import sys,time; sys.path.insert(0, {str(Path(indic.__file__).parent)!r}); import indic; indic.end_with({parent.pid}); print('on', flush=True); time.sleep(60)"
    writer = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env={**os.environ})
    try:
        assert writer.stdout.readline().strip() == b"on"
        time.sleep(0.3)
        assert writer.poll() is None
        parent.kill()
        parent.wait()
        assert writer.wait(10) == 1
    finally:
        for p in (parent, writer):
            p.kill()
            p.wait()
        writer.stdout.close()


def test_a_finished_model_needs_nothing_outside_its_folder(tmp_path, monkeypatch):
    """Links to files elsewhere would break when the folder is moved to its place."""
    hub = pytest.importorskip("huggingface_hub")

    def download(repo, revision, local_dir, ignore_patterns, **_):
        assert "nemo/*" in ignore_patterns  # the same model once more, 4.9 GB
        assert not (tmp_path / "hf" / "hub").exists()  # nothing is in its place before all of it is there
        (Path(local_dir) / ".cache").mkdir(parents=True)
        (Path(local_dir) / "model.safetensors").write_bytes(b"x")

    monkeypatch.setattr(hub, "snapshot_download", download)
    models._fetch(tmp_path, *models.INDIC, "hf_test")
    monkeypatch.setattr(indic, "HOME", tmp_path)
    folder = indic.folder()
    assert folder.name == models.INDIC[1] and [f.name for f in folder.iterdir()] == ["model.safetensors"]
    assert not any(f.is_symlink() for f in tmp_path.rglob("*"))
    assert (folder.parents[1] / "refs" / "main").read_text() == models.INDIC[1]
    monkeypatch.setattr(hub, "snapshot_download", lambda *a, **k: pytest.fail("downloaded again"))
    models._fetch(tmp_path, *models.INDIC, "hf_test")


@pytest.mark.parametrize("straight", [True, False])
def test_the_model_goes_straight_to_the_card_if_possible(monkeypatch, straight):
    import types

    asked = {}

    class Model:
        @classmethod
        def from_pretrained(cls, path, **options):
            asked.update(options)

    class Aligner:
        @staticmethod
        def from_pretrained(path):
            Model.from_pretrained(path, dtype="half")
            return "ready"

    monkeypatch.setitem(sys.modules, "attention_timestamps", types.SimpleNamespace(AttentionAligner=Aligner))
    monkeypatch.setitem(sys.modules, "modeling_indic_canary", types.SimpleNamespace(IndicCanaryForConditionalGeneration=Model))
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if straight else None)
    assert indic.load(Path("x")) == "ready"
    assert asked == ({"dtype": "half", "device_map": "cuda"} if straight else {"dtype": "half"})
