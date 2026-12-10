from tpe_h3 import looks, transform


TRANSFORMATIONS = [
    "Her white shirt gradually transforms into a glossy pink bodysuit",
    "A sci-fi transformation in a lab corridor",
    "his business suit turns into plate armour",
    "the dress morphs as she spins",
    "Her outfit changes while she walks down the corridor",
    "magic changes her clothes",
    "she shapeshifts into a wolf",
    "Look A to Look B, the change starts at her wrist",
]

ORDINARY = [
    "A woman in a white shirt walks into a bar",
    "The camera pans as she turns to face the door",
    "[Shot 2] At 00:03.000, the shot changes to a close-up of her hands",
    "The lights change colour from red to blue",
    "She looks at the camera and smiles",
    "",
]


def test_detects_transformations():
    for text in TRANSFORMATIONS:
        assert transform.is_transformation(text), text


def test_ignores_ordinary_ideas():
    for text in ORDINARY:
        assert not transform.is_transformation(text), text


def test_compose_adds_rules_only_for_transformations():
    assert looks.compose({}, brief="Her jacket turns into chainmail")["transform_block"] == transform.FORGE_BLOCK
    assert looks.compose({}, brief="A boxer trains in a basement")["transform_block"] == ""
    assert looks.compose({"style_preset": "Wes Anderson (director)"})["transform_block"] == ""


def test_shot_boxes_are_scanned_too():
    r = looks.compose({}, brief="A woman stands in a lab", shot_briefs=["", "her coat converts into armour"])
    assert r["transform_block"] == transform.FORGE_BLOCK


def test_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("TPE_TRANSFORM_RULES", "0")
    assert looks.compose({}, brief="Her jacket turns into chainmail")["transform_block"] == ""


def test_block_is_compact_and_clean():
    block = transform.FORGE_BLOCK
    assert len(block) < 5600  # it rides along in every transformation brief, on an 8B model's context
    assert "quietly" not in block.lower()
    for name in ("Picture 1", "<Subject", "===SEGMENT"):  # the Forge's own format rules decide these
        assert name not in block


def test_block_covers_the_failures_seen_in_use():
    block = transform.FORGE_BLOCK
    assert "surges" in block                      # a line passing over her read as a scan, not a change
    assert "Nothing appears from nowhere" in block  # hands appearing out of thin air
    assert "Exactly one person is in frame" in block  # the second reference rendered as a second woman
    assert "never repeat one of your own sentences" in block  # the 8B looped the same shot


def test_block_makes_the_change_finish_and_match_the_reference():
    block = transform.FORGE_BLOCK
    assert "must FINISH inside the clip" in block  # it stopped at her waist
    assert "attribute_transfer" in block           # the end look was marked partially_preserved
    assert "same words as the second reference" in block


SARA = {"kind": "image", "easy_role": "character-1", "keep": "sara"}
JAS = {"kind": "image", "easy_role": "character-2", "instructions": "jas"}
IDEA = "Sara is feeling unwell, she starts to transform into Jaz. It's painful and scary for her"


def test_name_only_notes_become_start_and_end_notes():
    r = transform.prepare_references(IDEA, [SARA, JAS])
    assert r["notes"][0] == {"keep": transform.START_NOTE, "instructions": ""}
    assert r["notes"][1] == {"keep": transform.END_NOTE, "instructions": ""}
    # the idea's own spelling, and "Character N" so the Forge turns it into the subject tag
    assert "Sara is Character 1" in r["names_line"] and "Jaz is Character 2" in r["names_line"]


def test_the_end_is_whoever_comes_after_into():
    r = transform.prepare_references("Jaz slowly turns into Sara", [SARA, JAS])
    assert r["notes"][0]["keep"] == transform.END_NOTE
    assert r["notes"][1]["keep"] == transform.START_NOTE


def test_real_notes_are_left_alone():
    own = {"kind": "image", "easy_role": "character-2", "keep": "her blonde hair and the lace set"}
    r = transform.prepare_references(IDEA, [SARA, own])
    assert 1 not in r["notes"] and 0 in r["notes"]


def test_without_names_the_higher_number_is_the_end():
    r = transform.prepare_references("she transforms", [{"kind": "image", "easy_role": "character-1"},
                                                          {"kind": "image", "easy_role": "character-2"}])
    assert r["notes"][1]["keep"] == transform.END_NOTE
    assert "Character 1 - how she looks at the start" in r["names_line"]


def test_only_two_character_changes_are_touched():
    one = transform.prepare_references(IDEA, [SARA, {"kind": "image", "easy_role": "place"}])
    assert one == {"notes": {}, "names_line": ""}
    assert transform.prepare_references(IDEA, None) == {"notes": {}, "names_line": ""}


def test_rules_cover_invention_pacing_and_opaque_lace():
    block = transform.FORGE_BLOCK
    assert "Add no garment, part of a garment" in block
    assert "no shot longer than about a third of the clip" in block
    assert "lined and opaque" in block


def test_rules_ask_for_movement_wider_shots_and_real_pain():
    block = transform.FORGE_BLOCK
    assert "Only the first shot is a close-up" in block  # it was nearly all close-ups
    assert "She is never standing still" in block       # she stood like a statue
    assert "It is real and it hurts" in block
    assert "no words" in block                          # pain sounds, not gibberish speech


# A real Forge draft (Dec 2026): shots 3-6 are copies and the change never finishes.
LOOPED = """detailed_description: Handheld.

[Shot 1] The shot begins from <Subject 1>. The woman stands facing forward, hands at her sides, fingers slightly curled. She blinks once, then the change hits: her body jerks forward as if struck, her knees buckle, and she catches herself on the floor. A sharp crack echoes as her spine shifts. Her black dress pulls taut at the shoulders, the beaded collar stretching, and the fabric begins to thin along her left shoulder — the first point of conversion. The camera jolts with her stumble, handheld and close, framing her chest-up as her face begins to reshape. Her eyes widen slightly, her jawline tightens, and the platinum blonde hair at her temples starts to rise from the roots.

[Shot 2] At 00:05.000, the camera cuts to a medium shot as she staggers back up, her hands gripping her sides. The dress has converted to a narrow band across her torso — the fabric is now thinner, and the beaded collar is pulling tight. Her shoulders have reshaped, her collarbones more defined, and her jawline is starting to reshape under unbroken skin. Her hair lengthens strand by strand, and her eyes are still light blue. She gasps, a sharp cry cutting through the air. The camera pulls back slightly to show her full body, her dress clinging as the transformation continues. The choker is not yet visible, but her neck is elongating.

[Shot 3] At 00:09.000, the camera cuts to a medium-wide shot as she doubles over again, her hands pushing against her hips. The dress has converted fully to a narrow band across her torso, and the beaded collar is now gone. Her shoulders have reshaped, her collarbones more defined, and her jawline is starting to reshape under unbroken skin. Her hair lengthens strand by strand, and her eyes are still light blue. She gasps, a sharp cry cutting through the air. The camera pulls back slightly to show her full body, her dress clinging as the transformation continues. The choker is not yet visible, but her neck is elongating.

[Shot 4] At 00:13.000, the camera cuts to a medium shot as she staggers back up, her hands gripping her sides. The dress has converted to a narrow band across her torso — the fabric is now thinner, and the beaded collar is pulling tight. Her shoulders have reshaped, her collarbones more defined, and her jawline is starting to reshape under unbroken skin. Her hair lengthens strand by strand, and her eyes are still light blue. She gasps, a sharp cry cutting through the air. The camera pulls back slightly to show her full body, her dress clinging as the transformation continues. The choker is not yet visible, but her neck is elongating.

[Shot 5] At 00:17.000, the camera cuts to a medium shot as she staggers back up, her hands gripping her sides. The dress has converted to a narrow band across her torso — the fabric is now thinner, and the beaded collar is pulling tight. Her shoulders have reshaped, her collarbones more defined, and her jawline is starting to reshape under unbroken skin. Her hair lengthens strand by strand, and her eyes are still light blue. She gasps, a sharp cry cutting through the air. The camera pulls back slightly to show her full body, her dress clinging as the transformation continues. The choker is not yet visible, but her neck is elongating.

[Shot 6] At 00:18.500, the camera cuts to a medium shot as she staggers back up, her hands gripping her sides. The dress has converted to a narrow band across her torso — the fabric is now thinner, and the beaded collar is pulling tight. Her shoulders have reshaped, her collarbones more defined, and her jawline is starting to reshape under unbroken skin. Her hair lengthens strand by strand, and her eyes are still light blue. She gasps, a sharp cry cutting through the air. The camera pulls back slightly to show her full body, her dress clinging as the transformation continues. The choker is not yet visible, but her neck is elongating.

overall_soundscape: A sharp cry."""

FINISHED = """detailed_description: Handheld.
[Shot 1] An extreme close-up on her cuff as the first surge hits and the weave strains.
[Shot 2] At 00:03.500, a medium shot: her torso converts while she doubles over against the wall.
[Shot 3] At 00:06.500, a medium-wide shot: her face reshapes; the change is complete and halts there.
overall_soundscape: A crack."""


def test_check_flags_a_looped_unfinished_draft():
    warnings = transform.check_prompt(LOOPED)
    assert any("repeated itself" in w and "3" in w for w in warnings)
    assert any("never finishes" in w for w in warnings)


def test_check_passes_a_good_draft():
    assert transform.check_prompt(FINISHED) == []
    assert transform.check_prompt("no shots here") == []


def test_stage_plan_has_one_target_per_shot_and_finishes_early():
    plan = transform.stage_plan(20, 4, person_change=True)
    assert plan.count("[Shot ") == 4
    assert "at 00:05.000" in plan and "at 00:15.000" in plan
    assert "by 00:18.500 it is complete" in plan
    clothes = transform.stage_plan(10, 3, person_change=False)
    assert "by 00:08.500 it is complete" in clothes and "face" not in clothes


def test_auto_shots_get_a_fixed_count():
    prep = transform.prepare_forge("Sara transforms into Jaz", [SARA, JAS], 20, "Auto")
    assert prep["shots_set"] == 4 and prep["stage_plan"].count("[Shot ") == 4
    picked = transform.prepare_forge("Sara transforms into Jaz", [SARA, JAS], 10, 3)
    assert picked["shots_set"] is None and picked["stage_plan"].count("[Shot ") == 3
