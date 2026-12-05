"""Switch off "thinking" for hybrid reasoning models run through llama-cpp-python.

Qwen3.x models such as Qwen3.8-27B think by default: they write a long hidden
reasoning block before the answer. Prompt Forge's Ollama and OpenAI-compatible
backends already ask for thinking off, but its local GGUF loader (llama-cpp-python)
has no way to pass that request, so the model spends Forge's whole answer budget
thinking and never writes the ===SEGMENT: sections ("The model returned no
===SEGMENT: markers").

The model's own chat template decides thinking from a template variable,
`enable_thinking`. llama-cpp-python's template renderers forward extra keyword
arguments to the template, so this sets enable_thinking=False there unless a caller
asks otherwise. Templates that never mention the variable (non-thinking models such
as Qwen3-VL-8B-Instruct) are unaffected.

Set TPE_ALLOW_LLM_THINKING=1 to leave thinking on.
"""

from __future__ import annotations

import importlib.machinery
import os
import sys

from .common import log

TARGET = "llama_cpp.llama_chat_format"
CLASSES = ("Jinja2ChatFormatter", "MTMDChatHandler")


def _wrap(fn):
    def __call__(self, *args, **kwargs):
        kwargs.setdefault("enable_thinking", False)
        return fn(self, *args, **kwargs)

    __call__.__wrapped__ = fn
    __call__._tpe_nothink = True
    return __call__


def patch(module) -> list[str]:
    done = []
    for name in CLASSES:
        cls = getattr(module, name, None)
        call = getattr(cls, "__dict__", {}).get("__call__") if cls is not None else None
        if call is None or getattr(call, "_tpe_nothink", False):
            continue
        cls.__call__ = _wrap(call)
        done.append(name)
    if done:
        log(f"llama-cpp: thinking switched off for {', '.join(done)} (TPE_ALLOW_LLM_THINKING=1 to keep it)")
    return done


class _PatchOnImport:
    """Patch llama-cpp's chat module the moment something imports it (Forge loads it lazily)."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname != TARGET:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or spec.loader is None or not hasattr(spec.loader, "exec_module"):
            return spec
        real = spec.loader.exec_module

        def exec_module(module, _real=real):
            _real(module)
            try:
                patch(module)
            except Exception as exc:  # never break llama-cpp itself
                log(f"llama-cpp thinking patch skipped: {exc}")

        spec.loader.exec_module = exec_module
        return spec


def install() -> None:
    if os.environ.get("TPE_ALLOW_LLM_THINKING", "").strip() in ("1", "true", "yes"):
        return
    module = sys.modules.get(TARGET)
    if module is not None:
        patch(module)
        return
    if not any(isinstance(f, _PatchOnImport) for f in sys.meta_path):
        sys.meta_path.insert(0, _PatchOnImport())
