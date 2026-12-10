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

from .prompt_inject import description_span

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
1. It hits suddenly, in the middle of something ordinary she is doing, at ONE named point, and travels outward from there. Never everywhere at once, never a cross-dissolve, never a line passing over her like a scan.
2. It comes in violent surges with stalls between them, and every surge moves her whole body: she doubles over, staggers, her knees buckle, she catches herself on the floor or on something in the scene, her back arches, she drags herself back up. She is never standing still.
3. It is real and it hurts. Under the skin bones shift with an audible crack, a ridge travels along the arm or spine, muscles cord and spasm, veins stand out, sweat beads, her hands shake. No blood, torn skin or decay unless the idea asks for gore.
4. Just ahead of the change the body reacts: goosebumps, a flush, tendons standing out, the clothes pulling tight as the body under them shifts.
5. Old material resists before it gives: the weave stretches, threads pop, a seam strains. Then in a narrow band it converts: the cloth loses half its thickness and draws tight. Behind the band there is only the new material, nothing beneath it, and the outline is narrower. Fastenings sink and the surface closes flush. Edges and hems go last.
6. Hair, face and body reshape as living tissue: hair colour rises from the roots and the hair lengthens strand by strand; jaw, cheekbones and shoulders reshape under unbroken skin one feature at a time, each with a crack and a spasm; skin tone shifts from beneath like a flush; marks and tattoos darken up from under the skin. The face changes last but finishes before the clip ends.
7. She stays clothed throughout: each part of the new outfit arrives as the old one goes, so no part of her is ever bare in between. Lace, mesh and other open fabrics are lined and opaque, as the reference shows them. The change looks the way the idea's world works - sci-fi: a hairline band of cold cyan light with a fine grid of brighter points; magic: a thin seam of warm gold light with a few drifting sparks; otherwise what the idea describes.
WHAT IS IN FRAME
8. Describe people and clothes only as the references and their descriptions state them. Add no garment, part of a garment, colour, feature or accessory they do not have.
9. Exactly one person is in frame. When she becomes someone else, the second reference is only what she ends up looking like, never a second person in the scene; none of it appears until the change produces it on her body, and by the end all of it has.
10. Nothing appears from nowhere: at the start of every shot, say where her hands are and what they touch.
SHOTS
11. Only the first shot is a close-up: the first surge hitting. Every later shot is medium or wider, so her whole upper body moves and reacts in frame, and at least one shot shows her full body staggering. The camera is handheld and reacts to her: it jolts when she buckles and pulls back as she staggers. Show the face change chest-up.
12. Space the cuts evenly: no shot longer than about a third of the clip. Every shot is a further stage; begin each later shot by saying which parts are already changed, exactly as at the end of the previous shot, and which are still as they were.
13. The change must FINISH inside the clip, with at least 1.5 seconds left. The last shot names every part of the finished look in the same words as the second reference's description (hair colour and length, face, build, marks and tattoos, piercings, nails, each garment, footwear) and says the change halts there; then her body gives out: she sags, her breathing slows, her hands fall still.
14. She fights it: twice she tries to stop it with her hands, and it fails in a way you can see. Write the face and the body, never emotion words.
SOUND AND WORDING
15. Sound comes a beat before each surge is seen: a crack of bone, fabric creaking, a crackle under the skin, plus the world's sound (a rising tone, a static hiss). Her pain is heard: sharp cries, ragged gasps, a groan through clenched teeth - no words.
16. Where the mode has subject definitions, the old look and the new look are separate subjects; describe every face there in detail (face shape, eyes, brows, nose, lips, marks and where they are, hair colour, length and parting). In a retention analysis the starting person is partially_preserved and the look she ends with is attribute_transfer. For the change itself never write: transform, morph, dissolve, fade, blend, melt, flow, spread over, climb, coat, bleed, wash over."""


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


# ── Stage plan: what each shot reaches ─────────────────────────────────────────
# Small writers given rules alone wrote shot after shot of "starting to change"
# and never finished. A plan with a target per shot, at set times, fixes that.

_PERSON_STAGES = {
    1: ["the first surge hits at the starting point; the outfit converts outward from there, then her build "
        "reshapes, then her hair, then her face, feature by feature"],
    2: ["the first surge hits at the starting point; by the end of this shot the whole outfit has converted "
        "and her build has reshaped",
        "her hair colour rises from the roots and the hair finishes lengthening; then her face changes, "
        "feature by feature"],
    3: ["the first surge hits at the starting point; by the end of this shot the outfit has converted from "
        "there across about a third of her",
        "the rest of the outfit converts and her build reshapes; her hair colour starts rising from the roots. "
        "By the end of this shot the outfit is complete",
        "the hair finishes, then her face changes, feature by feature"],
    4: ["the first surge hits at the starting point; by the end of this shot the outfit has converted from "
        "there across about a third of her",
        "the rest of the outfit converts; by the end of this shot it is complete",
        "her build reshapes and her hair colour rises from the roots as the hair lengthens; by the end of this "
        "shot the hair is finished",
        "her face changes, feature by feature"],
    5: ["the first surge hits at the starting point and the outfit starts converting there",
        "the outfit converts across the rest of her; by the end of this shot it is complete",
        "her build reshapes; by the end of this shot her body is finished",
        "her hair colour rises from the roots and the hair lengthens; by the end of this shot it is finished",
        "her face changes, feature by feature"],
}

_CLOTHES_STAGES = {
    1: ["the first surge hits at the starting point and the change converts outward across her, the edges "
        "and hems last"],
    2: ["the first surge hits at the starting point; by the end of this shot about half the outfit has converted",
        "the rest converts, the edges, hems and fastenings last"],
    3: ["the first surge hits at the starting point; by the end of this shot about a third has converted",
        "the change converts across her torso and arms; by the end of this shot only the legs, edges and hems "
        "are left",
        "the last parts convert, the edges, hems and fastenings last"],
    4: ["the first surge hits at the starting point and converts the area around it",
        "the change converts across her torso",
        "the change converts down her arms and legs",
        "the edges, hems and fastenings convert last"],
    5: ["the first surge hits at the starting point and converts the area around it",
        "the change converts across her torso",
        "the change converts down her arms",
        "the change converts down her legs",
        "the edges, hems and fastenings convert last"],
}


def pick_shots(duration) -> int:
    """Shots for a transformation when the Shots setting is Auto."""
    try:
        return 4 if float(duration) > 12 else 3
    except (TypeError, ValueError):
        return 3


def _stamp(seconds: float) -> str:
    seconds = round(seconds * 2) / 2  # half-second steps
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


def stage_plan(duration, shots, person_change: bool) -> str:
    """One target per shot, at evenly spaced times, ending with the change complete."""
    try:
        n = max(1, min(5, int(shots)))
    except (TypeError, ValueError):
        n = 3
    try:
        total = float(duration)
    except (TypeError, ValueError):
        total = 0.0
    stages = (_PERSON_STAGES if person_change else _CLOTHES_STAGES)[n]
    end_look = ("she is completely the look she ends with, every part of it named as its description gives it"
                if person_change else "every part of the new outfit is in place, each named")
    lines = ["Stage plan - follow it exactly. Each shot reaches its own target, and no two shots describe "
             "the same stage:"]
    for i, stage in enumerate(stages):
        if total > 0:
            start = total * i / n
            when = "from the start" if i == 0 else f"at {_stamp(start)}"
        else:
            when = "first" if i == 0 else "next"
        line = f"[Shot {i + 1}] {when}: {stage}"
        if i == n - 1:
            finish = f"by {_stamp(max(total - 1.5, total * (n - 1) / n + 0.5))}" if total > 0 else "before the end"
            line += f"; {finish} it is complete - {end_look} - and the change halts; then her body gives out and " \
                    "her breathing slows until the end"
        lines.append(line + ".")
    return "\n".join(lines)


# ── Checking what the writer sent back ─────────────────────────────────────────

_SHOT_SPLIT = re.compile(r"\[Shot\s+(\d+)\]", re.I)
_FINISHED = re.compile(r"(?i)\b(?:halts?|halted|complete|completed|finished|fully formed)\b")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']{3,}", text.lower())}


def check_prompt(prompt: str) -> list[str]:
    """Plain-language warnings about a drafted transformation prompt, or []."""
    text = prompt or ""
    span = description_span(text)  # only the shots: retention and sound lines also say "[Shot 4]"
    if span:
        text = text[span[0]:span[1]]
    marks = list(_SHOT_SPLIT.finditer(text))
    if not marks:
        return []
    end = len(text)
    shots = []
    for i, m in enumerate(marks):
        stop = marks[i + 1].start() if i + 1 < len(marks) else end
        shots.append((int(m.group(1)), text[m.end():stop]))
    warnings = []
    repeats = []
    for j in range(1, len(shots)):
        wj = _words(shots[j][1])
        for i in range(j):
            wi = _words(shots[i][1])
            if wi and wj and len(wi & wj) / len(wi | wj) >= 0.6:
                repeats.append(shots[j][0])
                break
    if repeats:
        listed = ", ".join(str(n) for n in repeats)
        warnings.append(f"The writer repeated itself: shot{'s' if len(repeats) > 1 else ''} {listed} "
                        f"{'are' if len(repeats) > 1 else 'is'} near-copies of an earlier shot. Regenerate before you queue.")
    if not _FINISHED.search(shots[-1][1]):
        warnings.append("The change never finishes: the last shot does not say it is complete. "
                        "Regenerate before you queue.")
    return warnings


def _picked_shots(shots) -> int | None:
    try:
        n = int(shots)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def prepare_forge(brief: str, references, duration, shots) -> dict:
    """Everything the Forge hook adds for a transformation besides the rules: the picture notes,
    who is who, the Shots count when it was left on Auto, and the stage plan."""
    out = prepare_references(brief, references)
    picked = _picked_shots(shots)
    out["shots_set"] = None if picked else pick_shots(duration)
    out["stage_plan"] = stage_plan(duration, picked or out["shots_set"], person_change=bool(out["names_line"]))
    return out
