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
    assert len(block) < 3500  # it rides along in every transformation brief, on an 8B model's context
    assert "quietly" not in block.lower()
    for name in ("Picture 1", "<Subject", "===SEGMENT"):  # the Forge's own format rules decide these
        assert name not in block
