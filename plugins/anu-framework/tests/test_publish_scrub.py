"""The export scrubber must never remove a path prefix and keep its suffix."""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "anu-publish"
spec = importlib.util.spec_from_file_location("scrub_dprs", SKILL / "scrub_dprs.py")
scrub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scrub)
audit = scrub._AUDIT
registry = audit.SCRUB_REGISTRY
source = f"Source: `{registry}` in the original study.\n"


@pytest.mark.parametrize("path", audit.SCRUB_MUST_REFUSE)
def test_refuse_ambiguous_or_unknown_reference(path):
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_text(path, [])
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_text(source + path, [(re.compile(re.escape(registry)), "table")])


def test_whole_reference_and_custom_label():
    assert scrub.scrub_text(source, []) == "Source: series registry in the original study.\n"
    assert scrub.scrub_text(registry + ".\n", []) == "series registry.\n"
    assert scrub.scrub_text(source, [(re.compile(re.escape(registry)), "catalog")]) == (
        "Source: catalog in the original study.\n")
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_text(registry + ".bak", [(re.compile(re.escape(registry)), "table")])


def test_preflight_does_not_touch_existing_output(tmp_path):
    docs, out = tmp_path / "docs", tmp_path / "out"
    docs.mkdir()
    out.mkdir()
    (docs / "A_DPR.md").write_text(source, encoding="utf-8")
    (out / "existing.md").write_bytes(b"original")
    second = docs / "B_DPR.md"
    for bad in audit.SCRUB_MUST_REFUSE:
        second.write_text(bad, encoding="utf-8")
        with pytest.raises(scrub.ScrubRefusal):
            scrub.scrub_dir(docs, out, "*.md", [])
        assert (out / "existing.md").read_bytes() == b"original"
        assert not (out / "A_DPR.md").exists()
        assert not (out / "B_DPR.md").exists()


def test_missing_detector_fails_closed(monkeypatch):
    monkeypatch.setattr(scrub, "_AUDIT", None)
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_text(source, [])


def test_reject_draft_with_other_findings(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "A_DPR.md").write_text(audit.SELF_TEST_MUST_FLAG[0], encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_dir(docs, out, "*.md", [])
    assert not out.exists()


def test_cli_then_strict_audit(tmp_path):
    docs, out = tmp_path / "docs", tmp_path / "out"
    docs.mkdir()
    (docs / "A_DPR.md").write_text(source, encoding="utf-8")
    (docs / "B_DPR.md").write_text("Method unchanged.", encoding="utf-8")
    command = [sys.executable, "-I", "-B", str(SKILL / "scrub_dprs.py"),
               "--docs-dir", str(docs), "--out-dir", str(out)]
    subprocess.run(command, check=True, capture_output=True)
    assert (out / "A_DPR.md").read_text(encoding="utf-8").strip() == (
        "Source: series registry in the original study.")
    assert (out / "B_DPR.md").read_text(encoding="utf-8") == "Method unchanged."
    subprocess.run([sys.executable, "-I", "-B", str(SKILL / "audit.py"),
                    "--strict", "--project", str(out)], check=True, capture_output=True)



@pytest.mark.parametrize("kind", ["existing", "directory", "nul", "invalid", "hardlink"])
def test_reject_unsafe_second_document_before_writing_first(tmp_path, kind):
    docs, out = tmp_path / "docs", tmp_path / "out"
    docs.mkdir()
    out.mkdir()
    (docs / "A_DPR.md").write_text(source, encoding="utf-8")
    second = docs / "B_DPR.md"
    dest = out / second.name
    second.write_text(source, encoding="utf-8")
    if kind == "existing":
        dest.write_bytes(b"retained")
    elif kind == "directory":
        dest.mkdir()
    elif kind == "nul":
        second.write_bytes(source.encode("utf-16-le"))
    elif kind == "invalid":
        second.write_bytes(b"\xff")
    else:
        dest.hardlink_to(second)
    snapshot = second.read_bytes()
    with pytest.raises((scrub.ScrubRefusal, UnicodeDecodeError)):
        scrub.scrub_dir(docs, out, "*.md", [])
    assert not (out / "A_DPR.md").exists()
    assert second.read_bytes() == snapshot
    if kind == "existing":
        assert dest.read_bytes() == b"retained"


def test_ordinary_parentheticals_survive():
    prose = "The department (Research) wrote this.\n\n\nSource (Extension)."
    assert scrub.scrub_text(prose, []) == prose


def test_reject_identifying_filename(tmp_path):
    docs, out = tmp_path / "docs", tmp_path / "out"
    docs.mkdir()
    email = next(s.split()[-1] for s in audit.SELF_TEST_MUST_FLAG if "@" in s)
    (docs / f"{email}_DPR.md").write_text("clean", encoding="utf-8")
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_dir(docs, out, "*.md", [])
    assert not out.exists()


@pytest.mark.parametrize("invalid", [False, True])
def test_configured_overlay_is_required(tmp_path, monkeypatch, invalid):
    overlay = tmp_path / "overlay.json"
    if invalid:
        overlay.write_text('{"warn": [{"pattern": 1}]}', encoding="utf-8")
    monkeypatch.setenv(audit.OVERLAY_ENV_VAR, str(overlay))
    with pytest.raises(audit.PatternConfigError):
        scrub._strict_groups(tmp_path)


def test_reject_nul_label():
    with pytest.raises(scrub.ScrubRefusal):
        scrub.scrub_text(source, [(re.compile(re.escape(registry)), "unsafe\x00label")])


def test_invalid_surrogate_in_late_replacement_blocks_entire_batch(tmp_path):
    docs, out = tmp_path / "docs", tmp_path / "out"
    docs.mkdir()
    (docs / "A_DPR.md").write_text("clean", encoding="utf-8")
    (docs / "B_DPR.md").write_text(source, encoding="utf-8")
    mapping = tmp_path / "map.json"
    mapping.write_text(r'{"^.*$": "entry\udc00"}', encoding="utf-8")
    with pytest.raises(UnicodeEncodeError):
        scrub.load_user_subs(str(mapping))
    with pytest.raises(UnicodeEncodeError):
        scrub.scrub_dir(docs, out, "*.md", [(re.compile(".*"), "entry\udc00")])
    assert not out.exists()
