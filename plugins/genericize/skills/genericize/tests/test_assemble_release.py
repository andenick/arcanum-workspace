from __future__ import annotations

import json
import shutil
import subprocess

import pytest

import _gcommon as gc
from conftest import FIX, run, write_denylist

RELEASE = FIX / "manifests" / "release.toml"
FAMILY_EXTRAS, FAMILY_CORE, UMBRELLA = "widget-extras-repo", "widget-core-repo", "widgets-all"


def manifest_of(repos, repo=UMBRELLA):
    return json.loads((repos / repo / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ assemble

def test_umbrella_and_family_trees_identical_with_dependency_closure(repos):
    for plugin in ("widget-core", "widget-extras"):
        assert gc.tree_sha256(repos / UMBRELLA / "plugins" / plugin) == \
               gc.tree_sha256(repos / FAMILY_EXTRAS / "plugins" / plugin)
    # extras family carries its dependency widget-core, the core family does not carry extras
    assert (repos / FAMILY_EXTRAS / "plugins" / "widget-core").is_dir()
    assert (repos / FAMILY_EXTRAS / "plugins" / "widget-extras").is_dir()
    assert (repos / FAMILY_CORE / "plugins" / "widget-core").is_dir()
    assert not (repos / FAMILY_CORE / "plugins" / "widget-extras").exists()
    assert gc.tree_sha256(repos / UMBRELLA / "plugins/widget-core") == \
           gc.tree_sha256(repos / FAMILY_CORE / "plugins/widget-core")
    assert gc.tree_sha256(repos / UMBRELLA / "plugins/widget-extras") == \
           gc.tree_sha256(repos / FAMILY_EXTRAS / "plugins/widget-extras")


def test_manifest_content_and_identity_across_repos(repos):
    m = manifest_of(repos)
    assert m["suite_version"] == "2026.12.0" and m["marketplace"] == "widgets"
    core = m["plugins"]["widget-core"]
    assert core["framework_version"] == "1.0" and core["files"] > 0
    assert core["tree_sha256"] == gc.tree_sha256(repos / UMBRELLA / "plugins/widget-core")[0]
    assert core["repositories"] == [FAMILY_CORE, FAMILY_EXTRAS, UMBRELLA]
    assert m["plugins"]["widget-extras"]["repositories"] == [FAMILY_EXTRAS, UMBRELLA]
    prov = json.loads((repos / UMBRELLA / "plugins/widget-core/PROVENANCE.json").read_text(encoding="utf-8"))
    assert core["source_digest"] == prov["source_digest"] and len(core["source_digest"]) == 64
    assert set(core) == {"framework_version", "tree_sha256", "files", "source_digest", "repositories"}
    assert m["repositories"][FAMILY_EXTRAS]["plugins"] == ["widget-core", "widget-extras"]
    blobs = {(repos / r / "RELEASE_MANIFEST.json").read_bytes() for r in (UMBRELLA, FAMILY_EXTRAS, FAMILY_CORE)}
    assert len(blobs) == 1
    for r in (UMBRELLA, FAMILY_EXTRAS, FAMILY_CORE):
        assert (repos / r / "VERSION").read_text(encoding="utf-8") == "2026.12.0\n"


def test_marketplace_files(repos):
    um = json.loads((repos / UMBRELLA / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert um["name"] == "widgets" and um["owner"] == {"name": "Acme Example"}
    assert [p["name"] for p in um["plugins"]] == ["widget-core", "widget-extras"]
    assert um["plugins"][0]["source"] == "./plugins/widget-core" and um["plugins"][0]["description"]
    fam = json.loads((repos / FAMILY_EXTRAS / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert fam["name"] == FAMILY_EXTRAS  # family marketplaces use the repo name to avoid collisions


def test_public_repos_carry_no_source_path(repos, src_root, private_record):
    for repo in (UMBRELLA, FAMILY_EXTRAS, FAMILY_CORE):
        for f in (repos / repo).rglob("*"):
            if f.name in ("PROVENANCE.json", "RELEASE_MANIFEST.json"):
                text = f.read_text(encoding="utf-8")
                for needle in ("skills-src", "extras-src", "source_relpath", "source_root", "upstream",
                               "source_hashes", src_root.as_posix()):
                    assert needle not in text, f"{needle} in {f.name} of {repo}"
    rec = json.loads(private_record.read_text(encoding="utf-8"))
    assert rec["suite_version"] == "2026.12.0"
    assert rec["plugins"]["widget-core"]["source_root"] == str(src_root)
    assert "skills-src/widget-core/SKILL.md" in rec["plugins"]["widget-core"]["upstream"]
    assert not list((repos).rglob("*.private.json"))


def test_private_record_inside_repos_is_refused(tmp_path, packages):
    r = run("assemble.py", RELEASE, "--packages", packages, "--repos", tmp_path / "r",
            "--private-record", tmp_path / "r" / "rec.json")
    assert r.returncode != 0 and "outside" in r.stderr


def test_assemble_fails_without_a_private_record_for_a_plugin(tmp_path, packages):
    (packages / "widget-core.private.json").unlink()
    r = run("assemble.py", RELEASE, "--packages", packages, "--repos", tmp_path / "r",
            "--private-record", tmp_path / "rec.json")
    assert r.returncode != 0 and "private record" in r.stderr


def test_readme_block_replaced_only_and_idempotent(tmp_path, packages):
    out = tmp_path / "repos"
    (out / UMBRELLA).mkdir(parents=True)
    (out / UMBRELLA / "README.md").write_text(
        "# Hand written title\n\nIntro stays.\n\n<!-- suite:begin -->\nOLD\n<!-- suite:end -->\n\nOutro stays.\n",
        encoding="utf-8")
    (out / UMBRELLA / "NOTES.txt").write_text("keep me", encoding="utf-8")
    (out / UMBRELLA / "plugins" / "stale").mkdir(parents=True)
    (out / UMBRELLA / "plugins" / "stale" / "x.txt").write_text("old", encoding="utf-8")
    args = (RELEASE, "--packages", packages, "--repos", out, "--private-record", tmp_path / "rec.json")
    assert run("assemble.py", *args).returncode == 0
    readme = (out / UMBRELLA / "README.md").read_text(encoding="utf-8")
    assert "Intro stays." in readme and "Outro stays." in readme and "OLD" not in readme
    assert readme.count("<!-- suite:begin -->") == 1
    assert "/plugin marketplace add OWNER/widgets-all" in readme
    assert "`/plugin install widget-core@widgets`" in readme
    assert "[widget-core-repo](https://github.com/OWNER/widget-core-repo)" in readme
    assert (out / UMBRELLA / "NOTES.txt").read_text(encoding="utf-8") == "keep me"
    assert not (out / UMBRELLA / "plugins" / "stale").exists()
    fam = (out / FAMILY_EXTRAS / "README.md").read_text(encoding="utf-8")
    assert "`/plugin install widget-extras@widget-extras-repo`" in fam and UMBRELLA in fam
    before = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert run("assemble.py", *args).returncode == 0
    after = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert before == after


def test_assemble_fails_on_version_mismatch(tmp_path, packages):
    pj = packages / "widget-core" / ".claude-plugin" / "plugin.json"
    pj.write_text(pj.read_text(encoding="utf-8").replace("2026.12.0", "2026.11.0"), encoding="utf-8")
    r = run("assemble.py", RELEASE, "--packages", packages, "--repos", tmp_path / "r",
            "--private-record", tmp_path / "rec.json")
    assert r.returncode != 0 and "version" in r.stderr


def test_assemble_fails_on_missing_plugin_folder(tmp_path, packages):
    shutil.rmtree(packages / "widget-extras")
    r = run("assemble.py", RELEASE, "--packages", packages, "--repos", tmp_path / "r",
            "--private-record", tmp_path / "rec.json")
    assert r.returncode != 0 and "missing" in r.stderr


def test_assembled_umbrella_passes_the_gate(repos, tmp_path):
    r = run("gate.py", repos / UMBRELLA, "--denylist", write_denylist(tmp_path), "--no-gitleaks",
            "--json-out", tmp_path / "g.json")
    assert r.returncode == 0, r.stdout


def test_claude_validate_strict_accepts_calendar_version_and_constrained_dependency(repos, tmp_path):
    claude = shutil.which("claude")
    if claude is None:
        pytest.skip("claude CLI not on PATH")
    for repo in (UMBRELLA, FAMILY_EXTRAS):
        r = subprocess.run([claude, "plugin", "validate", "--strict", str(repos / repo)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        assert r.returncode == 0, f"{repo}: {r.stdout}\n{r.stderr}"


# ------------------------------------------------------------- check_release

def lockstep(repos, *names):
    return run("check_release.py", "--lockstep", *[repos / n for n in names])


ALL = (UMBRELLA, FAMILY_EXTRAS, FAMILY_CORE)


def test_lockstep_clean_exits_zero(repos):
    r = lockstep(repos, *ALL)
    assert r.returncode == 0, r.stdout


def test_lockstep_fails_when_one_plugin_json_version_differs(repos):
    pj = repos / FAMILY_CORE / "plugins/widget-core/.claude-plugin/plugin.json"
    pj.write_text(pj.read_text(encoding="utf-8").replace("2026.12.0", "2026.12.1"), encoding="utf-8")
    r = lockstep(repos, *ALL)
    assert r.returncode == 1 and FAMILY_CORE in r.stdout and "version" in r.stdout


def test_lockstep_fails_when_one_family_file_differs(repos):
    f = repos / FAMILY_EXTRAS / "plugins/widget-extras/skills/widget-extras/recipes.md"
    f.write_text(f.read_text(encoding="utf-8") + "extra line\n", encoding="utf-8")
    r = lockstep(repos, *ALL)
    assert r.returncode == 1 and "tree hash" in r.stdout and FAMILY_EXTRAS in r.stdout


def test_lockstep_fails_when_manifest_or_version_differs(repos):
    (repos / FAMILY_CORE / "VERSION").write_text("2026.12.1\n", encoding="utf-8")
    assert lockstep(repos, *ALL).returncode == 1
    (repos / FAMILY_CORE / "VERSION").write_text("2026.12.0\n", encoding="utf-8")
    m = repos / FAMILY_CORE / "RELEASE_MANIFEST.json"
    m.write_text(m.read_text(encoding="utf-8") + " ", encoding="utf-8")
    r = lockstep(repos, *ALL)
    assert r.returncode == 1 and "RELEASE_MANIFEST.json differs" in r.stdout


def test_lockstep_fails_when_a_listed_plugin_is_absent(repos):
    shutil.rmtree(repos / FAMILY_EXTRAS / "plugins" / "widget-core")
    r = lockstep(repos, *ALL)
    assert r.returncode == 1 and "missing" in r.stdout


def test_currency_clean_then_stale_then_missing(repos, src_root, private_record):
    # default root per plugin is its recorded source_root, so no --source-root is needed
    ok = run("check_release.py", "--currency", private_record)
    assert ok.returncode == 0, ok.stdout
    ok2 = run("check_release.py", "--currency", private_record, "--source-root", src_root)
    assert ok2.returncode == 0, ok2.stdout
    target = src_root / "skills-src/widget-core/references/guide.md"
    target.write_text(target.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    stale = run("check_release.py", "--currency", private_record)
    assert stale.returncode == 1 and "STALE widget-core: skills-src/widget-core/references/guide.md" in stale.stdout
    target.unlink()
    gone = run("check_release.py", "--currency", private_record)
    assert gone.returncode == 1 and "MISSING widget-core" in gone.stdout


def test_currency_source_map(repos, src_root, tmp_path, private_record):
    smap = tmp_path / "map.json"
    smap.write_text(json.dumps({"widget-core": str(src_root), "widget-extras": str(src_root)}), encoding="utf-8")
    r = run("check_release.py", "--currency", private_record, "--source-map", smap)
    assert r.returncode == 0, r.stdout
    smap.write_text(json.dumps({"widget-core": str(tmp_path / "nowhere")}), encoding="utf-8")
    assert run("check_release.py", "--currency", private_record, "--source-map", smap).returncode == 1


def test_overlay_upstream_change_makes_currency_fail(tmp_path, src_root, private_record):
    from conftest import overlay_manifest
    pk = tmp_path / "ovpackages"
    m = overlay_manifest(tmp_path)
    assert run("genericize.py", m, "--out", pk / "widget-core", "--source-root", src_root).returncode == 0
    assert run("genericize.py", FIX / "manifests/widget-extras.toml", "--out", pk / "widget-extras",
               "--source-root", src_root).returncode == 0
    r = run("assemble.py", RELEASE, "--packages", pk, "--repos", tmp_path / "ovrepos",
            "--private-record", private_record)
    assert r.returncode == 0, r.stderr
    assert run("check_release.py", "--currency", private_record).returncode == 0
    up = src_root / "skills-src/widget-core/references/guide.md"  # only an overlay upstream file
    up.write_text(up.read_text(encoding="utf-8") + "changed upstream\n", encoding="utf-8")
    stale = run("check_release.py", "--currency", private_record)
    assert stale.returncode == 1 and "STALE widget-core: skills-src/widget-core/references/guide.md" in stale.stdout
