"""Transformation rules for Prompt Forge.

When a Forge idea has a person's clothing, look or material changing on screen, the
Forge hook adds these rules to the brief. Without them the writer reaches for "she
transforms into..." and H3 renders a cross-fade (a wash) or a jump between looks (a
snap). The rules make the writer describe the change as something H3 can draw: a
change travelling from one point in surges, the body reacting ahead of it, the old
material resisting before it converts, a new stage in every shot, and hands that are
placed in frame instead of appearing from nowhere. Whole-person changes (hair, face,
body) are covered too.

Detection is by wording: "transforms", "turns into", "her outfit changes", "Look A ...
Look B" and the like. Type "transformation" anywhere in the idea to force it.
Set TPE_TRANSFORM_RULES=0 to switch it off.
"""

from __future__ import annotations

import difflib
import os
import re

_DETECT = re.compile(
    r"""(?ix)
    \b(?:transform\w*|morph(?:s|ed|ing)?|metamorphos\w*|shape-?shift\w*)\b
    | \b(?:turn|turns|turned|turning|change|changes|changed|changing|convert|converts|converted|converting)\s+into\b
    | \b(?:outfit|clothes|clothing|costume|dress|garment|suit|uniform|look)s?\s+
        (?:change|changes|changed|changing|convert\w*|turns?|turning|morph\w*)\b
    | \bchang(?:e|es|ed|ing)\s+(?:her|his|their|its)\s+(?:outfit|clothes|clothing|costume|look|uniform)\b
    | \blook\s*a\b.{0,120}?\blook\s*b\b
    """,
    re.S,
)

FORGE_BLOCK = """Transformation rules - this clip shows a person changing on screen (clothing, look or body). Use these ideas in your own words for this clip; never copy a sentence from these rules, and never repeat one of your own sentences in a later shot.
HOW THE CHANGE MOVES
1. It starts at ONE named point with a cause in the scene and travels outward from there. Never everywhere at once, never a cross-dissolve, never a line passing over her like a scan.
2. It moves in surges, not a steady sweep: a surge on a breath or a heartbeat, a stall, then the next. Every surge costs the body something visible: a flinch, the jaw clenching, the fingers locking rigid, a breath caught and held.
3. Just ahead of the change the body reacts: goosebumps rise, the skin flushes, tendons stand out, the clothes pull tight as the body under them shifts.
4. Old material resists before it gives: the weave stretches, threads pop, a seam strains. Then, in a narrow band, it converts: the cloth loses half its thickness and draws tight. Behind that band there is only the new material, nothing beneath it, and the outline is narrower. Fastenings sink and the surface closes flush. Edges and hems go last.
5. Hair, face and body changes are living tissue (no blood, torn skin or decay unless the idea asks for horror): hair colour rises from the roots and the hair lengthens strand by strand; jaw, cheekbones and shoulders reshape under unbroken skin one feature at a time, with a visible strain and release; skin tone shifts from beneath like a flush; marks and tattoos darken up from under the skin. The face changes last but finishes before the clip ends.
6. She stays clothed throughout. Each part of the new outfit arrives as the old one goes, so no part of her is ever bare in between. Lace, mesh and other open fabrics are lined and opaque, as the reference shows them. The change looks the way the idea's world works - sci-fi: a hairline band of cold cyan light with a fine grid of brighter points; magic: a thin seam of warm gold light with a few drifting sparks; otherwise what the idea describes.
WHAT IS IN FRAME
7. Describe people and clothes only as the references and their descriptions state them. Add no garment, part of a garment, colour, feature or accessory they do not have.
8. Exactly one person is in frame. When she becomes someone else, the second reference is never a second person in the scene: it is only what she ends up looking like; none of it appears until the change produces it on her body, and by the end all of it has.
9. Nothing appears from nowhere. At the start of every shot, say where each of her hands is and what it rests on or holds. In a close-up only what is already in frame may act; anything that enters is described entering, from a named side.
SHOTS
10. Open on an extreme close-up of the change at its smallest scale. Space the cuts evenly: no shot longer than about a third of the clip. Every shot is a new stage, further on than the shot before, on a part of the body not yet shown in detail; begin each later shot by saying which parts are already changed, exactly as at the end of the previous shot, and which are still as they were.
11. Show the face changing in a head-and-shoulders shot. A full-body shot comes only once the face is finished.
12. The change must FINISH inside the clip, with at least 1.5 seconds left. The last shot names every part of the finished look in the same words as the second reference's description (hair colour and length, face, build, marks and tattoos, piercings, nails, each garment, footwear), says the change halts there, then holds on her: her pull stops, her shoulders drop, her breathing slows.
13. She tries one physical thing twice and it fails in a way you can see. Write the face and the body, never emotion words.
SOUND AND WORDING
14. Sound comes a beat before each surge is seen: a creak of stretching fabric, a crackle under the skin, a soft click of cartilage for body changes, her breath catching, plus the world's sound for the change (a rising tone, a static hiss).
15. Where the mode has subject definitions, the old look and the new look are separate subjects; describe every face there in detail (face shape, eyes, brows, nose, lips, marks and where they are, hair colour, length and parting). In a retention analysis the starting person is partially_preserved and the look she ends with is attribute_transfer. For the change itself never write: transform, morph, dissolve, fade, blend, melt, flow, spread over, climb, coat, bleed, wash over."""


def enabled() -> bool:
    return os.environ.get("TPE_TRANSFORM_RULES", "").strip().lower() not in ("0", "false", "no", "off")


def is_transformation(*texts: str) -> bool:
    return any(_DETECT.search(t or "") for t in texts)


def forge_block(*texts: str) -> str:
    """The rules for a Forge brief, or "" when the idea is not about a transformation."""
    if not enabled() or not is_transformation(*texts):
        return ""
    return FORGE_BLOCK


# ── Labelled pictures (Forge's REF2VA easy mode) ────────────────────────────────
# In easy mode the Forge writes subject definitions and retention lines itself,
# from what is typed in each picture's note boxes. A name typed there ("sara")
# ends up as "keep: sara", which gives H3 nothing to carry over. For a change
# from one character into another, these notes say what each picture is for.

START_NOTE = "the face, hair and outfit at the start of the clip only; the change replaces them"
END_NOTE = ("everything the change ends in: the face, hair, build, skin marks and tattoos, piercings, "
            "jewellery and watch, nails, every garment exactly as shown (lined, opaque fabric where it is lace "
            "or mesh) and the shoes; not the background or the pose")

_NAME_NOTE = re.compile(r"^[^\W\d_][\w' -]{0,28}$", re.U)
_INTO = re.compile(r"(?i)\b(?:into|becom(?:e|es|ing))\s+(?:a\s+|an\s+)?([^\W\d_][\w'-]*)")


def _character(ref) -> int | None:
    if not isinstance(ref, dict) or ref.get("kind", "image") != "image":
        return None
    role = str(ref.get("easy_role") or "")
    if role.startswith("character-") and role.rsplit("-", 1)[1].isdigit():
        return int(role.rsplit("-", 1)[1])
    kinds, who = ref.get("picture_kinds"), ref.get("who")
    if isinstance(kinds, list) and "character" in kinds and isinstance(who, list) and len(who) == 1:
        try:
            return int(who[0])
        except (TypeError, ValueError):
            return None
    return None


def _bare_name(text) -> str:
    """The note when it is only a name (one to three words), else ""."""
    text = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")
    if text and _NAME_NOTE.match(text) and len(text.split()) <= 3:
        return text
    return ""


def _mentioned(name: str, words: list[str]) -> int:
    """Index of the first word in the idea that is this name (spelling allowed to drift: jas / Jaz), or -1."""
    target = name.lower()
    for i, w in enumerate(words):
        if difflib.SequenceMatcher(None, target, w.lower()).ratio() >= 0.66:
            return i
    return -1


def prepare_references(brief: str, references) -> dict:
    """For a transformation between exactly two labelled characters, say which is the start and
    which is the end, and replace empty or name-only notes with notes H3 can use.

    Returns {"notes": {index: {"keep": text, "instructions": ""}}, "names_line": text}. Notes the
    person actually wrote (anything more than a name) are never touched."""
    out = {"notes": {}, "names_line": ""}
    if not isinstance(references, list):
        return out
    chars = {}
    for i, ref in enumerate(references):
        num = _character(ref)
        if num is not None:
            chars.setdefault(num, []).append(i)
    if len(chars) != 2:
        return out
    first, second = sorted(chars)
    names = {}
    for num, idxs in chars.items():
        for i in idxs:
            ref = references[i]
            name = _bare_name(ref.get("instructions")) or _bare_name(ref.get("keep"))
            if name:
                names[num] = name
                break
    words = re.findall(r"[^\W\d_][\w'-]*", brief or "")
    end = second
    into = [m.group(1) for m in _INTO.finditer(brief or "")]
    for num, name in names.items():
        if any(difflib.SequenceMatcher(None, name.lower(), w.lower()).ratio() >= 0.66 for w in into):
            end = num
            break
    start = first if end == second else second

    for num, note in ((start, START_NOTE), (end, END_NOTE)):
        for i in chars[num]:
            ref = references[i]
            instructions, keep = str(ref.get("instructions") or ""), str(ref.get("keep") or "")
            if (instructions.strip() and not _bare_name(instructions)) or (keep.strip() and not _bare_name(keep)):
                continue  # the person wrote a real note: leave it alone
            out["notes"][i] = {"keep": note, "instructions": ""}

    def who(num):
        at = _mentioned(names[num], words) if num in names else -1
        return f"{words[at]} is Character {num}" if at >= 0 else f"Character {num}"  # the idea's own spelling
    out["names_line"] = (f"Who is who: {who(start)} - how she looks at the start. {who(end)} - "
                         f"the look the change ends in, not a second person in the scene.")
    return out
