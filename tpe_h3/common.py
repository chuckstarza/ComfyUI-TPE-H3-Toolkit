"""Shared helpers: logging, storage locations, and finding other node packs at runtime."""

from __future__ import annotations

import json
import os
import sys
import threading

TAG = "[TPE H3]"


def log(msg: str) -> None:
    print(f"{TAG} {msg}", flush=True)


def comfy_user_dir() -> str:
    try:
        import folder_paths

        return folder_paths.get_user_directory()
    except Exception:  # pragma: no cover - outside ComfyUI
        return os.path.join(os.path.expanduser("~"), ".tpe_h3")


def store_dir() -> str:
    """Private per-install folder for the key, the manifest and caches (never the workflow)."""
    path = os.path.join(comfy_user_dir(), "tpe_h3")
    os.makedirs(path, exist_ok=True)
    return path


_json_lock = threading.Lock()


def read_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path: str, data) -> None:
    with _json_lock:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)


def find_module(suffix: str, attr: str | None = None):
    """Find an already-imported module of another node pack by its dotted-name suffix.

    ComfyUI imports each custom node folder under its folder name, so the full name of
    a submodule depends on how the folder is called. Matching the tail keeps this
    working whatever the folder is named.
    """
    for name, mod in list(sys.modules.items()):
        if mod is None:
            continue
        if name == suffix or name.endswith("." + suffix):
            if attr is None or hasattr(mod, attr):
                return mod
    return None


def node_class(name: str):
    """A registered node class by its node id (works for any installed pack)."""
    try:
        import nodes

        return nodes.NODE_CLASS_MAPPINGS.get(name)
    except Exception:  # pragma: no cover
        return None


def node_result(out):
    """Tuple of outputs from a V1 (tuple) or V3 (io.NodeOutput) node call."""
    if out is None:
        return ()
    if isinstance(out, tuple):
        return out
    if isinstance(out, dict) and "result" in out:
        return tuple(out["result"])
    result = getattr(out, "result", None)
    if result is not None:
        return tuple(result)
    args = getattr(out, "args", None)
    if args is not None:
        return tuple(args)
    return (out,)
