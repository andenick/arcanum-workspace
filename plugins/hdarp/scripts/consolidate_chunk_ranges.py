"""Consolidate chunk-range-suffixed HDARP outputs into canonical files — HDARP Framework v6.2.

After a chunk-range-parallel round, each processor writes range-suffixed files
(FULL_TEXT_chunks_NNN_MMM.md, equations/equations_chunks_NNN_MMM.tex,
figures/figures_chunks_NNN_MMM.md). This merges them, in chunk order, into the canonical
FULL_TEXT.md / equations/equations.tex / figures/figures.md with boundary markers.
CSV tables are already unique by suffix and need no consolidation.

Implements the consolidation step referenced in /sphdarp (Consolidation After Chunk-Range Round).

Usage:
  python consolidate_chunk_ranges.py --kb-dir PATH [--dry-run]
"""
import argparse, os, re, glob

RANGE = re.compile(r"_chunks_(\d+)_(\d+)\.")

def order_key(path):
    m = RANGE.search(os.path.basename(path))
    return (int(m.group(1)), int(m.group(2))) if m else (10**9, 10**9)

def merge(parts, out_path, header_fmt, dry):
    parts = sorted(parts, key=order_key)
    if not parts:
        return f"  (no parts for {os.path.basename(out_path)})"
    blocks = []
    for p in parts:
        m = RANGE.search(os.path.basename(p))
        lo, hi = (m.group(1), m.group(2)) if m else ("?", "?")
        with open(p, encoding="utf-8") as f:
            body = f.read().strip()
        blocks.append(header_fmt.format(lo=lo, hi=hi) + "\n" + body)
    text = "\n\n".join(blocks) + "\n"
    if not dry:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    return f"  {os.path.basename(out_path)} <- {len(parts)} parts"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb-dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    kb = a.kb_dir
    log = [f"Consolidating {kb}" + (" (dry-run)" if a.dry_run else "")]

    log.append(merge(glob.glob(os.path.join(kb, "FULL_TEXT_chunks_*.md")),
                     os.path.join(kb, "FULL_TEXT.md"),
                     "<!-- chunks {lo}-{hi} -->", a.dry_run))
    log.append(merge(glob.glob(os.path.join(kb, "equations", "equations_chunks_*.tex")),
                     os.path.join(kb, "equations", "equations.tex"),
                     "% --- chunks {lo}-{hi} ---", a.dry_run))
    log.append(merge(glob.glob(os.path.join(kb, "figures", "figures_chunks_*.md")),
                     os.path.join(kb, "figures", "figures.md"),
                     "## chunks {lo}-{hi}", a.dry_run))
    csvs = glob.glob(os.path.join(kb, "CSV_Tables", "table_*_*.csv"))
    log.append(f"  CSV_Tables: {len(csvs)} files (unique by suffix — no consolidation needed)")
    print("\n".join(log))

if __name__ == "__main__":
    main()
