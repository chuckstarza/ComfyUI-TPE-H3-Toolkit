"""Node-level tests that need ComfyUI importable (set COMFYUI_DIR)."""

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("comfy.nested_tensor")

import comfy.nested_tensor  # noqa: E402

from tpe_h3 import face, nodes as tnodes, triggers  # noqa: E402

FL2VA = ("integrated_multimodal_description: Clean digital cinema. [Shot 1] Wide shot: a woman walks across a "
         "field.\n\noverall_soundscape: Wind.\n\nnon_diegetic_music: N/A")


def _guide(mode="I2VA", **extra):
    g = {"version": 2, "mode": mode, "prompt": FL2VA, "resolved_prompt": FL2VA, "width": 480, "height": 864,
         "length": 22, "ref_image_size": "match", "first_frame": None, "last_frame": None, "ref_images": {},
         "ref_videos": {}, "ref_video_audios": {}, "ref_audios": {}, "prompt_payload": {"full_prompt": FL2VA}}
    g.update(extra)
    return g


def test_finisher_adds_triggers_look_and_face_line(monkeypatch):
    monkeypatch.setattr(triggers, "words_for", lambda lora, allow_lookup=True: (["sk8rgirl", "rim light"], "test"))
    prompt = {"9": {"class_type": "Power Lora Loader (rgthree)",
                    "inputs": {"lora_1": {"on": True, "lora": "minimax h3/a.safetensors", "strength": 1}}}}
    guide = _guide()
    out = tnodes.TPE_H3PromptFinisher().run(
        guide, True, 3, tnodes.POS_DESC, tnodes.FACE_AUTO, False, look_text="Shot on 16mm film.", prompt=prompt)
    g, final, report = out["result"]
    assert guide["resolved_prompt"] == FL2VA  # the Director's guide is not mutated
    assert final.startswith("integrated_multimodal_description: sk8rgirl, rim light. Shot on 16mm film. Clean")
    assert "Faces stay clearly resolved" in final and final.endswith("non_diegetic_music: N/A")
    assert g["resolved_prompt"] == final == g["prompt_payload"]["full_prompt"]
    assert "a.safetensors" in report


def test_finisher_continuation_plain(monkeypatch):
    guide = _guide(continuity={"version": 3, "source_kind": "checkpoint", "source_id": "abc",
                               "continuation_prompt": "She keeps walking."})
    out = tnodes.TPE_H3PromptFinisher().run(guide, False, 3, tnodes.POS_DESC, tnodes.FACE_OFF, False,
                                            look_text="LOOK.", prompt={})
    g = out["result"][0]
    assert g["continuity"]["continuation_prompt"] == "LOOK. She keeps walking."
    assert guide["continuity"]["continuation_prompt"] == "She keeps walking."


class FakeClip:
    def __init__(self):
        self.texts = []
        self.refs = None

    def tokenize(self, text, images=None, minimax_ref_items=None, **kw):
        self.texts.append(text)
        self.refs = minimax_ref_items
        return {"t": text}

    def encode_from_tokens_scheduled(self, tokens):
        return [[torch.zeros(1, 4, 8), {}]]


class FakeVAE:
    def encode(self, images):
        from comfy_extras.nodes_minimax_h3 import video_latent_t
        b, h, w = images.shape[0], images.shape[1], images.shape[2]
        return torch.ones(1, 24, video_latent_t(b) if b > 1 else 1, h // 16, w // 16)

    def decode(self, latent):
        t = latent.shape[2]
        frames = (t - 2) // 5 * 17 + 5
        return torch.full((1, frames, latent.shape[3] * 16, latent.shape[4] * 16, 3), 0.25)


def _fakes(calls, fail_stitch=False, no_face=False):
    class Tracker:
        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {"detector": (["bbox/face_yolov8m.pt", "segm/person.pt"],)}}

        def run(self, **kw):
            calls["tracker"] = kw
            if no_face:
                raise ValueError("No face detected in any frame.")
            k, side = kw["images"].shape[0], kw["canvas_width"]
            tf = {"boxes": [[0, 0, 40, 40]] * k, "detected": [True] * k, "canvas": (side, side)}
            return (torch.zeros(k, side, side, 3), tf, torch.zeros(1, 8, 8, 3), "ok", side, side, k)

    class PerFrame:
        def run(self, **kw):
            calls["per_frame"] = kw
            return (kw["av_latent"], "rep", kw["model"])

    class Stitch:
        def run(self, **kw):
            calls["stitch"] = kw
            if fail_stitch:
                raise RuntimeError("boom")
            return (kw["base_images"] * 0 + 0.5,)

    return {"H3FaceTrackCrop": Tracker, "H3PerFrameDenoise": PerFrame, "H3FaceStitch": Stitch}


@pytest.fixture()
def patched(monkeypatch):
    import comfy_extras.nodes_custom_sampler as cs

    calls = {}
    monkeypatch.setattr(cs.BasicScheduler, "execute", classmethod(lambda c, m, s, st, d: (torch.tensor([1.0, 0.0]),)))
    monkeypatch.setattr(cs.BasicGuider, "execute", classmethod(lambda c, m, cond: ("guider",)))

    def sample(c, noise, guider, sampler, sigmas, latent):
        calls["latent"] = latent
        return (latent, latent)

    monkeypatch.setattr(cs.SamplerCustomAdvanced, "execute", classmethod(sample))
    return calls


def _params(**kw):
    p = dict(enabled=True, denoise=0.4, steps=4, scheduler="simple", canvas="Auto (up to 768)", follow="Largest face",
             crop_factor=2.5, detector="face_yolov8m.pt", confidence=0.35, cut_detection=True, use_refs=True,
             large_face_strength=0.35, small_face_px=30, large_face_px=120, feather=24, colour_match=1.0, blend=1.0,
             hint=face.FACE_HINT, prompt_override="")
    p.update(kw)
    return p


def test_face_refine_ref2va_with_lipsync(monkeypatch, patched):
    fakes = _fakes(patched)
    monkeypatch.setattr(face, "node_class", lambda name: fakes.get(name))
    images = torch.rand(22, 864, 480, 3)
    audio = torch.full((1, 32, 2, 37), 0.7)
    src = {"samples": comfy.nested_tensor.NestedTensor((torch.zeros(1, 24, 7, 54, 30), audio))}
    ref = torch.rand(1, 1024, 768, 3)
    clip, vae = FakeClip(), FakeVAE()
    guide = _guide("REF2VA", ref_images={"ref_image_1": ref})
    out, preview, report = face.refine(images, guide, "model", clip, vae, "noise", "sampler", _params(),
                                       audio_vae=object(), source_latent=src)
    assert torch.allclose(out, torch.full_like(out, 0.5)), report
    assert "soundtrack locked" in report and "1 reference picture" in report
    side = patched["tracker"]["canvas_width"]
    assert side == 640 and patched["tracker"]["detector"] == "bbox/face_yolov8m.pt"
    assert patched["tracker"]["cut_detection"].startswith("auto")
    lat = patched["latent"]
    video, aud = lat["samples"].unbind()
    vmask, amask = lat["noise_mask"].unbind()
    assert video.shape[-2:] == (side // 16, side // 16)
    assert torch.allclose(aud, torch.full_like(aud, 0.7)[..., :aud.shape[-1]])
    assert float(amask.max()) == 0.0 and float(vmask.min()) == 1.0
    assert "face-centred crop" in clip.texts[-1] and "wet catchlights" in clip.texts[-1]
    assert any(item.get("type") == "image" for item in clip.refs)


def test_face_refine_skips_and_never_raises(monkeypatch, patched):
    images = torch.rand(22, 256, 256, 3)
    guide = _guide()
    for fakes, expect in ((_fakes(patched, no_face=True), "No usable face"),
                          (_fakes(patched, fail_stitch=True), "original frames kept"),
                          ({}, "not installed")):
        monkeypatch.setattr(face, "node_class", lambda name, f=fakes: f.get(name))
        out, _, report = face.refine(images, guide, "m", FakeClip(), FakeVAE(), "n", "s", _params())
        assert out is images and expect in report, report
    out, _, report = face.refine(images, guide, "m", FakeClip(), FakeVAE(), "n", "s", _params(enabled=False))
    assert out is images and "off" in report


def test_canvas_size():
    assert face.canvas_size("Auto (up to 768)", 480, 864) == 640
    assert face.canvas_size("Auto (up to 768)", 768, 1376) == 768
    assert face.canvas_size("Auto (up to 768)", 320, 320) == 512
    assert face.canvas_size("512", 768, 1376) == 512
