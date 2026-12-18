from __future__ import annotations

import shutil

import pytest

from conftest import gate_findings, run, write_denylist

needs_gitleaks = pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks not installed")


@pytest.fixture()
def pkg(packages, tmp_path):
    """A private copy of a clean built plugin the tests can damage."""
    dst = tmp_path / "work" / "widget-core"
    shutil.copytree(packages / "widget-core", dst)
    return dst


def gate(pkg, tmp_path, *extra, deny=None, allow=None, gitleaks=False):
    deny = deny or write_denylist(tmp_path)
    out = tmp_path / "gate.json"
    args = [pkg, "--denylist", deny, "--json-out", out]
    if allow:
        args += ["--allowlist", allow]
    if not gitleaks:
        args.append("--no-gitleaks")
    r = run("gate.py", *args, *extra)
    return r, gate_findings(out), out


def checks(findings):
    return {f["check"] for f in findings if f["severity"] == "FAIL"}


def test_clean_fixture_passes(pkg, tmp_path):
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 0, r.stdout
    assert not [f for f in findings if f["severity"] == "FAIL"]
    assert "0 FAIL" in r.stdout


@needs_gitleaks
def test_clean_fixture_passes_with_gitleaks(pkg, tmp_path):
    r, findings, _ = gate(pkg, tmp_path, gitleaks=True)
    assert r.returncode == 0, r.stdout
    assert not [f for f in findings if f["check"] == "gitleaks"]


def test_denylist_hit_fails_without_echoing_text(pkg, tmp_path):
    (pkg / "notes.md").write_text("line one\nthe SecretCorp plan\n", encoding="utf-8")
    r, findings, out = gate(pkg, tmp_path)
    assert r.returncode == 1
    hit = [f for f in findings if f["check"] == "denylist"]
    assert hit and hit[0]["path"] == "notes.md" and hit[0]["line"] == 2
    assert "pattern #0" in hit[0]["detail"]
    assert "SecretCorp" not in r.stdout and "SecretCorp" not in out.read_text(encoding="utf-8")


def test_allowlist_clears_covered_span(pkg, tmp_path):
    allow = tmp_path / "allow.txt"
    allow.write_text("# fixture allowlist\nacme/SecretCorp\n", encoding="utf-8")
    (pkg / "notes.md").write_text("see acme/SecretCorp for the public mirror\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path, allow=allow)
    assert r.returncode == 0, r.stdout
    (pkg / "other.md").write_text("SecretCorp alone\n", encoding="utf-8")
    r2, _, _ = gate(pkg, tmp_path, allow=allow)
    assert r2.returncode == 1


def test_drive_path_fails(pkg, tmp_path):
    (pkg / "paths.md").write_text("open " + "C" + ":/" + "work/file.txt now\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "drive-path" in checks(findings)


def test_urls_are_not_drive_paths(pkg, tmp_path):
    (pkg / "urls.md").write_text("see https://example.com/a and http://example.org/b\n", encoding="utf-8")
    r, _, _ = gate(pkg, tmp_path)
    assert r.returncode == 0


def test_email_fails_but_noreply_and_example_pass(pkg, tmp_path):
    (pkg / "mail.md").write_text("write to noreply" + "@host.test or me" + "@example.com\n", encoding="utf-8")
    assert gate(pkg, tmp_path)[0].returncode == 0
    (pkg / "mail.md").write_text("write to dev" + "@acme.test\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "email" in checks(findings)


def test_private_config_folder_name_fails(pkg, tmp_path):
    (pkg / "cfg.md").write_text("uses .claude-d" + "3 settings\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "config-dir" in checks(findings)


def test_missing_description_fails(pkg, tmp_path):
    f = pkg / "skills/widget-core/SKILL.md"
    text = f.read_text(encoding="utf-8")
    f.write_text("\n".join(l for l in text.split("\n") if not l.startswith("description:")), encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "skill-description" in checks(findings)


def test_name_not_equal_folder_fails(pkg, tmp_path):
    f = pkg / "skills/widget-core/SKILL.md"
    f.write_text(f.read_text(encoding="utf-8").replace("name: widget-core", "name: widget-other", 1), encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "skill-name" in checks(findings)


def test_reserved_word_in_name_fails(pkg, tmp_path):
    d = pkg / "skills" / "my-claude-helper"
    d.mkdir()
    (d / "SKILL.md").write_text("---\nname: my-claude-helper\ndescription: x\n---\nbody\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "skill-name" in checks(findings)


def test_extra_frontmatter_key_fails_unless_provenance_allows(pkg, tmp_path):
    d = pkg / "skills" / "extra-key"
    d.mkdir()
    (d / "SKILL.md").write_text("---\nname: extra-key\ndescription: x\nargument-hint: y\n---\nbody\n", encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "skill-keys" in checks(findings)
    prov = pkg / "PROVENANCE.json"
    prov.write_text(prov.read_text(encoding="utf-8").replace('"claude_only_keys": false', '"claude_only_keys": true'),
                    encoding="utf-8")
    assert gate(pkg, tmp_path)[0].returncode == 0


def test_long_skill_warns_only(pkg, tmp_path):
    f = pkg / "skills/widget-core/SKILL.md"
    f.write_text(f.read_text(encoding="utf-8") + "filler\n" * 520, encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 0
    assert any(x["check"] == "skill-length" and x["severity"] == "WARN" for x in findings)


def test_broken_link_fails(pkg, tmp_path):
    (pkg / "links.md").write_text("[gone](missing/file.md) and [ok](README.md) and [web](https://example.com)\n",
                                  encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1
    broken = [f for f in findings if f["check"] == "link"]
    assert len(broken) == 1 and broken[0]["path"] == "links.md"


def test_denylist_line_verbatim_fails(pkg, tmp_path):
    deny = write_denylist(tmp_path, (r"\bSecretCorp\b", "zq-private-marker-[0-9]+"))
    (pkg / "leak.md").write_text("pattern copy: zq-private-marker-[0-9]+\n", encoding="utf-8")
    r, findings, out = gate(pkg, tmp_path, deny=deny)
    assert r.returncode == 1 and "denylist-verbatim" in checks(findings)
    assert "zq-private-marker" not in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("fname,key", [("PROVENANCE.json", "source_relpath"),
                                       ("RELEASE_MANIFEST.json", "source_hashes"),
                                       ("PROVENANCE.json", "source_root"),
                                       ("PROVENANCE.json", "upstream")])
def test_private_keys_in_public_records_fail(pkg, tmp_path, fname, key):
    target = pkg / fname
    if fname == "PROVENANCE.json":
        text = target.read_text(encoding="utf-8")
        target.write_text(text.replace('"plugin"', f'"{key}": "x",\n  "plugin"', 1), encoding="utf-8")
    else:
        target.write_text('{\n  "%s": {}\n}\n' % key, encoding="utf-8")
    r, findings, _ = gate(pkg, tmp_path)
    assert r.returncode == 1 and "source-path-key" in checks(findings)


def test_clean_provenance_has_no_private_keys(pkg, tmp_path):
    _, findings, _ = gate(pkg, tmp_path)
    assert "source-path-key" not in checks(findings)


def test_size_limit_fails(pkg, tmp_path):
    r, findings, _ = gate(pkg, tmp_path, "--max-mb", "0")
    assert r.returncode == 1 and "size" in checks(findings)


def test_default_report_location_is_outside_the_tree(pkg, tmp_path):
    r = run("gate.py", pkg, "--denylist", write_denylist(tmp_path), "--no-gitleaks")
    assert r.returncode == 0
    assert (pkg.parent / "widget-core.gate.json").is_file()
    assert not list(pkg.rglob("*.gate.json"))


def test_gate_json_is_deterministic(pkg, tmp_path):
    (pkg / "n.md").write_text("SecretCorp\n", encoding="utf-8")
    _, _, out = gate(pkg, tmp_path)
    first = out.read_bytes()
    gate(pkg, tmp_path)
    assert out.read_bytes() == first


@needs_gitleaks
def test_gitleaks_flags_a_secret_without_echoing_it(pkg, tmp_path):
    token = "gh" + "p_" + "aB3dE5fG7hI9jK1lM3nO5pQ7rS9tU1vW3xY5"
    (pkg / "cfg.txt").write_text(f"token = {token}\n", encoding="utf-8")
    r, findings, out = gate(pkg, tmp_path, gitleaks=True)
    assert r.returncode == 1
    assert any(f["check"] == "gitleaks" and f["path"] == "cfg.txt" for f in findings)
    assert token not in r.stdout and token not in out.read_text(encoding="utf-8")


def test_missing_gitleaks_is_a_visible_warning(pkg, tmp_path):
    r = run("gate.py", pkg, "--denylist", write_denylist(tmp_path), "--json-out", tmp_path / "g.json",
            env_extra={"PATH": str(tmp_path / "empty-bin")})
    findings = gate_findings(tmp_path / "g.json")
    assert r.returncode == 0
    assert any(f["check"] == "gitleaks" and f["severity"] == "WARN" and "unavailable" in f["detail"]
               for f in findings)
