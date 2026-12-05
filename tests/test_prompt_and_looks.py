import re

from tpe_h3 import looks, looks_data as D
from tpe_h3.prompt_inject import description_span, insert, mentions_wide

FL2VA = """For the target video, at 0.00 seconds into the target video, Picture 1 (from Shot 1) is fully referenced.

integrated_multimodal_description: Clean digital cinema. [Shot 1] A woman walks. [Shot 2] At 00:03.000 she turns.

overall_soundscape: Rain.

non_diegetic_music: N/A"""

REF2VA = """subject_definitions: <Subject 1> is Sara.

summary: [reference generation] Sara walks.

retention_analysis: <Subject 1> (appears in [Shot 1]): fully_preserved - face.

detailed_description: Clean digital cinema. [Shot 1] Sara walks.

Reference descriptions:
<Picture 1>: a face

overall_soundscape: Wind.

non_diegetic_music: N/A"""


def test_insert_fl2va_keeps_alignment_and_sections():
    out, where = insert(FL2VA, "mytrigger. Shot on 16mm film", "Faces stay sharp")
    assert out.startswith("For the target video")
    assert "integrated_multimodal_description: mytrigger. Shot on 16mm film. Clean digital cinema. [Shot 1]" in out
    assert "she turns. Faces stay sharp.\n\noverall_soundscape: Rain." in out
    assert out.endswith("non_diegetic_music: N/A")
    assert "integrated_multimodal_description" in where


def test_insert_ref2va_goes_into_detailed_description_only():
    out, _ = insert(REF2VA, "LOOK", "TAIL")
    assert "detailed_description: LOOK. Clean digital cinema. [Shot 1] Sara walks. TAIL.\n\nReference descriptions:" in out
    assert "subject_definitions: <Subject 1> is Sara." in out  # untouched
    assert out.count("LOOK.") == 1


def test_insert_is_idempotent():
    once, _ = insert(FL2VA, "LOOK", "TAIL")
    twice, where = insert(once, "LOOK", "TAIL")
    assert once == twice and where == "nothing new to add"


def test_insert_freeform_and_top():
    out, _ = insert("A neon city. [Shot 1] Rain falls.", "LOOK")
    assert out == "LOOK. A neon city. [Shot 1] Rain falls."
    out, _ = insert("For the target video, at 0.00 seconds, Picture 1 is fully referenced.\n\nA cat sits.", "LOOK")
    assert out.endswith("\n\nLOOK. A cat sits.")
    out, where = insert(FL2VA, "TRIG", position="start")
    assert out.startswith("TRIG.\n\nFor the target video") and where == "top of the prompt"


def test_description_span_none_for_freeform():
    assert description_span("just words") is None


def test_wide_detection():
    assert mentions_wide("[Shot 1] Wide shot of a field")
    assert mentions_wide("an aerial view of the valley")
    assert not mentions_wide("close-up of her eyes")


def test_wes_anderson_moonrise_kingdom():
    r = looks.compose({"style_reference": "in the style of wes anderson moonrise kingdom"})
    assert r["matched"] == ["Wes Anderson", "Moonrise Kingdom"]
    assert "Super 16mm" in r["text"]            # the film's format wins
    assert "mustard yellow" in r["text"]
    assert "symmetrical" in r["text"]           # the director's framing fills in
    for name in ("Wes", "Anderson", "Moonrise", "Kingdom"):
        assert name not in r["text"]


def test_dropdown_overrides_reference():
    r = looks.compose({"style_reference": "Kubrick", "camera_movement": "Handheld - frantic", "strength": "Full"})
    assert "Shakes Strongly" in r["text"] and "relentlessly" not in r["text"]


def test_strength_light_is_short():
    r = looks.compose({"style_preset": "Wes Anderson (director)", "strength": "Light"})
    assert "palette" in r["text"] and "camera" not in r["text"].lower()


def test_edited_look_wins_and_unknown_reported():
    r = looks.compose({"style_reference": "the look of some obscure 1962 Bulgarian film", "edited_look": "MY TEXT"})
    assert r["text"] == "MY TEXT"
    r = looks.compose({"style_reference": "some obscure 1962 Bulgarian film"})
    assert r["unknown"] and "concrete visual terms" in r["forge_block"]


def test_forge_brief_needs_a_style_cue():
    assert looks.compose({}, brief="An underground fight club in a basement")["matched"] == []
    assert looks.compose({}, brief="A boxer trains, shot like Fight Club")["matched"] == ["Fight Club"]
    assert looks.compose({}, brief="A very Lynchian motel at night")["matched"] == ["David Lynch"]


def test_unknown_labels_fall_back_to_auto():
    r = looks.compose({"camera_movement": "Some label from a newer version", "style_preset": "Nope (film)"})
    assert r["text"] == ""


def test_library_has_no_names_or_music_words_in_prompt_text():
    music = re.compile(r"\b(music|musical|score|soundtrack|song|melody|tune|piano|guitar|violin|strings|orchestra|synth|"
                       r"drums?|percussion|beat|beats|jazz|rap|rock|metal|choir|instrumental)\b", re.I)
    texts = [t for opts in D.OPTIONS.values() for _, t in opts]
    texts += [r.get(f) or "" for r in D.REFERENCES for f in D.STYLE_FIELDS + D.CAMERA_FIELDS]
    names = {w for r in D.REFERENCES for w in re.findall(r"[A-Z][a-zé]{3,}", r["name"])} - {
        "Film", "Classic", "Hollywood", "Documentary", "Found", "Luxury", "French", "Nordic", "Western", "Cyberpunk",
        "Giallo", "Barbie", "Hero", "Drive", "Parasite", "Dune", "Space", "Odyssey", "Lighthouse", "Love", "Mood",
        "Life", "Tree", "Translation", "Lost", "Children", "Grand", "Hotel", "Shining", "Express", "Kingdom",
        "Runner", "Blade", "Club", "Fight", "Road", "Fury", "Commercial", "Wave", "Noir", "Dogme", "Midsommar",
        "Oldboy", "Video", "Music", "Horror", "Twilight", "Seven"}
    # a look describes the camera and the image, never the age of the people in it
    young = re.compile(r"\b(child|children|child's|kid|kids|boy|boys|girl|girls|teen|teens|teenage|teenager|"
                       r"young|youthful|minor|baby|infant|toddler|schoolgirl|schoolboy)\b", re.I)
    for t in texts:
        assert not music.search(t), t
        assert not young.search(t), t
        for n in names:
            assert n not in t, (n, t)
    for key, opts in D.OPTIONS.items():
        assert opts[0] == (D.AUTO, ""), key
        for label, text in opts[1:]:
            assert text.endswith("."), (key, label)


def test_expansion_parser():
    raw = "FORMAT: Shot on 16mm.\n**GRADE**: muted greens\nnonsense line\nCAMERA: slow Push In"
    assert looks.parse_expansion(raw) == "Shot on 16mm. muted greens. slow Push In."
