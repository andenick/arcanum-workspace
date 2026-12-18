# Dependencies

What the engine needs, what ships, and what you must supply. Model weights are never shipped.

| Item | Status | Notes |
|---|---|---|
| `engine/` Python code (HL2 line, model server wrappers, integration scripts) | bundled | MIT, see repository `LICENSE` |
| Model weights (GGUF files) | user-supplied | GLM-OCR, dots.ocr, olmOCR-2, Qwen-VL family, Gemma and others named in `engine/engine/config.py`. Each has its own licence; check it before use. Not shipped, not mirrored. |
| llama.cpp (`llama-server`) | user-supplied | MIT. Build or download it; point `HOPPER_HOME/llama.cpp/` at it. |
| NVIDIA GPU and CUDA build of PyTorch | user-supplied | developed on a 32 GB RTX 5090; install the build matching your card |
| PyMuPDF | user-supplied via `engine/requirements.txt` | AGPL-3.0 or a commercial licence from its vendor. It is installed by the user, not redistributed here. Check that AGPL terms suit your use. |
| beautifulsoup4, lxml, Pillow, numpy, jiwer, editdistance, apted, huggingface-hub | user-supplied via `engine/requirements.txt` | permissive or similar licences; verify with your own `pip` metadata |
| Local `ppdoclayout` layout worker and the native-tier worker | user-supplied | optional tiers; the engine falls back when they are absent. Their paths come from `HOPPER_HOME`. |
| Private benchmark battery and evaluation harness | removed | the battery package is not shipped; the public harness is in https://github.com/andenick/hopper-line (`harness/`) |
| Private campaign states, hand-off notes, investigation plans, review samples | removed | internal working records |
| Name-assignment (renamer) scripts | removed | outside the extraction scope of this plugin |
| `kbip` plugin | required | the integration pipeline that `hopper-integrate` hands off to |
