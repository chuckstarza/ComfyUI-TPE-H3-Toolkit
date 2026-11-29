"""Run with ComfyUI's python from the ComfyUI folder:  python -m pytest custom_nodes/ComfyUI-TPE-H3-Toolkit/tests
or set COMFYUI_DIR. Tests that need ComfyUI internals are skipped when it is not importable."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
sys.path.insert(0, PACK)
comfy_dir = os.environ.get("COMFYUI_DIR")
if comfy_dir and comfy_dir not in sys.path:
    sys.path.insert(0, comfy_dir)
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")

if comfy_dir:
    try:  # run ComfyUI's device code on the CPU for these tests
        from comfy.cli_args import args as _args

        _args.cpu = True
    except Exception:
        pass
