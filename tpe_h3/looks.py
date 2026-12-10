"""Turn Look & Camera choices and style references into prompt-ready sentences."""

from __future__ import annotations

import os
import re
import unicodedata

from . import looks_data as D
from . import transform
from .common import log, read_json, store_dir

APPLY_FORGE = "Prompt Forge drafts"
APPLY_QUEUE = "Add when queued (no Forge)"
APPLY_BOTH = "Both"
APPLY_OFF = "Off"
APPLY_MODES = [APPLY_FORGE, APPLY_QUEUE, APPLY_BOTH, APPLY_OFF]

STRENGTHS = ["Full", "Standard", "Light"]
NO_PRESET = "None"

FORGE_RULE = ("If the idea names a director, film, cinematographer, photographer or painter as a style "
              "reference, translate that look into concrete framing, camera movement, lens, light, palette and "
              "texture, and never write the name itself. Take only the look: none of the reference's "
              "characters, story or cast.")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", text).strip() + " "


def references() -> list[dict]:
    refs = [dict(r) for r in D.REFERENCES]
    custom = read_json(os.path.join(store_dir(), "looks_custom.json"), [])
    if isinstance(custom, list):
        for r in custom:
            if isinstance(r, dict) and r.get("id") and r.get("name"):
                r = dict(r)
                r.setdefault("kind", "custom")
                r.setdefault("aliases", [r["name"].lower()])
                refs = [x for x in refs if x["id"] != r["id"]] + [r]
    elif custom:
        log("looks_custom.json must be a JSON list of looks; ignored.")
    return refs


def _by_id() -> dict:
    return {r["id"]: r for r in references()}


def preset_labels() -> list[str]:
    order = {"director": 0, "film": 1, "cinematographer": 2, "photographer": 3, "painter": 3, "genre": 4, "custom": 5}
    refs = sorted(references(), key=lambda r: (order.get(r.get("kind"), 9), r["name"].lower()))
    return [NO_PRESET] + [f"{r['name']} ({r.get('kind', 'look')})" for r in refs]


def option_labels(key: str) -> list[str]:
    return [label for label, _ in D.OPTIONS[key]]


def option_text(key: str, label: str | None) -> str:
    for lab, text in D.OPTIONS.get(key, []):
        if lab == label:
            return text
    return ""


_CUE = re.compile(
    r"(?i)(?:in the style of|style of|in the manner of|inspired by|in the vein of|the look of|look of|looks like|"
    r"shot like|feel of|vibe of|aesthetic of|à la|a la|reminiscent of|like the films? of|like a|like)\s+"
    r"(.{1,160}?)(?=[.;\n]|$)")
_ADJECTIVE = re.compile(r"(ian|esque)$")


def match(text: str, cue_only: bool = False) -> list[dict]:
    """References named in the text. With cue_only, only names that follow a style cue
    ("in the style of", "like", "inspired by"...) count, plus -ian / -esque adjectives -
    so an idea about 'a fight club in a basement' does not pull in a film's look."""
    if not text or not text.strip():
        return []
    hay = _norm(text)
    if cue_only:
        clauses = [_norm(m.group(1)) for m in _CUE.finditer(text)]
    refs, hits = references(), []
    for ref in refs:
        for alias in ref.get("aliases", []):
            a = _norm(alias)
            if a.strip() == "":
                continue
            if cue_only:
                ok = any(a in c for c in clauses) or (_ADJECTIVE.search(a.strip()) and a in hay)
            else:
                ok = a in hay
            if ok:
                pos = hay.find(a)
                hits.append((pos, ref))
                break
    hits.sort(key=lambda h: h[0])
    out, seen = [], set()
    for _, ref in hits:
        if ref["id"] not in seen:
            seen.add(ref["id"])
            out.append(ref)
    return out


def _preset_ref(label: str | None) -> dict | None:
    if not label or label == NO_PRESET:
        return None
    name = re.sub(r"\s*\([^)]*\)\s*$", "", label)
    for r in references():
        if r["name"] == name:
            return r
    return None


def merge(refs: list[dict]) -> dict:
    """Fields from the references; a film's own fields win over its director's."""
    by_id = _by_id()
    fields: dict[str, str] = {}
    expanded = []
    # A film is more specific than its director, so it speaks first.
    refs = [r for r in refs if r.get("kind") == "film"] + [r for r in refs if r.get("kind") != "film"]
    for ref in refs:
        expanded.append(ref)
        parent = by_id.get(ref.get("parent") or "")
        if parent and parent not in expanded:
            expanded.append(parent)
    for ref in expanded:
        for f in D.STYLE_FIELDS + D.CAMERA_FIELDS:
            if ref.get(f) and f not in fields:
                fields[f] = ref[f]
    return fields


def compose(settings: dict, brief: str = "", shot_briefs: list | None = None) -> dict:
    """Build the look.

    settings: the node's widget values. brief: a Prompt Forge idea to scan for style names.
    shot_briefs: Forge's per-shot boxes, scanned (with the idea) for a transformation.
    """
    settings = settings or {}
    refs = []
    preset = _preset_ref(settings.get("style_preset"))
    if preset:
        refs.append(preset)
    refs += [r for r in match(settings.get("style_reference", "")) if r not in refs]
    if brief:
        refs += [r for r in match(brief, cue_only=True) if r not in refs]
    fields = merge(refs)

    for key, field in D.OVERRIDES.items():
        text = option_text(key, settings.get(key))
        if text:
            fields[field] = text

    strength = settings.get("strength") or "Full"
    style_keys = {"Light": ("format", "grade"), "Standard": ("format", "grade", "light", "texture")}.get(
        strength, D.STYLE_FIELDS)
    camera_keys = {"Light": (), "Standard": ("framing", "camera")}.get(strength, D.CAMERA_FIELDS)

    style = [fields[k] for k in D.STYLE_FIELDS if k in style_keys and fields.get(k)]
    camera = []
    for key in ("shot_size", "camera_height"):
        t = option_text(key, settings.get(key))
        if t:
            camera.append(t)
    camera += [fields[k] for k in D.CAMERA_FIELDS if k in camera_keys and fields.get(k)]
    notes = (settings.get("custom_notes") or "").strip()
    if notes:
        camera.append(notes if notes[-1] in ".!?" else notes + ".")

    edited = (settings.get("edited_look") or "").strip()
    text = edited if edited else " ".join(style + camera).strip()

    unknown = ""
    ref_text = (settings.get("style_reference") or "").strip()
    if ref_text and not match(ref_text):
        unknown = ref_text

    forge = ""
    if text:
        forge = ("Look and camera for this clip - write it into the style sentence and every shot as observable "
                 "description, and never write a director, film, cinematographer or photographer name: " + text)
    if unknown and not edited:
        forge = (forge + " " if forge else "") + (
            f"Also match the look of this style reference, described in concrete visual terms rather than by "
            f"name: {unknown}.")
    shots = [str(s) for s in (shot_briefs or []) if isinstance(s, str)]
    transform_block = transform.forge_block(brief, *shots) if (brief or shots) else ""
    return {
        "text": text,
        "style": " ".join(style),
        "camera": " ".join(camera),
        "matched": [r["name"] for r in refs],
        "unknown": unknown,
        "forge_block": forge,
        "rule": FORGE_RULE,
        "edited": bool(edited),
        "transform_block": transform_block,
    }


EXPAND_SYSTEM = (
    "You are a cinematographer writing instructions for a video generation model that renders only what "
    "is described, never what is named. Convert the style reference you are given into concrete, "
    "observable visual description. Never write the name of any director, film, cinematographer, "
    "photographer, painter, studio or brand. No mood or judgement words; describe things that can be seen. "
    "Describe the image and the camera only, never the people in the reference or their ages. "
    "Answer with exactly these lines and nothing else, each one or two full sentences:\n"
    "FORMAT: capture medium and how it looks (grain, sharpness, flare)\n"
    "GRADE: the palette as named colours and contrast\n"
    "LIGHT: the light sources, direction and quality\n"
    "FRAMING: how shots are composed\n"
    "CAMERA: how the camera moves, using Push In, Pull Out, Pan, Tilt, Truck, Pedestal, Arc Shot, "
    "Tracking Shot, Static Shot, Zoom, Shake Slightly where they apply\n"
    "LENS: focal length feel and depth of field\n"
    "TEXTURE: grain, haze, diffusion or other surface qualities")


def parse_expansion(raw: str) -> str:
    """Tidy an LLM's FORMAT:/GRADE:/... answer into prompt sentences."""
    order = ["FORMAT", "GRADE", "TEXTURE", "LIGHT", "FRAMING", "CAMERA", "LENS"]
    found = {}
    for line in (raw or "").splitlines():
        m = re.match(r"\s*\**\s*([A-Z]+)\s*\**\s*:\s*(.+)", line)
        if m and m.group(1).upper() in order:
            found[m.group(1).upper()] = m.group(2).strip()
    if not found:
        return re.sub(r"\s+", " ", (raw or "")).strip()
    parts = []
    for key in order:
        v = found.get(key, "").strip()
        if v:
            parts.append(v if v[-1] in ".!?" else v + ".")
    return " ".join(parts)
