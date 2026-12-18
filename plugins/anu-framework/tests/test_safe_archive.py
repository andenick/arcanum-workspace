"""Offline synthetic regression tests for archive generation boundaries."""
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

import pytest

SPEC = importlib.util.spec_from_file_location(
    "safe_archive", Path(__file__).parents[1] / "skills/anu-archive/generate_archive_package.py")
archive = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(archive)


def fixture_project(root):
    (root / "Technical" / "reference-replicator").mkdir(parents=True)
    (root / "Technical" / "reference-replicator/replicate.py").write_text("print('fixture')\n")
    (root / "Technical" / "series_registry.json").write_text(json.dumps({"project": "Demo", "series": {}}))
    for version in ("1.9", "1.10"):
        drive = root / "Outputs" / f"Demo_Drive_v{version}"
        (drive / "Series").mkdir(parents=True)
        (drive / f"Demo_All_Series_v{version}.xlsx").write_bytes(version.encode())
        (drive / "Series/S001.xlsx").write_bytes(b"fixture")
        (drive / "unrelated.txt").write_text("excluded")
    return root


def test_numeric_drive_filtered_and_nested_integrity(tmp_path):
    root = fixture_project(tmp_path)
    nested = root / "Technical" / "reference-replicator/MANIFEST.json"
    nested.write_text("{}")
    out, manifest = archive.build_archive(root, "2.0")
    assert (out / "data/master/Demo_All_Series_v1.10.xlsx").exists()
    assert not (out / "data/master/unrelated.txt").exists()
    assert "code/MANIFEST.json" in {e["path"] for e in manifest["files"]}
    assert archive.validate_archive(out)[0] == []
    nested_out = out / "code/MANIFEST.json"
    nested_out.write_text("changed")
    assert any("A04" in f for f in archive.validate_archive(out)[0])


@pytest.mark.parametrize("collision", ["folder", "zip"])
def test_existing_outputs_preserved(tmp_path, collision):
    root = fixture_project(tmp_path)
    out = root / "Outputs" / "Demo_Archive_v2.0"
    if collision == "folder":
        out.mkdir()
        marker = out / "keep.txt"
    else:
        marker = out.parent / (out.name + ".zip")
    marker.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        archive.build_archive(root, "2.0")
    assert marker.read_bytes() == b"keep"


@pytest.mark.parametrize("value", ["../escape", "/absolute", "x\\y", "C:escape"])
def test_unsafe_version(tmp_path, value):
    root = fixture_project(tmp_path)
    with pytest.raises(ValueError):
        archive.build_archive(root, value)


def test_failed_validation_no_zip(tmp_path, monkeypatch):
    root = fixture_project(tmp_path)
    (root / "Technical" / "reference-replicator/replicate.py").unlink()
    monkeypatch.setattr(sys, "argv", ["archive", str(root), "--version", "2.0"])
    assert archive.main() == 1
    assert not (root / "Outputs" / "Demo_Archive_v2.0.zip").exists()


def test_kb_escape(tmp_path, monkeypatch):
    root = fixture_project(tmp_path)
    monkeypatch.setattr(archive, "KB_ROOT_REL", Path("../outside"))
    with pytest.raises(ValueError):
        archive.build_archive(root, "2.0")
    assert not (root / "Outputs" / "Demo_Archive_v2.0").exists()


def test_link_rejected(tmp_path):
    root = fixture_project(tmp_path)
    link = root / "Technical" / "reference-replicator/link.txt"
    try:
        link.symlink_to(root / "Technical" / "series_registry.json")
    except OSError:
        pytest.skip("OS does not permit symbolic links")
    with pytest.raises(ValueError):
        archive.build_archive(root, "2.0")
    assert not (root / "Outputs" / "Demo_Archive_v2.0").exists()

def test_root_checksums_must_match(tmp_path):
    out, _ = archive.build_archive(fixture_project(tmp_path), "2.0")
    (out / "CHECKSUMS.txt").write_text("incomplete")
    assert any("A04" in error for error in archive.validate_archive(out)[0])


def test_do_not_archive_the_destination(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "KB_ROOT_REL", Path("Outputs"))
    with pytest.raises(ValueError):
        archive.build_archive(fixture_project(tmp_path), "2.0")


def test_zip_matches_selected_files_only(tmp_path):
    root = fixture_project(tmp_path)
    drive = root / "Outputs" / "Demo_Drive_v1.10"
    (drive / "Demo_All_Series_v1.10_draft.csv").write_bytes(b"exclude me")
    out, manifest = archive.build_archive(root, "2.0")
    assert not archive.validate_archive(out)[0]
    path = archive.package_verified(out, manifest)
    with zipfile.ZipFile(path) as zf:
        assert len(zf.namelist()) == len(manifest["files"]) + 2
        assert not any("draft" in item for item in zf.namelist())
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        archive.package_verified(out, manifest)
    assert path.read_bytes() == original


def test_changed_source_leaves_no_final_zip(tmp_path):
    out, manifest = archive.build_archive(fixture_project(tmp_path), "2.0")
    (out / "code/replicate.py").write_text("changed")
    with pytest.raises(ValueError):
        archive.package_verified(out, manifest)
    assert not out.with_name(out.name + ".zip").exists()
    assert not list(out.parent.glob("*.partial"))


def test_reviewed_inventory_excludes_unlisted_files(tmp_path):
    fixture_project(tmp_path)
    export = tmp_path / "Outputs" / "Demo_Publish_v2.0"
    export.mkdir()
    entry = export / "replicate.py"
    entry.write_bytes(b"# reviewed")
    (export / "scratch.txt").write_text("excluded")
    manifest = export / "MANIFEST.json"
    manifest.write_text(json.dumps({
        "project": "Demo", "publish_version": "2.0", "profile": "data+pipeline",
        "file_count": 1, "files": [{"path": "replicate.py", "size": entry.stat().st_size,
                                     "sha256": archive.sha256_file(entry)}],
    }))
    pin = archive.sha256_file(manifest)
    with pytest.raises(ValueError, match="reviewed digest"):
        archive.build_archive(tmp_path, "2.0", publish_manifest_sha256="0" * 64)
    entry.write_bytes(b"# tampered")
    with pytest.raises(ValueError, match="inventory"):
        archive.build_archive(tmp_path, "2.0", publish_manifest_sha256=pin)
    assert not (tmp_path / "Outputs" / "Demo_Archive_v2.0").exists()

    entry.write_bytes(b"# reviewed")
    target, record = archive.build_archive(tmp_path, "2.0", publish_manifest_sha256=pin)
    assert record["publish_manifest_sha256"] == pin
    assert [p.name for p in (target / "code").iterdir()] == ["replicate.py"]
    assert (target / "code/replicate.py").read_bytes() == entry.read_bytes()
    assert not archive.validate_archive(target)[0]


def test_unpinned_reference_code_is_a_private_draft(tmp_path):
    fixture_project(tmp_path)
    target, record = archive.build_archive(tmp_path, "2.0")
    assert record["code_source"] == "internal-draft"
    assert "Private draft" in (target / "README.md").read_text(encoding="utf-8")
