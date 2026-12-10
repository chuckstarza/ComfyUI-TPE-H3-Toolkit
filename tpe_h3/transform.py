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
2. It moves in surges, not a steady sweep: a surge on a breath or a heartbeat, a stall, then the next surge. Every surge costs the body something visible: a flinch, the jaw clenching, the fingers locking rigid, a breath caught and held.
3. The body reacts before the change arrives: just ahead of it, goosebumps rise, the skin flushes, tendons stand out, and the clothes pull tight as the body under them shifts.
4. Old material resists before it gives: the weave stretches, threads pop one by one, a seam strains. Then, in a narrow band, it converts: the cloth loses half its thickness and draws tight to the body. Behind that band there is only the new material, nothing beneath it, and the outline is narrower. Buttons and fastenings sink and the surface closes flush over each. Edges and hems go last.
5. Hair, face and body changes are living tissue (no blood, torn skin or decay unless the idea asks for horror): hair colour rises from the roots outward and the hair lengthens strand by strand; the jaw, cheekbones and shoulders reshape under unbroken skin one feature at a time, with a visible strain and release; skin tone shifts from beneath like a flush; marks and tattoos darken up from under the skin, faint at first. The face changes last, but it finishes before the clip ends.
6. She stays clothed throughout, with no unclothed stage. The change looks the way the idea's world works. Sci-fi: a hairline band of cold cyan light with a fine grid of brighter points. Magic: a thin seam of warm gold light with a few drifting sparks. Otherwise, what the idea describes.
SHOTS
7. Every shot is a new stage: the change is further on than at the end of the shot before, on a part of the body not yet shown in detail. Begin each later shot by saying how far it has got, in this clip's own words: which parts are already changed, exactly as at the end of the previous shot, and which are still as they were.
8. Open on an extreme close-up of the change at its smallest scale. The change must FINISH inside the clip: spread it across the shots so it is complete with at least 1.5 seconds left. The last shot names every part of the finished look in the same words as the second reference's description (hair colour and length, face, build, marks and tattoos, piercings, nails, each garment, footwear), says the change halts there, then holds on her: her pull stops, her shoulders drop, her breathing slows.
9. Nothing appears from nowhere. At the start of every shot, say where each of her hands is and what it rests on or holds. In a close-up only what is already in frame may act; anything that enters is described entering, from a named side of the frame.
10. Exactly one person is in frame. When she becomes someone else, the second reference is never a second person in the scene: it is only what she ends up looking like, and none of it appears until the change produces it on her body; by the end, all of it has.
11. She tries one physical thing twice and it fails in a way you can see (her fingers slide off, her grip slips). Write the face and the body, never emotion words.
SOUND AND WORDING
12. Sound comes a beat before each surge is seen: a creak of stretching fabric, a crackle under the skin, a soft click of cartilage for body changes, her breath catching, plus the world's sound for the change (a rising tone, a static hiss).
13. Where the mode has subject definitions, the old look and the new look are separate subjects. Describe every face there in detail (face shape, eyes, brows, nose, lips, marks and where they are, hair colour, length and parting) and copy each reference's visible details exactly. In a retention analysis the starting person is partially_preserved and the look she ends with is attribute_transfer, never fully_preserved. For the change itself never write: transform, morph, dissolve, fade, blend, melt, flow, spread over, climb, coat, bleed, wash over."""


def enabled() -> bool:
    return os.environ.get("TPE_TRANSFORM_RULES", "").strip().lower() not in ("0", "false", "no", "off")


def is_transformation(*texts: str) -> bool:
    return any(_DETECT.search(t or "") for t in texts)


def forge_block(*texts: str) -> str:
    """The rules for a Forge brief, or "" when the idea is not about a transformation."""
    if not enabled() or not is_transformation(*texts):
        return ""
    return FORGE_BLOCK
