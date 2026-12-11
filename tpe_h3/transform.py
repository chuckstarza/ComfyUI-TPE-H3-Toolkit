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
    | \bturn(?:s|ed|ing)?\s+to\s+(?:stone|ice|glass|gold|metal|marble|wax|dust|ash|sand|porcelain|wood|crystal)\b
    | \bpetrif\w*
    | \b(?:sprout|grow)(?:s|ing)?\s+(?:fur|horns?|claws?|wings?|scales|fangs|a\s+tail)\b
    | \bage(?:s|d)?\s+(?:rapidly|decades|years|in\s+seconds)\b
    """,
    re.S,
)

# The rules are built per idea: a core that fits any change, one module for each kind of
# change the idea describes, and the tone the idea asks for. Picking in code keeps the brief
# short and stops a small writer applying clothing rules to a werewolf.

_KINDS = {
    "clothes": re.compile(r"(?i)\b(?:outfit|clothes|clothing|dress|shirt|blouse|jacket|coat|suit|uniform|costume|"
                          r"lingerie|bra|bodysuit|corset|armou?r|gown|skirt|trousers|jeans|leggings|gloves|"
                          r"latex|leather|lace|fabric|garment|cloak|robe)s?\b"),
    "material": re.compile(r"(?i)\b(?:stone|marble|granite|metal|steel|chrome|bronze|iron|glass|crystal|ice|frozen|"
                           r"porcelain|wax|wooden|wood|clay|mannequin|doll|plastic|mercury|liquid metal|statue|"
                           r"petrif\w*|gold(?:en)?\s+statue)\b"),
    "creature": re.compile(r"(?i)\b(?:werewolf|wolf|cat|fox|animal|beast|creature|monster|demon|dragon|lizard|"
                           r"reptile|insect|bird|fur|furry|scales|horns?|claws?|tail|wings?|fangs?|tentacles?|alien|"
                           r"vampire|zombie|mermaid|snake|cyborg|robot|android)s?\b"),
    "age": re.compile(r"(?i)\b(?:older|younger|ages?|aging|ageing|aged|elderly|old (?:woman|man)|wrinkle\w*|"
                      r"de-?ag\w*|grey hair|gray hair)\b"),
    "body": re.compile(r"(?i)\b(?:body|figure|build|face|features|hair|skin|muscles?|taller|shorter|curv\w*|"
                       r"bigger|smaller|thinner|heavier)\b"),
}
_PAIN = re.compile(r"(?i)\b(?:pain\w*|hurts?|hurting|agon\w*|excruciat\w*|scream\w*|scar(?:y|ed|ing)|terrif\w*|"
                   r"horror|horrif\w*|violent\w*|brutal\w*|torment\w*|suffer\w*|visceral)\b")
_GENTLE = re.compile(r"(?i)\b(?:gentle|gently|graceful\w*|beautiful\w*|serene\w*|peaceful\w*|calm\w*|elegant\w*|"
                     r"dream\w*|ethereal\w*|bliss\w*|wonder\w*|tender\w*|euphori\w*|soft\w*)\b")
_GORE = re.compile(r"(?i)\b(?:gore|gory|blood|bloody|bleeding)\b")


def analyse(*texts: str, person_change: bool = False) -> dict:
    """What kind of change the idea describes, and in what tone."""
    text = " ".join(t or "" for t in texts)
    kinds = {k for k, rx in _KINDS.items() if rx.search(text)}
    if person_change:
        kinds |= {"clothes", "body"}
    pain, gentle = bool(_PAIN.search(text)), bool(_GENTLE.search(text))
    tone = "pain" if pain else ("gentle" if gentle else "neutral")
    return {"kinds": kinds, "tone": tone, "gore": bool(_GORE.search(text)), "person_change": person_change}


_CORE_HEAD = ("Transformation rules - this clip shows something changing on screen. Use the parts that fit this "
              "idea, in your own words for this clip; never copy a sentence from these rules, and never repeat one "
              "of your own sentences in a later shot. Call the person what the idea calls them.")

_DECIDE = [
    "Before writing, compare how it starts with how it ends: the start and end descriptions, and the pictures if "
    "you can see them. Change ONLY what differs. Everything that is the same stays exactly as it is all the way "
    "through - if only the clothes differ, the face, hair, eyes and body do not change at all.",
    "Then choose ONE way for this particular change to happen that suits what differs and the idea's world, and "
    "build every shot from it. Make it specific to this change, not a stock transformation, and give it a cause "
    "in the scene.",
]

_CORE_MOVE = [
    "It starts at ONE named point and travels outward from there. Never everywhere at once, never a "
    "cross-dissolve, never a line passing over them like a scan.",
    "At the moving edge write three zones: ahead of it, the old surface named with its texture; at it, a narrow "
    "band where the old gives way; behind it, only the new, with nothing of the old beneath it.",
    "It moves in waves with pauses between them, at a pace that suits the change.",
    "The change looks the way the idea's world works. Sci-fi: a hairline band of cold cyan light with a fine grid "
    "of brighter points. Magic: a thin seam of warm gold light with a few drifting sparks. A curse or dark magic: "
    "a creeping darkness. Otherwise, whatever suits the change and the idea.",
]

_MODULES = {
    "clothes": [
        "Clothes: choose how the old garment becomes the new one and keep to it - for example the fabric re-weaves "
        "itself outward from a seam, a ripple runs down it and leaves the new garment behind, threads unspool and "
        "re-knit into the new shape, or the garment re-cuts itself panel by panel - or another way that fits. "
        "Behind the edge only the new garment shows, with its own cut, colour and fabric exactly as described. "
        "Pieces the new outfit does not have sink away; new pieces (straps, shoes, accessories) grow out from the "
        "nearest changed edge. Edges and hems go last.",
        "The person stays clothed throughout: each part of the new outfit arrives as the old one goes, so no part "
        "of them is ever bare in between. Lace, mesh and other open fabrics are lined and opaque.",
    ],
    "body": [
        "Only where the person themselves differ (hair, face, body): they reshape as living tissue - hair colour "
        "rises from the roots and the hair lengthens strand by strand; features reshape under unbroken skin one at "
        "a time; skin tone shifts from beneath like a flush; marks and tattoos darken up from under the skin. The "
        "face changes last but finishes before the clip ends.",
    ],
    "material": [
        "Turning into a material: from the starting point the new colour and surface (grain, veins, sheen, frost) "
        "creep across the skin, then the give goes out of it - joints lock, fingers set mid-curl, the chest's rise "
        "slows where the material has reached. Hair sets strand by strand. The face goes last, the eyes last of "
        "all. The material makes its own sound: stone grinding, metal ringing, ice cracking, glass chiming.",
    ],
    "creature": [
        "New anatomy grows from beneath at named points and reaches a stated size: fur pushes up through the skin "
        "in a wave; nails darken and lengthen into claws; bones lengthen and the posture changes (the spine curves, "
        "the stance drops, the shoulders broaden); ears, horns, a tail or wings grow from a named point to a named "
        "length. The face goes last, the eyes last of all.",
    ],
    "age": [
        "Age travels from the starting point: the hands first (veins rise and the skin thins, or fills and smooths "
        "if they grow younger), then the hair (grey rising from the roots, or colour returning), then the posture, "
        "then the face, one line at a time, the eyes last.",
    ],
}

_TONES = {
    "pain": {
        "body": "The idea asks for pain: make it physical and specific to this change, and different in every shot - "
                "for example a hand clamped where the change is, a stagger, knees giving, catching themselves on "
                "something in the scene, sweat, shaking, a breath held through a wave. Where the body itself changes, "
                "the strain shows under the skin.",
        "sound": "Their pain is heard (sharp breaths, cries, groans) - no words.",
        "end": "then the strain leaves them: their breathing slows and their hands fall still",
        "camera": "The camera is handheld and reacts to them.",
    },
    "gentle": {
        "body": "The idea asks for something gentle: each wave is a lift through the body - breath drawn in, fingers "
                "spreading, a slow turn - and they watch it happen on their own hands. Vary it from shot to shot.",
        "sound": "Their breath is heard: soft intakes, a long exhale - no words.",
        "end": "then stillness: a slow exhale, and they look down at themselves",
        "camera": "The camera drifts slowly around them, settling when they settle.",
    },
    "neutral": {
        "body": "Their reactions fit the size of the change and are different in every shot. A change of clothes gets "
                "small ones - they look down, lift an arm to watch the fabric pass, turn to see their back, smooth "
                "the new cloth; a change to the body gets bigger ones. They are never frozen in place.",
        "sound": "Their breath is heard where it matters - no words.",
        "end": "then they take in the finished change: a breath, a look down at themselves",
        "camera": "The camera moves with them, handheld.",
    },
}


def build_rules(info: dict) -> str:
    tone = _TONES[info["tone"]]
    gore = "" if info["gore"] else " No blood, torn skin or decay."
    kinds = info["kinds"]
    lines = [_CORE_HEAD, "DECIDE FIRST"] + _DECIDE + ["HOW THE CHANGE MOVES"] + _CORE_MOVE
    lines.append(tone["body"] + gore)
    for kind in ("clothes", "body", "material", "creature", "age"):
        if kind in kinds:
            lines += _MODULES[kind]
    lines += [
        "WHAT IS IN FRAME",
        "Describe people and things only as the references and their descriptions state them. Add no garment, "
        "part of a garment, colour, feature or accessory they do not have.",
        "Exactly one person is in frame. The second reference is only what they end up looking like, never a "
        "second person in the scene; none of it appears until the change produces it, and by the end all of it has.",
        "Nothing appears from nowhere: at the start of every shot, say where their hands are and what they touch.",
        "SHOTS",
        "Only the first shot is a close-up: the change starting. Every later shot is medium or wider, and at least "
        "one shows the full body. " + tone["camera"],
        "Space the cuts evenly. Every shot is a further stage; begin each later shot by saying which parts are "
        "already changed, exactly as at the end of the previous shot, and which are still as they were.",
        "The change must FINISH inside the clip, with at least 1.5 seconds left. The last shot names every part "
        "of the finished look in the same words as the second reference's description or the idea, says the "
        "change halts there, " + tone["end"] + ".",
        "SOUND AND WORDING",
        "Sound comes a beat before each wave is seen, and suits what is changing (fabric, skin, the world's own "
        "sound for the change). " + tone["sound"],
        "Where the mode has subject definitions, the old look and the new look are separate subjects; describe "
        "every face there in detail (face shape, eyes, brows, nose, lips, marks and where they are, hair colour, "
        "length and parting). In a retention analysis the starting person is partially_preserved and the look "
        "they end with is attribute_transfer. For the change itself never write: transform, morph, dissolve, "
        "fade, blend, melt, flow, spread over, climb, coat, bleed, wash over.",
    ]
    out, n = [], 0
    for line in lines:
        if line.isupper() or line == _CORE_HEAD:
            out.append(line)
        else:
            n += 1
            out.append(f"{n}. {line}")
    return "\n".join(out)


# The full set, every module on, for reference and tests.
FORGE_BLOCK = build_rules({"kinds": set(_MODULES), "tone": "pain", "gore": False, "person_change": True})


def enabled() -> bool:
    return os.environ.get("TPE_TRANSFORM_RULES", "").strip().lower() not in ("0", "false", "no", "off")


def is_transformation(*texts: str) -> bool:
    return any(_DETECT.search(t or "") for t in texts)


def forge_block(*texts: str, person_change: bool = False, info: dict | None = None) -> str:
    """The rules for a Forge brief, built for this idea, or "" when it is not about a transformation."""
    if not enabled() or not is_transformation(*texts):
        return ""
    return build_rules(info or analyse(*texts, person_change=person_change))


# ── Labelled pictures (Forge's REF2VA easy mode) ────────────────────────────────
# In easy mode the Forge writes subject definitions and retention lines itself,
# from what is typed in each picture's note boxes. A name typed there ("sara")
# ends up as "keep: sara", which gives H3 nothing to carry over. For a change
# from one character into another, these notes say what each picture is for.

START_NOTE = ("how they look at the start of the clip; whatever the end picture shows differently is "
              "replaced by the end")
END_NOTE = ("how they look at the end: everything that differs from the start picture, exactly as shown "
            "(clothes, shoes and accessories, and the face, hair and body only where those differ, with "
            "lined, opaque fabric where it is lace or mesh); not the background or the pose")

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
    out["names_line"] = (f"Who is who: {who(start)} - how they look at the start. {who(end)} - "
                         f"how they look at the end, not a second person in the scene.")
    out["start"], out["end"] = start, end
    return out


# ── What differs between the start and the end ──────────────────────────────────
# The Cast cards are the model's own reading of each picture ("An adult woman with
# long auburn hair ..., wearing a beige satin blouse ..."). Comparing the part before
# "wearing" with the part after tells an outfit change from a change of person, so a
# dress change is no longer written as a body, hair and face change.

_WEARING = re.compile(r"(?i)\b(?:wearing|wears|dressed in|in a|in an)\b")
_COMMON = set("""a an the and with her his their she he they is are of in on at to as by from has have
adult woman man person character who shown picture pictures look looks looking reference""".split())


def _card_parts(card: str) -> tuple[str, str] | None:
    text = re.sub(r"(?i)\bkept:[^.]*\.?", "", str(card or "")).strip()
    text = re.split(r"(?<=[.!?])\s+(?=(?:She|He|They) (?:is|are) the )", text)[0]  # drop the echo sentence
    m = _WEARING.search(text)
    if not m:
        return None
    return text[:m.start()].strip(" ,.;"), text[m.end():].strip(" ,.;")


def _overlap(a: str, b: str) -> float:
    wa = {w for w in re.findall(r"[a-z]{3,}", a.lower()) if w not in _COMMON}
    wb = {w for w in re.findall(r"[a-z]{3,}", b.lower()) if w not in _COMMON}
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def compare_cards(start_card: str, end_card: str) -> dict | None:
    """{"same_person", "outfit_changes", "start_outfit", "end_outfit", "start_look", "end_look"} or None."""
    a, b = _card_parts(start_card), _card_parts(end_card)
    if not a or not b:
        return None
    return {"same_person": _overlap(a[0], b[0]) >= 0.5, "outfit_changes": _overlap(a[1], b[1]) < 0.6,
            "start_look": a[0], "end_look": b[0], "start_outfit": a[1], "end_outfit": b[1]}


def difference_line(diff: dict | None) -> str:
    if not diff:
        return ("What differs: compare the two characters' descriptions and change only what differs; anything "
                "they share stays exactly as it is.")
    if diff["same_person"]:
        if diff["outfit_changes"]:
            return (f"What differs: only the outfit - from {diff['start_outfit']} to {diff['end_outfit']}. It is the "
                    f"same person in both pictures: their face, hair, eyes and body stay exactly as they are and do "
                    f"not change at all.")
        return "What differs: look closely at both descriptions - the person and outfit match, so change only the details that differ."
    line = f"What differs: the person themselves - from {diff['start_look']} to {diff['end_look']}"
    if diff["outfit_changes"]:
        line += f"; and the outfit - from {diff['start_outfit']} to {diff['end_outfit']}"
    return line + "."



# ── Stage plan: what each shot reaches ─────────────────────────────────────────
# Small writers given rules alone wrote shot after shot of "starting to change"
# and never finished. A plan with a target per shot, at set times, fixes that.

_STAGES = {
    "person": ["the outfit starts converting at the starting point", "the rest of the outfit converts",
               "the build reshapes", "the hair changes colour from the roots and lengthens",
               "the face changes, feature by feature"],
    "creature": ["the nearest limb changes, claws or fur first", "the back and spine change and the posture shifts",
                 "the legs and stance change", "the new parts grow out to their full size",
                 "the face changes, the eyes last"],
    "material": ["the material spreads across the nearest limb", "it spreads across the torso",
                 "the other limbs set", "the hair sets strand by strand", "the face turns last, the eyes last of all"],
    "age": ["the hands change first", "the hair changes from the roots", "the body and posture change",
            "the neck and jaw change", "the face changes last, line by line"],
    "clothes": ["the area around the starting point converts", "the change converts across the torso",
                "it converts down the arms", "it converts down the legs",
                "the edges, hems and fastenings convert last"],
    "body": ["the area around the starting point changes", "the torso changes", "the arms and legs change",
             "the hair changes", "the face changes last"],
    "differences": ["the first thing that differs starts changing at the starting point",
                    "the change crosses the largest areas that differ", "the remaining areas that differ change",
                    "the smaller details that differ change", "the last differences finish"],
}


def plan_kind(info: dict) -> str:
    if info.get("unknown"):
        return "differences"
    if info.get("person_change"):
        return "person"
    for kind in ("creature", "material", "age", "clothes", "body"):
        if kind in info["kinds"]:
            return kind
    return "differences"


def _chunks(items: list[str], n: int) -> list[list[str]]:
    """The last stage gets the last shot to itself; the rest spread over the others, earlier shots first."""
    if n <= 1:
        return [items]
    head, last = items[:-1], items[-1]
    size, extra = divmod(len(head), n - 1)
    out, at = [], 0
    for i in range(n - 1):
        take = size + (1 if i < extra else 0)
        out.append(head[at:at + take] or [head[-1]])
        at += take
    return out + [[last]]


def pick_shots(duration) -> int:
    """Shots for a transformation when the Shots setting is Auto."""
    try:
        return 4 if float(duration) > 12 else 3
    except (TypeError, ValueError):
        return 3


def _stamp(seconds: float) -> str:
    seconds = round(seconds * 2) / 2  # half-second steps
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


def stage_plan(duration, shots, info: dict) -> str:
    """One target per shot, at evenly spaced times, ending with the change complete."""
    try:
        n = max(1, min(5, int(shots)))
    except (TypeError, ValueError):
        n = 3
    try:
        total = float(duration)
    except (TypeError, ValueError):
        total = 0.0
    kind = plan_kind(info)
    end_look = ("they are completely the look they end with, every part of it named as its description gives it"
                if kind == "person" else "every part of the finished look is named as its description gives it")
    lines = ["Stage plan - follow it exactly. Each shot reaches its own target, and no two shots describe "
             "the same stage:"]
    groups = _chunks(_STAGES[kind], n)
    for i, group in enumerate(groups):
        when = ("from the start" if i == 0 else f"at {_stamp(total * i / n)}") if total > 0 else \
            ("first" if i == 0 else "next")
        what = ", then ".join(group)
        if i == 0:
            what = "the change starts at the starting point; " + what
        line = f"[Shot {i + 1}] {when}: {what}"
        if i == n - 1:
            finish = f"by {_stamp(max(total - 1.5, total * (n - 1) / n + 0.5))}" if total > 0 else "before the end"
            line += f"; {finish} it is complete - {end_look} - and the change halts; " + _TONES[info["tone"]]["end"]
        else:
            line += "; by the end of this shot that is finished"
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


def prepare_forge(brief: str, references, duration, shots, shot_briefs=None, cast=None) -> dict:
    """Everything the Forge hook adds for a transformation: the rules built for this idea, the picture
    notes, who is who, what differs between the start and the end, the Shots count when it was left
    on Auto, and the stage plan."""
    out = prepare_references(brief, references)
    texts = [brief] + [str(x) for x in (shot_briefs or []) if isinstance(x, str)]
    info = analyse(*texts)
    diff = None
    if out["names_line"]:
        cards = cast if isinstance(cast, dict) else {}
        diff = compare_cards(cards.get(str(out["start"]), ""), cards.get(str(out["end"]), ""))
        if diff is None:  # no readable cards: let the writer compare, and keep every option open
            info["kinds"] |= {"clothes", "body"}
            info["unknown"] = True
        else:
            if diff["outfit_changes"]:
                info["kinds"].add("clothes")
            if not diff["same_person"]:
                info["kinds"].add("body")
                info["person_change"] = True
            else:
                info["kinds"].discard("body")
        out["difference_line"] = difference_line(diff)
    else:
        out["difference_line"] = ""
    out["transform_block"] = forge_block(*texts, info=info)
    picked = _picked_shots(shots)
    out["shots_set"] = None if picked else pick_shots(duration)
    out["stage_plan"] = stage_plan(duration, picked or out["shots_set"], info)
    out["change"] = {"kinds": sorted(info["kinds"]), "tone": info["tone"], "plan": plan_kind(info),
                     "same_person": None if diff is None else diff["same_person"]}
    return out
