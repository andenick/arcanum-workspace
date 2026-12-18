"""pytest entry point for the script-style test files of this package.

test_adapters.py, test_content_digest.py, test_triage_route.py and e2e_harvest.py
are standalone scripts: each defines main() returning 0 on success and prints its
own PASS/FAIL lines. They hold no pytest test functions, so a bare `pytest` run
collects nothing from them. This wrapper runs each main() as one pytest case.
All fixtures are synthetic (tests/fixtures and temporary directories).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.mark.parametrize(
    "script", ["test_adapters", "test_content_digest", "test_triage_route", "e2e_harvest"]
)
def test_script_main_returns_zero(script: str) -> None:
    spec = importlib.util.spec_from_file_location(f"_rdb_{script}", HERE / f"{script}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        rc = module.main()
    except SystemExit as exc:
        # test_triage_route.py treats the refusal (exit 2) of a live run with the
        # default OFF flag as its final PASS; mirror its __main__ block exactly.
        assert script == "test_triage_route" and exc.code in (2, None), exc.code
        return
    assert rc == 0
