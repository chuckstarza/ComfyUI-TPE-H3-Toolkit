"""Integration check of the face pass against the REAL ComfyUI-H3-FaceRefine tracker, per-frame
denoise and stitch code.

What is real: the H3-FaceRefine tracking, crop, per-frame mask and stitch-back code, ComfyUI's native
H3 conditioning node, and this toolkit's glue.
What is stubbed, and why: the H3 diffusion model, VAE and text encoder (tens of GB, need a GPU) and the
sampler call. So this proves the wiring and tensor shapes, not image quality.

Needs: COMFYUI_DIR, the H3-FaceRefine pack at $COMFYUI_DIR/custom_nodes/ComfyUI-H3-FaceRefine, and a
YOLO detector named in TPE_TEST_DETECTOR inside models/ultralytics/bbox. Any YOLO detection model
exercises the plumbing (a generic person detector simply boxes the whole person instead of the face).
Skipped when any of these is missing.
"""

import importlib.util
import os
import sys

import pytest

torch = pytest.importorskip("torch")
COMFY = os.environ.get("COMFYUI_DIR", "")
PACK = os.path.join(COMFY, "custom_nodes", "ComfyUI-H3-FaceRefine")
DETECTOR = os.environ.get("TPE_TEST_DETECTOR", "")
pytestmark = pytest.mark.skipif(
    not (COMFY and os.path.isdir(PACK) and DETECTOR
         and os.path.exists(os.path.join(COMFY, "models", "ultralytics", "bbox", DETECTOR))),
    reason="needs COMFYUI_DIR, ComfyUI-H3-FaceRefine and TPE_TEST_DETECTOR")


def _load_pack():
    import folder_paths

    folder_paths.add_model_folder_path("ultralytics_bbox", os.path.join(COMFY, "models", "ultralytics", "bbox"))
    folder_paths.add_model_folder_path("ultralytics", os.path.join(COMFY, "models", "ultralytics"))
    spec = importlib.util.spec_from_file_location("h3facerefine_under_test", os.path.join(PACK, "__init__.py"),
                                                  submodule_search_locations=[PACK])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["h3facerefine_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod.NODE_CLASS_MAPPINGS


def _person_clip(frames=39):
    data = pytest.importorskip("skimage.data")
    photo = torch.from_numpy(data.astronaut()).float() / 255.0
    small = torch.nn.functional.interpolate(photo.permute(2, 0, 1)[None], size=(220, 220), mode="bilinear")[0]
    small = small.permute(1, 2, 0)
    out = []
    for i in range(frames):
        canvas = torch.full((864, 480, 3), 0.15)
        x = 120 + i * 2
        canvas[380:600, x:x + 220] = small
        out.append(canvas)
    return torch.stack(out)


class StubClip:
    def tokenize(self, text, images=None, minimax_ref_items=None, **kw):
        self.text = text
        return {}

    def encode_from_tokens_scheduled(self, tokens):
        return [[torch.zeros(1, 4, 8), {}]]


class StubVAE:
    def encode(self, images):
        from comfy_extras.nodes_minimax_h3 import video_latent_t
        b, h, w = images.shape[:3]
        return torch.zeros(1, 24, video_latent_t(b) if b > 1 else 1, h // 16, w // 16)

    def decode(self, latent):
        t = latent.shape[2]
        frames = (t - 2) // 5 * 17 + 5
        return torch.full((1, frames, latent.shape[3] * 16, latent.shape[4] * 16, 3), 0.9)


class StubModel:
    def clone(self):
        return self

    def add_object_patch(self, *a):
        pass


def test_real_tracker_mask_and_stitch(monkeypatch):
    import comfy.nested_tensor
    import comfy_extras.nodes_custom_sampler as cs
    from tpe_h3 import face

    mappings = _load_pack()
    monkeypatch.setattr(face, "node_class", lambda name: mappings.get(name))
    seen = {}
    monkeypatch.setattr(cs.BasicScheduler, "execute", classmethod(lambda c, m, s, st, d: (torch.tensor([1.0, 0.0]),)))
    monkeypatch.setattr(cs.BasicGuider, "execute", classmethod(lambda c, m, cond: ("guider",)))

    def sample(c, noise, guider, sampler, sigmas, latent):
        seen["latent"] = latent
        return (latent, latent)

    monkeypatch.setattr(cs.SamplerCustomAdvanced, "execute", classmethod(sample))

    images = _person_clip()
    guide = {"mode": "I2VA", "ref_images": {},
             "resolved_prompt": "integrated_multimodal_description: [Shot 1] Wide shot of a person.\n\n"
                                "overall_soundscape: Hum.\n\nnon_diegetic_music: N/A"}
    params = dict(enabled=True, denoise=0.4, steps=4, scheduler="simple", canvas="Auto (up to 768)",
                  follow="Largest face", crop_factor=2.5, detector=DETECTOR, confidence=0.25, cut_detection=True,
                  use_refs=True, large_face_strength=0.35, small_face_px=30, large_face_px=120, feather=24,
                  colour_match=1.0, blend=1.0, hint=face.FACE_HINT, prompt_override="")
    src = {"samples": comfy.nested_tensor.NestedTensor((torch.zeros(1, 24, 12, 54, 30), torch.full((1, 32, 2, 65), 0.3)))}
    out, preview, report = face.refine(images, guide, StubModel(), StubClip(), StubVAE(), "noise", "sampler", params,
                                       audio_vae=object(), source_latent=src)
    print(report)
    assert "Face refine:" in report and "done" in report, report
    assert out.shape == images.shape
    changed = (out - images).abs().gt(0.01).float().mean().item()
    assert 0.0 < changed < 0.5  # only the tracked region was pasted back
    video, audio = seen["latent"]["samples"].unbind()
    vmask, amask = seen["latent"]["noise_mask"].unbind()
    assert video.shape[-1] == video.shape[-2] == 640 // 16
    assert float(amask.max()) == 0.0 and 0.0 < float(vmask.max()) <= 1.0
