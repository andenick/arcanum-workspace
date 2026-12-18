from __future__ import annotations

import json
from pathlib import Path

import _gcommon as gc
from conftest import BLOB, FIX, build, run


def test_list_prints_sources_and_writes_nothing(src_root, tmp_path):
    out = tmp_path / "out"
    r = build("widget-core.toml", src_root, out, "--list")
    assert r.returncode == 0
    assert "skills-src/widget-core/SKILL.md -> skills/widget-core/SKILL.md" in r.stdout
    assert not out.exists()


def test_determinism_two_runs_identical(src_root, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert build("widget-core.toml", src_root, a).returncode == 0
    assert build("widget-core.toml", src_root, b).returncode == 0
    assert gc.tree_files(a) == gc.tree_files(b)
    assert gc.tree_sha256(a) == gc.tree_sha256(b)


def test_rewrite_and_private_stripping(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    text = (out / "skills/widget-core/SKILL.md").read_text(encoding="utf-8")
    assert "ACMEROOT" not in text and "./scripts/run.py" in text
    assert "acme-internal" not in text and "codename acme is replaced" in text
    assert "must not reach the package" not in text and "private:begin" not in text
    assert "debug_token" not in text
    assert "\r" not in text
    assert "ACMEROOT" not in (out / "skills/widget-core/references/guide.md").read_text(encoding="utf-8")


def test_binary_copied_byte_for_byte(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    assert (out / "skills/widget-core/assets/blob.bin").read_bytes() == BLOB


def test_frontmatter_normalization(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    fm, order = gc.parse_frontmatter((out / "skills/widget-core/SKILL.md").read_text(encoding="utf-8"))
    assert order == ["name", "description", "license", "metadata"]
    assert fm["name"] == "widget-core"  # added from the folder name
    assert fm["description"].startswith("Core widget helper")
    assert fm["license"] == "Proprietary"
    # argument-hint is not an open-standard key: kept as a metadata string, not lost
    assert fm["metadata"] == {"owner": "acme", "argument-hint": "\"[thing]\"", "framework_version": "1.0"} \
        or fm["metadata"] == {"owner": "acme", "argument-hint": "[thing]", "framework_version": "1.0"}
    nameless, _ = gc.parse_frontmatter((out / "skills/nameless/SKILL.md").read_text(encoding="utf-8"))
    assert nameless["name"] == "nameless"
    assert nameless["metadata"] == {"framework_version": "1.0"}


def test_claude_only_keys_keeps_extra_keys(src_root, tmp_path):
    m = tmp_path / "m.toml"
    m.write_text((FIX / "manifests/widget-core.toml").read_text(encoding="utf-8")
                 .replace("claude_only_keys = false", "claude_only_keys = true"), encoding="utf-8")
    out = tmp_path / "out"
    r = run("genericize.py", m, "--out", out, "--source-root", src_root)
    assert r.returncode == 0, r.stderr
    _, order = gc.parse_frontmatter((out / "skills/widget-core/SKILL.md").read_text(encoding="utf-8"))
    assert "argument-hint" in order
    assert json.loads((out / "PROVENANCE.json").read_text(encoding="utf-8"))["claude_only_keys"] is True


def test_provenance_contents(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    prov = json.loads((out / "PROVENANCE.json").read_text(encoding="utf-8"))
    assert set(prov) == {"plugin", "version", "framework_version", "claude_only_keys", "files", "source_digest"}
    assert prov["plugin"] == "widget-core" and prov["version"] == "2026.12.0"
    assert prov["framework_version"] == "1.0"
    rels = [e["relpath"] for e in prov["files"]]
    assert rels == sorted(rels)
    by = {e["relpath"]: e for e in prov["files"]}
    assert by["skills/widget-core/SKILL.md"]["rules_applied"] == [0, 1]
    assert by["skills/widget-core/references/guide.md"]["rules_applied"] == [0]
    assert by["skills/widget-core/scripts/run.py"]["rules_applied"] == []
    priv = json.loads((tmp_path / "out.private.json").read_text(encoding="utf-8"))
    assert priv["plugin"] == "widget-core" and priv["source_root"] == str(src_root)
    pby = {e["relpath"]: e for e in priv["files"]}
    assert pby["skills/widget-core/SKILL.md"]["source_relpath"] == "skills-src/widget-core/SKILL.md"
    for e in prov["files"]:
        assert set(e) == {"relpath", "output_sha256", "source_sha256", "rules_applied"}
        assert gc.sha256_file(out / e["relpath"]) == e["output_sha256"]
        p = pby[e["relpath"]]
        assert not Path(p["source_relpath"]).is_absolute() and ":" not in p["source_relpath"]
        assert gc.sha256_file(src_root / p["source_relpath"]) == p["source_sha256"] == e["source_sha256"]
    # upstream covers every directly included file and its digest is the public fingerprint
    assert set(priv["upstream"]) == {p["source_relpath"] for p in priv["files"]}
    lines = "".join(f"{k}\0{v}\n" for k, v in sorted(priv["upstream"].items()))
    assert prov["source_digest"] == gc.sha256_bytes(lines.encode("utf-8"))


def test_public_package_has_no_source_path(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    text = (out / "PROVENANCE.json").read_text(encoding="utf-8")
    for needle in ("skills-src", "source_relpath", "source_root", "upstream", str(src_root), src_root.as_posix()):
        assert needle not in text


def test_private_record_default_is_a_sibling_never_inside_out(src_root, tmp_path):
    out = tmp_path / "out"
    assert build("widget-core.toml", src_root, out).returncode == 0
    assert (tmp_path / "out.private.json").is_file()
    assert not list(out.rglob("*.private.json"))
    custom = tmp_path / "elsewhere" / "rec.json"
    assert build("widget-core.toml", src_root, tmp_path / "o2", "--private-out", custom).returncode == 0
    assert custom.is_file()


def test_private_out_inside_out_is_refused(src_root, tmp_path):
    out = tmp_path / "out"
    r = build("widget-core.toml", src_root, out, "--private-out", out / "rec.json")
    assert r.returncode == 2 and "inside" in r.stderr
    assert not out.exists()


def test_overlay_replaces_included_file_and_records_upstream(src_root, tmp_path):
    from conftest import overlay_manifest
    m = overlay_manifest(tmp_path)
    out = tmp_path / "out"
    r = run("genericize.py", m, "--out", out, "--source-root", src_root)
    assert r.returncode == 0, r.stderr
    guide = (out / "skills/widget-core/references/guide.md").read_text(encoding="utf-8")
    assert "Hand-genericized" in guide and "ACMEROOT" not in guide
    priv = json.loads((tmp_path / "out.private.json").read_text(encoding="utf-8"))
    by = {e["relpath"]: e for e in priv["files"]}
    assert by["skills/widget-core/references/guide.md"]["source_relpath"] == "overlay:widget-core/references/guide.md"
    up = priv["upstream"]
    assert up["skills-src/widget-core/references/guide.md"] == \
        gc.sha256_file(src_root / "skills-src/widget-core/references/guide.md")
    assert "skills-src/nameless/SKILL.md" in up
    pub = (out / "PROVENANCE.json").read_text(encoding="utf-8")
    assert "overlay" not in pub and "skills-src" not in pub


def test_overlay_missing_upstream_glob_is_an_error(src_root, tmp_path):
    from conftest import overlay_manifest
    m = overlay_manifest(tmp_path, upstream='["skills-src/no-such-folder/**"]')
    r = run("genericize.py", m, "--out", tmp_path / "out", "--source-root", src_root)
    assert r.returncode == 2 and "upstream" in r.stderr


def test_plugin_json_readme_and_dependencies(src_root, tmp_path):
    core, extras = tmp_path / "core", tmp_path / "extras"
    assert build("widget-core.toml", src_root, core).returncode == 0
    assert build("widget-extras.toml", src_root, extras, "--version", "2027.1.0").returncode == 0
    pj = json.loads((core / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert pj["name"] == "widget-core" and pj["author"] == {"name": "Acme Example"}
    assert pj["license"] == "MIT" and "dependencies" not in pj
    readme = (core / "README.md").read_text(encoding="utf-8")
    assert len(readme.split()) >= 40 and "/plugin install widget-core@" in readme
    pj2 = json.loads((extras / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert pj2["version"] == "2027.1.0"
    assert pj2["dependencies"] == [{"name": "widget-core", "version": ">=2026.12.0"}]
    assert (extras / "README.md").read_text(encoding="utf-8").startswith("# widget-extras")


def test_missing_source_root_is_an_error(tmp_path):
    r = run("genericize.py", FIX / "manifests/widget-core.toml", "--out", tmp_path / "o")
    assert r.returncode == 2 and "source root" in r.stderr


def test_readme_names_real_marketplaces(src_root, tmp_path):
    m = tmp_path / "m.toml"
    m.write_text((FIX / "manifests/widget-core.toml").read_text(encoding="utf-8")
                 + '\n[readme]\nmarketplaces = [["widgets", "OWNER/widgets-all"], ["widget-core-repo", "OWNER/widget-core-repo"]]\n',
                 encoding="utf-8")
    out = tmp_path / "out"
    r = run("genericize.py", m, "--out", out, "--source-root", src_root)
    assert r.returncode == 0, r.stderr
    text = (out / "README.md").read_text(encoding="utf-8")
    assert "/plugin marketplace add OWNER/widgets-all" in text
    assert "/plugin install widget-core@widget-core-repo" in text
    assert "<marketplace>" not in text
