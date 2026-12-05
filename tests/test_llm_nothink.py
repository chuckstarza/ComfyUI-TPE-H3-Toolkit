import os
import subprocess
import sys
import types

import pytest

from tpe_h3 import llm_nothink

PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The tail of a Qwen3-style chat template: thinking stays on unless enable_thinking is false.
QWEN_TEMPLATE = (
    "{%- for m in messages %}<|im_start|>{{ m.role }}\n{{ m.content }}<|im_end|>\n{%- endfor %}"
    "{%- if add_generation_prompt %}<|im_start|>assistant\n"
    "{%- if enable_thinking is defined and enable_thinking is false %}<think>\n\n</think>\n\n{%- endif %}"
    "{%- endif %}")


def _fake_module():
    seen = []

    class Jinja2ChatFormatter:
        def __call__(self, *, messages, **kwargs):
            seen.append(kwargs)
            return "ok"

    class MTMDChatHandler:
        def __call__(self, *, llama, messages, **kwargs):
            seen.append(kwargs)
            return "ok"

    return types.SimpleNamespace(Jinja2ChatFormatter=Jinja2ChatFormatter, MTMDChatHandler=MTMDChatHandler), seen


def test_patch_sets_thinking_off_but_respects_callers():
    mod, seen = _fake_module()
    assert llm_nothink.patch(mod) == ["Jinja2ChatFormatter", "MTMDChatHandler"]
    assert llm_nothink.patch(mod) == []  # idempotent
    mod.Jinja2ChatFormatter()(messages=[])
    mod.MTMDChatHandler()(llama=None, messages=[])
    mod.Jinja2ChatFormatter()(messages=[], enable_thinking=True)
    assert [k.get("enable_thinking") for k in seen] == [False, False, True]


def test_opt_out(monkeypatch):
    monkeypatch.setenv("TPE_ALLOW_LLM_THINKING", "1")
    before = list(sys.meta_path)
    llm_nothink.install()
    assert sys.meta_path == before


def test_real_llama_cpp_template_after_lazy_import():
    """Install first, import llama-cpp later (as Prompt Forge does), render a Qwen-style template."""
    pytest.importorskip("jinja2")
    code = f"""
import sys
sys.path.insert(0, {PACK!r})
from tpe_h3 import llm_nothink
llm_nothink.install()
try:
    import llama_cpp.llama_chat_format as m
except Exception as exc:
    print("SKIP", exc); raise SystemExit(0)
assert m.Jinja2ChatFormatter.__call__._tpe_nothink and m.MTMDChatHandler.__call__._tpe_nothink
fmt = m.Jinja2ChatFormatter(template={QWEN_TEMPLATE!r}, eos_token="<|im_end|>", bos_token="")
off = fmt(messages=[{{"role": "user", "content": "hi"}}]).prompt
on = fmt(messages=[{{"role": "user", "content": "hi"}}], enable_thinking=True).prompt
assert off.rstrip().endswith("</think>"), repr(off)
assert "</think>" not in on, repr(on)
print("OK")
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    if out.stdout.startswith("SKIP"):
        pytest.skip("llama-cpp-python not installed: " + out.stdout.strip())
    assert "OK" in out.stdout
