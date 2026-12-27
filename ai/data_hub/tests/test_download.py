"""The downloader refuses anything that differs from what was reviewed. No network here."""
from __future__ import annotations

import io
import json
import zipfile

import pytest

from data_hub.download import DatasetRefused, check_licence, extract, load_catalog, sha256, verify

ENTRY = {"ref": "someone/data", "licences": ["CC0-1.0"], "files": {}}


def archive(names: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, content in names.items():
            bundle.writestr(name, content)
    return buffer.getvalue()


def test_a_changed_licence_is_refused() -> None:
    check_licence(ENTRY, ["CC0-1.0"])
    with pytest.raises(DatasetRefused):
        check_licence(ENTRY, ["CC-BY-NC-SA-4.0"])


@pytest.mark.parametrize("name", ["../escape.txt", "a/../../escape.txt", "/etc/passwd", "C:/windows/x.txt", "..\escape.txt"])
def test_archive_paths_outside_the_folder_are_refused(tmp_path, name) -> None:
    with pytest.raises(DatasetRefused):
        extract(archive({name: b"x"}), tmp_path / "data")
    assert not (tmp_path / "escape.txt").exists()


def test_files_are_checked_against_the_reviewed_hash(tmp_path) -> None:
    extract(archive({"table.csv": b"a,b\n1,2\n"}), tmp_path)
    entry = {**ENTRY, "files": {"table.csv": sha256(tmp_path / "table.csv")}}
    verify(entry, tmp_path)
    (tmp_path / "table.csv").write_bytes(b"a,b\n1,3\n")
    with pytest.raises(DatasetRefused):
        verify(entry, tmp_path)
    with pytest.raises(DatasetRefused):
        verify({**ENTRY, "files": {"missing.csv": "0" * 64}}, tmp_path)


def test_every_catalog_entry_says_how_it_may_be_used() -> None:
    catalog = load_catalog()
    for entry in catalog["datasets"]:
        assert entry["use"] in {"train", "eval"}, entry["ref"]
        assert entry["licences"] and entry["files"], entry["ref"]
        assert all(len(digest) == 64 for digest in entry["files"].values()), entry["ref"]
    assert json.dumps(catalog)
