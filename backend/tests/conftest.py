"""Points every test at a temporary library before any test file loads the app, whatever order the files run in."""
import os
from pathlib import Path
import sys
import tempfile

TMP = Path(tempfile.mkdtemp(prefix="dhwani-test-"))
os.environ["DHWANI_DB"] = str(TMP / "test.db")
os.environ["DHWANI_SONGS_DIR"] = str(TMP / "songs")
os.environ["DHWANI_METADATA_JSON"] = str(TMP / "none.json")
os.environ["DHWANI_INDIC_DIR"] = str(TMP / "none")  # its models would really listen
os.environ["DHWANI_PASSWORD"] = ""  # also when .env has one
(TMP / "songs").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import catalogue  # noqa: E402
import indexer  # noqa: E402
import updates  # noqa: E402

catalogue._fetch = lambda term: []  # tests never ask the real catalogue
updates._fetch = lambda: {}  # nor GitHub
catalogue.PACE = 0  # so there is nobody to be polite to

for used in (indexer.DB_PATH, indexer.SONGS_DIR):
    if not Path(used).is_relative_to(TMP):
        raise SystemExit(f"Tests stopped: they would use the real library ({used})")
