"""Hopper CLI entry point.

Run from the engine folder with the 5090 venv:
  ..\\.venv-gpu\\Scripts\\python hopper.py <input> --out <kb_dir> [--model M] [--dpi N] [--escalate]

<input> = a PDF, a directory of PDFs (each -> its own KB folder), or a directory of page images.
Fully offline; no cloud/API at inference time.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from engine.batch import main  # noqa: E402

if __name__ == "__main__":
    main()
