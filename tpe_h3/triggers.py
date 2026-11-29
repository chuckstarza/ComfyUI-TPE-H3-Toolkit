"""Trigger words for the LoRAs that are switched on in a queued prompt.

Sources, in order: rgthree's info file (where words can be edited by hand), a
.civitai.info sidecar, a LoRA Manager .metadata.json, then a one-off CivitAI lookup by
file hash (cached, and written back as a .civitai.info so it never runs twice).
"""

from __future__ import annotations

import os
import re

from .common import log, read_json, store_dir, write_json

# Loader node types whose enabled LoRAs we can read from an API-format prompt.
POWER_LORA = "Power Lora Loader (rgthree)"
CORE_LORA = ("LoraLoader", "LoraLoaderModelOnly")


def enabled_loras(prompt: dict | None) -> list[tuple[str, float]]:
    """(lora file, strength) for every LoRA switched on in the queued graph.

    Bypassed and muted nodes are not in the API prompt at all, so they never count.
    """
    found: list[tuple[str, float]] = []
    for node in (prompt or {}).values():
        if not isinstance(node, dict):
            continue
        ctype = node.get("class_type", "")
        inputs = node.get("inputs") or {}
        if ctype == POWER_LORA or ctype.startswith("Power Lora Loader"):
            for key, val in inputs.items():
                if key.startswith("lora_") and isinstance(val, dict) and val.get("on") and val.get("lora"):
                    s = val.get("strength")
                    s = float(s) if isinstance(s, (int, float)) else 1.0
                    if s != 0:
                        found.append((str(val["lora"]), s))
        elif ctype in CORE_LORA:
            name = inputs.get("lora_name")
            s = inputs.get("strength_model", 1.0)
            if isinstance(name, str) and name and isinstance(s, (int, float)) and s != 0:
                found.append((name, float(s)))
    seen, out = set(), []
    for name, s in found:
        if name not in seen:
            seen.add(name)
            out.append((name, s))
    return out


def _full_path(lora: str) -> str | None:
    try:
        import folder_paths

        return folder_paths.get_full_path("loras", lora)
    except Exception:
        return None


def _split(words) -> list[str]:
    out = []
    for raw in words or []:
        for part in re.split(r",\s*(?![^()]*\))", str(raw)):
            w = part.strip()
            if w and w not in out and len(w) <= 160:
                out.append(w)
    return out


def _from_rgthree(path: str) -> list[str] | None:
    data = read_json(path + ".rgthree-info.json")
    if not isinstance(data, dict) or not data.get("trainedWords"):
        return None
    words = []
    for entry in data["trainedWords"]:
        if isinstance(entry, dict) and (entry.get("civitai") or entry.get("user")) and entry.get("word"):
            words.append(entry["word"])  # tag-frequency words from metadata are not triggers
    return _split(words) or None


def _from_civitai_info(path: str) -> list[str] | None:
    data = read_json(path + ".civitai.info")
    if isinstance(data, dict):
        return _split(list(data.get("trainedWords") or []) + list(data.get("triggerWords") or [])) or None
    return None


def _from_lora_manager(path: str) -> list[str] | None:
    data = read_json(os.path.splitext(path)[0] + ".metadata.json")
    if isinstance(data, dict):
        civ = data.get("civitai") or {}
        return _split(civ.get("trainedWords") or data.get("trainedWords") or []) or None
    return None


def _cache_path() -> str:
    return os.path.join(store_dir(), "trigger_cache.json")


def _from_hash_lookup(path: str) -> list[str] | None:
    from . import civitai

    cache = read_json(_cache_path(), {}) or {}
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{path}|{st.st_size}|{int(st.st_mtime)}"
    if key in cache:
        return cache[key] or None
    words: list[str] = []
    try:
        sha = civitai.sha256_file(path)
        try:
            data = civitai.CivitaiClient().by_hash(sha)
        except civitai.CivitaiError as exc:  # offline: try again next run, do not remember "no words"
            log(f"trigger lookup for {os.path.basename(path)} postponed: {exc}")
            return None
        if data:
            words = civitai.trained_words(data)
            try:
                import json

                with open(path + ".civitai.info", "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
            except OSError:
                pass
    except Exception as exc:  # offline, no key, unknown file: just no words
        log(f"trigger lookup skipped for {os.path.basename(path)}: {exc}")
    cache[key] = words
    write_json(_cache_path(), cache)
    return words or None


def words_for(lora: str, allow_lookup: bool = True) -> tuple[list[str], str]:
    """Trigger words for one LoRA file, and where they came from."""
    path = _full_path(lora)
    if not path:
        return [], "file not found"
    for fn, where in ((_from_rgthree, "rgthree info"), (_from_civitai_info, "civitai.info"),
                      (_from_lora_manager, "LoRA Manager")):
        words = fn(path)
        if words:
            return words, where
    if allow_lookup:
        words = _from_hash_lookup(path)
        if words:
            return words, "CivitAI (by hash)"
    return [], "no trigger words listed"


def parse_overrides(text: str) -> list[tuple[str, str]]:
    """Lines of `part-of-filename = words` (or `= -` to drop a LoRA's words)."""
    out = []
    for line in (text or "").splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, _, val = line.partition("=")
        key, val = key.strip().lower(), val.strip()
        if key:
            out.append((key, val))
    return out


def collect(prompt: dict | None, max_per_lora: int = 3, overrides: str = "",
            allow_lookup: bool = True) -> tuple[list[str], list[str]]:
    """(trigger words to add, report lines)."""
    rules = parse_overrides(overrides)
    words, report = [], []
    for lora, strength in enabled_loras(prompt):
        name = lora.lower()
        rule = next((v for k, v in rules if k in name), None)
        if rule is not None:
            got = [] if rule in ("-", "") else _split([rule])
            where = "your override"
        else:
            got, where = words_for(lora, allow_lookup=allow_lookup)
            if max_per_lora > 0:
                got = got[:max_per_lora]
        shown = ", ".join(got) if got else "—"
        report.append(f"{os.path.basename(lora)} @ {strength:g}: {shown}  ({where})")
        for w in got:
            if w.lower() not in (x.lower() for x in words):
                words.append(w)
    return words, report
