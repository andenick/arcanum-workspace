"""Run every code example in this skill's references against edge cases.

Each case runs the example in a fresh process with one check appended. A case passes when the
process exits 0 and prints the expected marker. Run from anywhere:

    python tests/run_examples.py --out results.csv
    python tests/run_examples.py --rscript /path/to/Rscript --reduced-env

--reduced-env starts each example with only the variables a sandbox typically keeps. It passes
PROCESSOR_ARCHITECTURE through on purpose: without it, R on Windows prints the right result and then
exits with an access violation after loading dplyr.
"""
import argparse, csv, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFERENCES = HERE.parent / "references"
FENCE = chr(96) * 3


def code_blocks(path: Path, language: str) -> list:
    text = path.read_text(encoding="utf-8-sig")
    return re.findall(FENCE + language + r"\n(.*?)" + FENCE, text, re.S)


def environment(reduced: bool, root: Path) -> dict:
    if not reduced:
        return dict(os.environ)
    # LOCALAPPDATA (or R_LIBS_USER) is kept so R can still find the user's installed packages.
    keep = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PROCESSOR_ARCHITECTURE", "PATH",
            "LOCALAPPDATA", "R_LIBS_USER")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update({k: str(root) for k in ("TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "R_USER")})
    return env


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", default=HERE / "cases.csv", type=Path)
    parser.add_argument("--out", default=None, type=Path, help="CSV of results; default prints only")
    parser.add_argument("--rscript", default=shutil.which("Rscript"), help="Rscript executable")
    parser.add_argument("--tmp", default=None, help="folder for temporary working directories")
    parser.add_argument("--attempts", default=1, type=int)
    parser.add_argument("--reduced-env", action="store_true")
    args = parser.parse_args()

    python_examples = code_blocks(REFERENCES / "examples.md", "python")
    r_examples = code_blocks(REFERENCES / "repository-writing.md", "r")
    if len(python_examples) != 3 or len(r_examples) != 1:
        raise SystemExit(f"expected 3 Python and 1 R example, found {len(python_examples)} and {len(r_examples)}")
    # The R checks re-run the pipeline on new data, so keep the text from the assignment onward.
    r_pipeline = r_examples[0][r_examples[0].index("totals <-"):]

    results = []
    cases = list(csv.DictReader(open(args.cases, encoding="utf-8")))
    for attempt in range(1, args.attempts + 1):
        for case in cases:
            check = case["check"].replace("<PIPELINE>", r_pipeline).replace("\\n", "\n")
            with tempfile.TemporaryDirectory(prefix="human-code-", dir=args.tmp) as tmp:
                root = Path(tmp)
                if case["language"] == "python":
                    script = python_examples[int(case["example"]) - 1] + "\n" + check + "\nprint('CASE-OK')\n"
                    command = [sys.executable, "-I", "-B", "-S", "-"]
                else:
                    if not args.rscript:
                        results.append(dict(case=case["case"], language="r", input_kind=case["input_kind"],
                                            attempt=attempt, exit_code="n/a", expected="CASE-OK",
                                            actual="Rscript not found; pass --rscript", result="skipped"))
                        continue
                    script = r_examples[0] + "\n" + check + "\ncat('CASE-OK\\n')\n"
                    (root / "example.R").write_text(script, encoding="utf-8")
                    command = [args.rscript, "--vanilla", "example.R"]
                run = subprocess.run(command, input=script.encode() if case["language"] == "python" else b"",
                                     capture_output=True, cwd=tmp, env=environment(args.reduced_env, root),
                                     timeout=120)
            stdout = run.stdout.decode(errors="replace")
            passed = run.returncode == 0 and "CASE-OK" in stdout
            results.append(dict(case=case["case"], language=case["language"], input_kind=case["input_kind"],
                                attempt=attempt, exit_code=run.returncode, expected="exit 0 + CASE-OK",
                                actual=(stdout.strip()[-60:] or run.stderr.decode(errors="replace")[-120:]).replace("\n", " | "),
                                result="pass" if passed else "fail"))

    for row in results:
        print(row["case"], row["attempt"], row["result"], row["exit_code"])
    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
    failed = sum(1 for r in results if r["result"] != "pass")
    print(f"{len(results) - failed} of {len(results)} cases passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
