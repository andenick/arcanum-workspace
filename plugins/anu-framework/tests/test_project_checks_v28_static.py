#!/usr/bin/env python3
"""Self-tests for anu-doctor v2.9 static hygiene (Anu Framework v12.3, item F3).

One expected-the reference rebuild and one expected-GREEN fixture per new check:

  * P49 no-secrets           — a planted FRED key literal FAILs and the value is
                               never printed; `your_api_key_here` PASSes;
  * P47 utf8-writers         — `json.dump(obj, open("series_registry.json","w"))`
                               FAILs (registry target); the encoded/ensure_ascii
                               form PASSes;
  * P46 no-silent-except     — `except Exception: pass` in `L01_x.py` FAILs;
                               `raise RuntimeError(...) from e` PASSes;
  * P45 path-literals-resolve— a loader reading `<project>/...` FAILs;
                               a literal that resolves on disk PASSes.

Plus registration/tolerance tests: the four ids are in ``CHECKS``, the reserved
numbers P44/P48/P50/P51 are absent, and a project with no ``.py`` files reports
"no code files" rather than crashing.

Every fixture is synthetic and lives in pytest's tmp_path — no real project is
read or written by this module.

Run:  python -m pytest -q     (cwd: anu)
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

WS = Path(__file__).resolve().parents[1]
SKILL_IMPL = (WS / "skills" / "anu-doctor"
              / "check_project.py")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load(SKILL_IMPL, "adcp_v28_static")

NEW_CHECKS = ("P45", "P46", "P47", "P49")
# P44 left this list at doctor v2.10 (item F4), which registered it as
# P44-UNITS-VS-SOURCE; P48/P50/P51 left it at doctor v2.11 (item F5), which
# registered them as index-claims / rights-carried / export-parity.
RESERVED: tuple[str, ...] = ()

# The planted credential. Not a real key — 16 repetitions of the hex alphabet's
# first 16 characters, which is exactly the shape a live FRED key has.
PLANTED_KEY = "".join("0123456789abcdef"[i % 16] for i in range(32))


# ------------------------------------------------------------------ helpers
def _project(tmp_path: Path, name: str) -> Path:
    """A minimal Anu project root with a valid one-series registry."""
    proj = tmp_path / name
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "series_registry.json").write_text(
        json.dumps({"series": {"D001": {"series_id": "D001", "status": "loaded",
                                        "units": "ratio",
                                        "content_type": "time_series"}}}, indent=2),
        encoding="utf-8")
    return proj


def _run_one(check: str, proj: Path):
    """Run a single check against a project and return its Result record."""
    res = M.Result()
    reg = M.normalize_registry(json.loads(
        (proj / "series_registry.json").read_text(encoding="utf-8")))
    M.CHECKS[check](proj, reg, res)
    return res.checks[check]


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


# --------------------------------------------------------------- registration
def test_new_checks_are_registered():
    for key in NEW_CHECKS:
        assert key in M.CHECKS, f"{key} missing from CHECKS"
    # Version floor: F3 shipped at 2.9; later items bump it (F4 -> 2.10).
    assert tuple(int(x) for x in M.DOCTOR_VERSION.split(".")) >= (2, 9)


def test_reserved_check_numbers_are_not_used():
    for key in RESERVED:
        assert key not in M.CHECKS, f"{key} is reserved and must stay unregistered"
    # The last reserved numbers were claimed by item F5 (doctor v2.11).
    for key in ("P48", "P50", "P51"):
        assert key in M.CHECKS, f"{key} must be registered since doctor v2.11"


def test_pre_existing_checks_still_registered():
    """F3 must not remove or rename anything the golden baseline depends on."""
    for key in ("P01", "P09", "P23", "P30", "P32b", "P33", "P39", "P40", "P43"):
        assert key in M.CHECKS


@pytest.mark.parametrize("check", NEW_CHECKS)
def test_tolerates_project_with_no_code(tmp_path, check):
    """A registry-only project PASSes every static check with an honest detail."""
    proj = _project(tmp_path, f"empty_{check}")
    r = _run_one(check, proj)
    assert r["ok"] is True, (check, r)
    assert r["detail"] in ("no code files", "no scannable files") or \
        "no " in r["detail"], (check, r["detail"])


# --------------------------------------------------------------- P49 secrets
def test_P49_red_planted_fred_key(tmp_path):
    proj = _project(tmp_path, "p49_red")
    _write(proj / "code" / "L01_fred.py",
           "import requests\n"
           f'FRED_API_KEY = "{PLANTED_KEY}"\n'
           'URL = "https://api.stlouisfed.org/fred/series/observations"\n')
    r = _run_one("P49", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    assert any("L01_fred.py:2" in it for it in r["items"]), r["items"]
    assert any("first4=0123" in it for it in r["items"]), r["items"]


def test_P49_never_prints_the_value(tmp_path, capsys):
    """The doctor's whole stdout must not contain the planted secret."""
    proj = _project(tmp_path, "p49_redact")
    _write(proj / "code" / "L01_fred.py", f'FRED_API_KEY = "{PLANTED_KEY}"\n')
    M.run(proj, ["P49"], strict=False)
    out = capsys.readouterr().out
    assert PLANTED_KEY not in out, "the doctor leaked the credential value"
    assert "first4=0123" in out
    assert "P49" in out


def test_P49_green_placeholder(tmp_path):
    proj = _project(tmp_path, "p49_green")
    _write(proj / "code" / "L01_fred.py",
           "import os\n"
           'FRED_API_KEY = "your_api_key_here"\n'
           'KEY = os.environ.get("FRED_API_KEY", "")\n')
    r = _run_one("P49", proj)
    assert r["ok"] is True, r


def test_P49_green_env_reference(tmp_path):
    """`API_KEY = FRED_API_KEY` is a NAME, not a value."""
    proj = _project(tmp_path, "p49_green_env")
    _write(proj / "code" / "L01_fred.py", "API_KEY = FRED_API_KEY_CONSTANT\n")
    r = _run_one("P49", proj)
    assert r["ok"] is True, r


def test_P49_skips_inputs_and_vendored_trees(tmp_path):
    """Read-only originals and vendored dependencies are out of scope."""
    proj = _project(tmp_path, "p49_skip")
    _write(proj / "Inputs" / "notes.txt", f'api_key = "{PLANTED_KEY}"\n')
    _write(proj / "venvs" / "x" / "site-packages" / "z.py",
           f'api_key = "{PLANTED_KEY}"\n')
    r = _run_one("P49", proj)
    assert r["ok"] is True, r


# ---------------------------------------------------------- P47 utf8 writers
def test_P47_red_registry_writer(tmp_path):
    proj = _project(tmp_path, "p47_red")
    _write(proj / "code" / "P02_write.py",
           "import json\n"
           "def save(obj):\n"
           '    json.dump(obj, open("series_registry.json", "w"))\n')
    r = _run_one("P47", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    joined = " | ".join(r["items"])
    assert "ensure_ascii=False" in joined, joined
    assert "without encoding=" in joined, joined


def test_P47_green_encoded_writer(tmp_path):
    proj = _project(tmp_path, "p47_green")
    _write(proj / "code" / "P02_write.py",
           "import json\n"
           "def save(obj):\n"
           '    with open("series_registry.json", "w", encoding="utf-8") as fh:\n'
           "        json.dump(obj, fh, ensure_ascii=False, indent=2)\n")
    r = _run_one("P47", proj)
    assert r["ok"] is True, r


def test_P47_warn_when_target_is_not_a_registry(tmp_path):
    """A non-canonical target degrades to WARN, not FAIL."""
    proj = _project(tmp_path, "p47_warn")
    _write(proj / "code" / "P02_write.py",
           "def save(text):\n"
           '    open("scratch_notes.txt", "w").write(text)\n')
    r = _run_one("P47", proj)
    assert r["ok"] is False and r["severity"] == "WARN", r


def test_P47_green_write_text_with_encoding(tmp_path):
    proj = _project(tmp_path, "p47_green_wt")
    _write(proj / "code" / "P02_write.py",
           "from pathlib import Path\n"
           "def save(text):\n"
           '    Path("ANU_LEDGER.json").write_text(text, encoding="utf-8")\n')
    r = _run_one("P47", proj)
    assert r["ok"] is True, r


# ------------------------------------------------------ P46 silent exceptions
def test_P46_red_except_pass_in_loader(tmp_path):
    proj = _project(tmp_path, "p46_red")
    _write(proj / "L01_x.py",
           "import pandas as pd\n"
           "def load(p):\n"
           "    try:\n"
           "        return pd.read_csv(p)\n"
           "    except Exception:\n"
           "        pass\n")
    r = _run_one("P46", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    assert any("L01_x.py:5" in it and "pass" in it for it in r["items"]), r["items"]


def test_P46_green_reraise(tmp_path):
    proj = _project(tmp_path, "p46_green")
    _write(proj / "L01_x.py",
           "import pandas as pd\n"
           "def load(p):\n"
           "    try:\n"
           "        return pd.read_csv(p)\n"
           "    except Exception as e:" "\n"
           '        raise RuntimeError(f"cannot read {p}") from e\n')
    r = _run_one("P46", proj)
    assert r["ok"] is True, r


def test_P46_bare_except_is_always_fail(tmp_path):
    """Off the data path, a silent handler WARNs — unless the except is bare."""
    proj = _project(tmp_path, "p46_bare")
    _write(proj / "notebooks" / "explore.py",
           "def f():\n"
           "    try:\n"
           "        g()\n"
           "    except:\n"
           "        pass\n")
    r = _run_one("P46", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    assert any("except bare" in it for it in r["items"]), r["items"]


def test_P46_log_only_handler_off_data_path_is_warn(tmp_path):
    proj = _project(tmp_path, "p46_warn")
    _write(proj / "notebooks" / "explore.py",
           "import logging\n"
           "logger = logging.getLogger(__name__)\n"
           "def f():\n"
           "    try:\n"
           "        g()\n"
           "    except ValueError as e:" "\n"
           '        logger.error("boom %s", e)\n')
    r = _run_one("P46", proj)
    assert r["ok"] is False and r["severity"] == "WARN", r


# -------------------------------------------------------- P45 path literals
def test_P45_red_archived_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "_ARCHIVED_PROJECT_ROOTS", ("legacy-atlas",))
    proj = _project(tmp_path, "p45_red")
    _write(proj / "L02_y.py",
           "import pandas as pd\n"
           'df = pd.read_csv("workspace/legacy-atlas/data/x.csv")\n')
    r = _run_one("P45", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    assert any("archived root legacy-atlas" in it for it in r["items"]), r["items"]


def test_P45_green_existing_path(tmp_path):
    proj = _project(tmp_path, "p45_green")
    real = proj / "Projects_data" / "x.csv"
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text("year,value\n2000,1\n", encoding="utf-8")
    _write(proj / "L02_y.py",
           "import pandas as pd\n"
           f'df = pd.read_csv("{real.as_posix()}")\n')
    r = _run_one("P45", proj)
    assert r["ok"] is True, r


def test_P45_missing_posix_path_outside_workspace_is_warn(tmp_path):
    proj = _project(tmp_path, "p45_posix")
    _write(proj / "L02_y.py",
           'import pandas as pd\ndf = pd.read_csv("/tmp/anu-p45-nonexistent/input.csv")\n')
    r = _run_one("P45", proj)
    assert r["severity"] == "WARN" and not r["ok"], r
    assert any("/tmp/anu-p45-nonexistent/input.csv (missing)" in x for x in r["items"])


def test_P45_missing_absolute_path_is_warn(tmp_path):
    proj = _project(tmp_path, "p45_warn")
    missing = (tmp_path / "nowhere" / "Projects" / "x.csv").as_posix()
    _write(proj / "L02_y.py",
           "import pandas as pd\n"
           f'df = pd.read_csv("{missing}")\n')
    r = _run_one("P45", proj)
    assert r["ok"] is False and r["severity"] == "WARN", r
    assert any("(missing)" in it for it in r["items"]), r["items"]


def test_P45_archived_root_in_docstring_still_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "_ARCHIVED_PROJECT_ROOTS", ("legacy-atlas",))
    """A dead predecessor path documented in a docstring is still a dead path."""
    proj = _project(tmp_path, "p45_doc")
    _write(proj / "L02_y.py",
           '"""Loader.\n\nReads source data from workspace/legacy-atlas/data/a.xlsx\n"""\n'
           "x = 1\n")
    r = _run_one("P45", proj)
    assert r["ok"] is False and r["severity"] == "FAIL", r
    assert any(":3" in it for it in r["items"]), r["items"]


def test_P45_env_overridable_literal_is_exempt(tmp_path):
    proj = _project(tmp_path, "p45_env")
    missing = (tmp_path / "nowhere2" / "Projects" / "x.csv").as_posix()
    _write(proj / "L02_y.py",
           "import os\n"
           f'ROOT = os.environ.get("DATA_ROOT", "{missing}")\n')
    r = _run_one("P45", proj)
    assert r["ok"] is True, r


# ------------------------------------------------------------- integration
def test_full_run_completes_with_the_new_checks(tmp_path, capsys):
    """A whole-doctor run over a fixture project prints all four new lines."""
    proj = _project(tmp_path, "full")
    _write(proj / "code" / "L01_x.py", "x = 1\n")
    rc = M.run(proj, list(M.CHECKS.keys()), strict=False)
    assert rc in (0, 1), rc
    out = capsys.readouterr().out
    for key in NEW_CHECKS:
        assert f"  {key}  [" in out, f"{key} line missing from doctor output"
    assert "Summary:" in out
