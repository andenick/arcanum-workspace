# Hopper runtime: optional vLLM tier on WSL2 (configuration and operations)

The default Hopper Line v2 path uses llama.cpp (`llama-server`) on the host and needs none of
this. This document covers the optional higher-throughput tier that serves some models through
vLLM inside WSL2. Keep the heavy, machine-specific runtime outside your project tree; keep the
engine code, corpus, gold files and reports inside it.

Example host (any comparable single-GPU machine works): one NVIDIA Blackwell-class GPU with 32 GB VRAM (sm_120), Windows 11, 64 GB RAM, WSL2.

Set `HOPPER_HOME` to your working folder (default `~/hopper`). `WSL_ROOT` below means the folder
on your host where you keep the distro disk image and runtime scripts.

## 1. What lives where

| Layer | Location | Back it up? | Why |
|---|---|---|---|
| Engine code, scripts, corpus, gold, results database, reports | `$HOPPER_HOME` | yes | small and worth versioning |
| Setup recipes (download scripts, environment file, bootstrap) | `$HOPPER_HOME` | yes | the runtime is reproducible from these |
| WSL2 distro disk image | `WSL_ROOT/<distro>` | no | large, rebuildable |
| vLLM virtual environment (`/opt/vllm`) | inside the distro, ext4 | no | rebuildable, fast |
| Model weight cache | `/opt/hf-cache` inside the distro | no | re-downloadable; ext4 loads fast |
| JIT and build caches | `/root/.cache/{vllm,inductor,triton}` | no | must be on ext4, because the Windows mount is non-executable |

Principle: the work and the recipe live with the project; the running machine lives outside it.

## 2. Validated stack (2026-05)

A distro created with `wsl --import` (no admin rights needed), GPU pass-through working
(`nvidia-smi`, `/dev/dxg`), a virtual environment with PyTorch 2.11.0 (cu130) and a vLLM
nightly. Check the current vLLM release notes before copying these versions.

## 3. Host and distro configuration (needs `wsl --shutdown`)

Host file `%UserProfile%\.wslconfig` caps the WSL2 VM so it cannot take all system RAM:

```ini
[wsl2]
memory=48GB
processors=12
swap=24GB
autoMemoryReclaim=gradual
localhostForwarding=true
```

Distro file `/etc/wsl.conf` enables systemd for a persistent service:

```ini
[boot]
systemd=true
[user]
default=root
```

Set `HF_HOME=/opt/hf-cache` so weights load from ext4, not through the Windows mount.

## 4. Persistent serving with systemd

Template `/etc/systemd/system/hopper-vllm@.service`:

```ini
[Unit]
Description=Hopper vLLM OCR server
After=network.target
[Service]
EnvironmentFile=/opt/hopper/vllm_env.sh
ExecStart=/opt/vllm/bin/vllm serve %i --trust-remote-code --no-enable-prefix-caching \
  --gpu-memory-utilization 0.85 --max-model-len 8192 --port 8000 --enforce-eager
Restart=always
TimeoutStartSec=900
[Install]
WantedBy=multi-user.target
```

Leave the unit disabled so no model sits in VRAM until you ask for one:

```bash
wsl -d <distro> -u root -- systemctl enable --now 'hopper-vllm@<hf-model-id>'
wsl -d <distro> -u root -- systemctl status 'hopper-vllm@<hf-model-id>'
```

## 5. Reproduce from scratch

1. Import an Ubuntu root file system as a new distro with `wsl --import`.
2. Inside it, install the build tools, create the virtual environment, install PyTorch from the
   cu130 index, then a vLLM nightly, then the CUDA compiler package. Keep these steps in one
   bootstrap script under `$HOPPER_HOME`.

## 6. Backup

`wsl --export <distro> <file>.tar` (empty `/opt/hf-cache` first for a small archive). Rebuilding
from the recipe is the primary path; the export is a convenience.

## 7. Operations

Serve a model: run your `serve.sh <hf-model-id>` inside the distro. Benchmark from the host
against `http://127.0.0.1:8000/v1`. Stop it with `pkill -f 'vllm serve'` inside the distro.
Use `127.0.0.1`, not `localhost`, because `localhost` may resolve to IPv6.

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `wsl --install` returns access denied | needs admin | use `wsl --import` |
| `libcudart.so.13` import error | PyTorch cu128 against a cu13 vLLM | install PyTorch from the cu130 index |
| `undefined symbol _ZNR5torch...` | PyTorch version differs from the one vLLM was built for | pin `torch==2.11.0` (cu130) |
| `Permission denied: 'ninja'` | caches on the Windows mount (non-executable) | put caches on ext4 and install `ninja-build` |
| flashinfer reports incompatible CUDA headers | nvcc and headers differ | set `VLLM_USE_FLASHINFER_SAMPLER=0` |
| spawn error on `<stdin>` | vLLM uses spawn inside WSL | put code in a `.py` file with a `__main__` guard |
| health check returns 000 from `localhost` | `localhost` resolves to IPv6, server is IPv4 | use `127.0.0.1` |
| slow weight load ("9P filesystem") | cache on the Windows mount | move `HF_HOME` to ext4 |

## Sources

- WSL configuration: https://learn.microsoft.com/en-us/windows/wsl/wsl-config
- Hugging Face cache management: https://huggingface.co/docs/huggingface_hub/guides/manage-cache
