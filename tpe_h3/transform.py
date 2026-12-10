"""Transformation rules for Prompt Forge.

When a Forge idea has a person's clothing, look or material changing on screen, the
Forge hook adds these rules to the brief. Without them the writer reaches for "she
transforms into..." and H3 renders a cross-fade (a wash) or a jump between looks (a
snap). The rules make the writer describe the change as a line moving through the
material, which H3 can actually draw.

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

FORGE_BLOCK = """Transformation rules - this clip shows a person's clothing, look or material changing on screen. Write the change like this:
1. The change is a visible line that travels through the material from ONE named starting point with a cause in the scene (she touches a panel, so it starts at the cuff touching the glass). It never starts everywhere at once and is never a cross-dissolve.
2. Each time the line is shown, write three zones in one sentence: ahead of the line, the old material named with its texture; at the line, a narrow band where it breaks down (the weave closes, the cloth loses half its thickness and draws tight to the body); behind the line, only the new material, with nothing beneath it.
3. Behind the line the outline narrows: the new material replaces the old one and never sits on top of it.
4. Describe at most two areas of the change in detail, on different parts of the body (for example the forearm, then the chest). Say once where every other piece goes: what grows out from a converted edge, and what thins and draws back into the new edges.
5. Buttons, zips and other fastenings sink one by one and the surface closes flush over each. Edges, hems and trims convert last. Name where the change stops and write that it halts there.
6. The person stays clothed throughout, with no unclothed stage. Ahead of the line only the old look shows, behind it only the new one: the two are never worn together.
7. At every cut, say how far the change has got, with this clip's own materials, for example: "her right arm is already black leather to the elbow, exactly as at the end of the previous shot; the rest of her is still in the grey t-shirt."
8. Open on an extreme close-up of the change at its smallest scale (a cuff, a button), never on a wide shot. Give every shot a slight handheld drift.
9. Give the person one physical thing to try twice and fail at, and show how it fails (fingers slide off, knuckles whiten). End on things stopping: the pull stops, the shoulders drop, the breathing slows. Write the face and the body, never emotion words.
10. The line looks the way the idea's world works. Sci-fi: a hairline band of cold cyan light with a fine grid of brighter points. Magic: a thin seam of warm gold light shedding a few drifting sparks. Otherwise, what the idea describes. In the soundscape it has a source too: a tone that rises as the line advances, a dry static hiss at the line, a snap as each section sets, a small tick for each fastening, plus the person's breath.
11. Where the mode has subject definitions, the old look and the new look are separate subjects, and the person's own subject holds only face, skin, hair and build.
12. For the change itself never write: transform, morph, dissolve, fade, blend, melt, flow, spread over, climb, coat, bleed, wash over. Write: converts, sets, sinks, thins, draws up, grows from an edge, advances."""


def enabled() -> bool:
    return os.environ.get("TPE_TRANSFORM_RULES", "").strip().lower() not in ("0", "false", "no", "off")


def is_transformation(*texts: str) -> bool:
    return any(_DETECT.search(t or "") for t in texts)


def forge_block(*texts: str) -> str:
    """The rules for a Forge brief, or "" when the idea is not about a transformation."""
    if not enabled() or not is_transformation(*texts):
        return ""
    return FORGE_BLOCK
