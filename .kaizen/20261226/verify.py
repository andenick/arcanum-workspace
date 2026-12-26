"""Offline checkout audit. Run from the Git root with Python 3.11+.

The index is the candidate. Stage intended changes first. No product module is
imported or executed. --snapshot inspects an existing commit without checkout.
"""
from __future__ import annotations
import argparse, ast, collections, json, os, re, subprocess, sys, tempfile, unicodedata, warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKIP = ".kaizen/20261226/"
KEYS = ("missingInputs","conflictEntries","caseAliases","nonPortablePaths","badJson",
        "duplicateJsonKeys","syntaxErrors","lfsPointers","missingLocalLinks","missingAnchors")
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])([.]|$)", re.I)


def git(*args, data=None):
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], input=data,
                          stdout=subprocess.PIPE, check=True).stdout


def entries(snapshot):
    command = (["ls-tree","-rz",snapshot] if snapshot else ["ls-files","-sz"])
    for item in git(*command).split(b"\0"):
        if not item:
            continue
        meta, path = item.split(b"\t", 1)
        mode, field, value = meta.decode("ascii").split()
        label = path.decode("utf-8","surrogateescape")
        if not label.startswith(SKIP):
            yield label, mode, value if snapshot else field, 0 if snapshot else int(value)


def blobs(ids):
    if not ids:
        return
    # Bound resident memory and never submit path strings to cat-file.
    for i in range(0, len(ids), 64):
        keys = ids[i:i+64]
        raw = git("cat-file","--batch", data=("\n".join(keys)+"\n").encode())
        pos = 0
        for expected in keys:
            end = raw.index(b"\n", pos)
            oid, kind, length = raw[pos:end].split()
            if oid.decode()!=expected or kind!=b"blob":
                raise ValueError("Unresolvable tracked object")
            pos = end+1
            yield raw[pos:pos+int(length)]
            pos += int(length)+1


def inspect(rows, payloads, anchors, missing=()):
    problems = {k:[] for k in KEYS}
    paths = {x[0] for x in rows}
    def flag(metric, name):
        problems[metric].append(name)
    aliases = {}
    for key in anchors:
        if key not in paths:
            flag("missingAnchors", key)
    for key in sorted(missing):
        flag("missingInputs", key)
    for path, mode, oid, stage in rows:
        if stage:
            flag("conflictEntries", path)
        folded = unicodedata.normalize("NFC",path).casefold()
        if aliases.setdefault(folded, path)!=path:
            flag("caseAliases", path)
        if any(RESERVED.match(p) or p.endswith((" ",".")) or re.search(r'[<>:"\\|?*\x00-\x1f]',p)
               for p in path.split("/")):
            flag("nonPortablePaths", path)
    def invalid(value):
        raise ValueError("non-finite number")
    for path, data in payloads:
        if data.startswith(b"version https://git-lfs.github.com/spec/v1"):
            flag("lfsPointers",path)
            continue
        if path.endswith(".py"):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    ast.parse(data,filename=path)
            except (SyntaxError,ValueError,UnicodeError,RecursionError):
                flag("syntaxErrors",path)
        elif path.endswith(".json"):
            duplicate = False
            def unique(pairs):
                nonlocal duplicate
                duplicate |= len(dict(pairs)) != len(pairs)
                return dict(pairs)
            try:
                json.loads(data, object_pairs_hook=unique, parse_constant=invalid)
                if duplicate:
                    flag("duplicateJsonKeys",path)
            except (UnicodeError,ValueError,RecursionError):
                flag("badJson",path)
        elif path.lower().endswith(".md"):
            # Literal relative inline references only. Do not resolve external links.
            text = re.sub(r"(?ms)^\s*```.*?^\s*```[^\n]*", "", data.decode("utf-8","replace"))
            for link in re.findall(r"\]\(((?:[.]{1,2}/)?[\w.-]+(?:/[\w.-]+)*[.](?:md|py|json|csv|html|js|tsx?))(?:#[^)]*)?\)",text):
                import posixpath
                target=posixpath.normpath(posixpath.join(posixpath.dirname(path),link))
                if target not in paths:
                    flag("missingLocalLinks",path+" -> "+link)
    return problems


def measure(snapshot, anchors):
    rows = list(entries(snapshot))
    if not rows:
        raise ValueError("No tracked inputs")
    if any(row[3] for row in rows):
        raise ValueError("Unresolved index conflicts")
    files=[(p,oid) for p,m,oid,_ in rows if m.startswith("100")]
    sizes=git("cat-file","--batch-check=%(objectsize)",
              data="".join(oid+"\n" for _,oid in files).encode()).splitlines()
    if len(sizes)!=len(files):
        raise ValueError("Object inventory incomplete")
    chosen=[(p,oid) for (p,oid),s in zip(files,sizes)
            if int(s)<=1024 or (p.lower().endswith((".py",".json",".md")) and int(s)<=4*1024*1024)]
    missing=[] if snapshot else [p for p,m,_,_ in rows if m!="160000" and not os.path.lexists(p)]
    issues=inspect(rows,zip((p for p,_ in chosen),blobs([oid for _,oid in chosen]),strict=True),anchors,missing)
    return {"tracked":len(rows),"inspected":len(chosen),"metrics":{k:len(v) for k,v in issues.items()}},issues


def regress(metrics, config):
    rules=config["metrics"]
    if set(rules)!=set(KEYS) or set(metrics)!=set(KEYS) or config.get("schemaVersion")!="1.0.0":
        raise ValueError("Incomplete metric set or incompatible schema")
    failures=[]
    for key in KEYS:
        rule=rules[key]
        if rule["dir"]!="lower" or rule["epsilon"]!=0 or rule["target"]!=0:
            raise ValueError("Incompatible direction or tolerance")
        for n in (metrics[key],rule["floor"]):
            if type(n) is not int or n<0:
                raise ValueError("Expected a nonnegative count")
        if metrics[key]>rule["floor"]:
            failures.append(key)
    return failures


def negative():
    fixtures=[("A.py",b"if :"),("a.py",b"pass"),("CON.txt",b""),
              ("a.json",b'{"x":1,"x":2}'),("n.json",b'{"x": NaN}'),
              ("read.md",b"[missing](missing.py)"),("binary",b"version https://git-lfs.github.com/spec/v1\n")]
    rows=[(k,"100644","0",1 if k=="a.py" else 0) for k,_ in fixtures]
    problems=inspect(rows,fixtures,["lost"],["absent"])
    bad={k:len(v) for k,v in problems.items()}
    if any(n!=1 for n in bad.values()):
        raise AssertionError(bad)
    good=inspect([("ok.py","100644","0",0)],[("ok.py",b"pass\n")],["ok.py"])
    if any(good.values()):
        raise AssertionError(good)
    config={"schemaVersion":"1.0.0","metrics":{k:dict(dir="lower",floor=0,epsilon=0,target=0) for k in KEYS}}
    if set(regress(bad,config))!=set(KEYS):
        raise AssertionError("Corruption missed")
    for value in [None,-1,True,0.1]:
        try:
            regress(dict(bad,badJson=value),config)
        except ValueError:
            continue
        raise AssertionError("Invalid measurement passed")
    print("10 negative controls, 4 malformed metrics and 1 clean control passed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--measure-only", action="store_true")
    parser.add_argument("--details",action="store_true")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.self_test:
        negative()
        return
    if args.snapshot and not re.fullmatch(r"[0-9a-f]{40}|HEAD",args.snapshot):
        raise ValueError("Use a full SHA or HEAD")
    if git("rev-parse","--show-prefix").strip():
        raise ValueError("Run at the repository root")
    anchors=json.loads((HERE/"anchors.json").read_text(encoding="utf-8"))
    if not anchors or not all(isinstance(s,str) and s for s in anchors):
        raise ValueError("Empty or invalid input contract")
    report,issues=measure(args.snapshot,anchors)
    output=json.dumps(report,sort_keys=True)
    print(output)
    if args.details:
        print(json.dumps(issues,indent=2))
    if args.out:
        args.out.write_text(output+"\n",encoding="utf-8")
    if args.measure_only:
        return
    failures=regress(report["metrics"],json.loads((HERE/"kaizen_ratchet.json").read_text()))
    if failures:
        raise SystemExit("Regressed: "+", ".join(failures))
    if not args.snapshot:
        git("diff","--no-ext-diff","--quiet","--ignore-submodules=none")
    print("Checkout gate passed. Product tests are separate.")


if __name__=="__main__":
    main()
