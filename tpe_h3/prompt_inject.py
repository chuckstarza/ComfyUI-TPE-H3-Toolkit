"""Put extra text in the right place of an H3 prompt.

H3 prompts are labelled sections. The visual description lives under
`integrated_multimodal_description:` (T2VA / I2VA / FL2VA / L2VA) or
`detailed_description:` (REF2VA). Style sentences belong at the start of that section,
before [Shot 1]; anything else (sound, subject definitions, retention) is left alone.
"""

from __future__ import annotations

import re

DESC_LABELS = ("integrated_multimodal_description", "detailed_description")
ALL_LABELS = ("subject_definitions", "summary", "retention_analysis", "detailed_description",
              "integrated_multimodal_description", "overall_soundscape", "non_diegetic_music")
_LABEL_RE = re.compile(r"(?im)^[ \t]*(" + "|".join(ALL_LABELS) + r")[ \t]*:[ \t]*")
_ALIGN_RE = re.compile(r"(?is)\A(\s*(?:for the target video|how the reference pictures align)[^\n]*\n?)+\s*")
_REFDESC_RE = re.compile(r"(?im)^Reference descriptions:")


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if text and text[-1] not in ".!?":
        text += "."
    return text


def description_span(prompt: str) -> tuple[int, int, str] | None:
    """(start, end, label) of the visual description body, or None for free-form prompts."""
    labels = list(_LABEL_RE.finditer(prompt))
    for i, m in enumerate(labels):
        if m.group(1).lower() in DESC_LABELS:
            end = labels[i + 1].start() if i + 1 < len(labels) else len(prompt)
            ref = _REFDESC_RE.search(prompt, m.end(), end)
            if ref:
                end = ref.start()
            return m.end(), end, m.group(1)
    return None


def _splice(before: str, body: str, after: str, lead: str, tail: str) -> str:
    if tail:
        body = body.rstrip() + " " + tail + ("\n\n" if after.strip() else "")
        after = after.lstrip()
    if lead:
        body = lead + " " + body.lstrip()
    return before + body + after


def insert(prompt: str, lead: str = "", tail: str = "", position: str = "description") -> tuple[str, str]:
    """Return (new prompt, where it went).

    lead goes before the description (so before [Shot 1]); tail goes after the last shot.
    position: "description" (recommended) or "start" (very top of the prompt).
    Text that is already present is not added twice.
    """
    prompt = prompt or ""
    lead, tail = _clean(lead), _clean(tail)
    if lead and lead in prompt:
        lead = ""
    if tail and tail in prompt:
        tail = ""
    if not lead and not tail:
        return prompt, "nothing new to add"

    if position == "start" and lead:
        prompt = lead + "\n\n" + prompt.lstrip()
        lead, where = "", "top of the prompt"
        if not tail:
            return prompt, where
    else:
        where = ""

    span = description_span(prompt)
    if span:
        start, end, label = span
        out = _splice(prompt[:start], prompt[start:end], prompt[end:], lead, tail)
        return out, where or f"start of {label}"

    # Free-form: keep any reference-alignment sentences on top, then the look.
    m = _ALIGN_RE.match(prompt)
    head = prompt[:m.end()] if m else ""
    rest = prompt[m.end():] if m else prompt
    ref = _REFDESC_RE.search(rest)
    body, after = (rest[:ref.start()], rest[ref.start():]) if ref else (rest, "")
    out = head + _splice("", body, after, lead, tail)
    return out, where or "start of the description"


WIDE_WORDS = re.compile(
    r"(?i)\b(extreme wide|wide shot|wide angle|wide-angle|wide framing|long shot|full shot|full-body|full body|"
    r"establishing|aerial|drone|crowd|bird'?s[- ]eye|overhead shot|from a distance|in the distance|far away|"
    r"head to (?:toe|feet)|small in (?:the )?frame|tiny figure)\b")


def mentions_wide(prompt: str) -> bool:
    return bool(WIDE_WORDS.search(prompt or ""))
