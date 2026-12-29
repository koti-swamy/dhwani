"""The .env file."""
import os

import settings


def test_env_file_fills_in_what_is_not_set(tmp_path, monkeypatch):
    for name in ("DHWANI_T_NEW", "DHWANI_T_QUOTED", "DHWANI_T_EMPTY", "DHWANI_T_OFF"):
        monkeypatch.setenv(name, "x")  # so that monkeypatch removes them again
        monkeypatch.delenv(name)
    monkeypatch.setenv("DHWANI_T_SET", "mine")
    file = tmp_path / ".env"
    file.write_text(
        "# note\n\nDHWANI_T_NEW = E:\\my songs\nDHWANI_T_QUOTED=\"a=b\"\nDHWANI_T_EMPTY=\n#DHWANI_T_OFF=1\nDHWANI_T_SET=file\n", "utf-8"
    )
    settings.load(file)
    assert os.environ["DHWANI_T_NEW"] == r"E:\my songs" and os.environ["DHWANI_T_QUOTED"] == "a=b"
    assert "DHWANI_T_EMPTY" not in os.environ and "DHWANI_T_OFF" not in os.environ
    assert os.environ["DHWANI_T_SET"] == "mine"


def test_a_missing_file_is_fine(tmp_path):
    settings.load(tmp_path / "none")
