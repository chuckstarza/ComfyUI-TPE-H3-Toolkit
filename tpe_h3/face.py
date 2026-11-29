"""Face fidelity for wide shots: re-render the face from a tight crop, then paste it back.

H3 spends detail where pixels are. A head 50 px tall in a wide shot has no room for eyes
and lips, so it comes out smeared whatever the resolution. The fix that works for H3 is
the one stills have used for years: track the face, crop it so it fills a 512-768 px
canvas, let H3 re-render that crop at moderate denoise with the same references and
prompt, and composite the face back with a feathered mask.

Tracking, per-frame denoise and stitch-back use ComfyUI-H3-FaceRefine (Carasibana),
called through ComfyUI's node registry. This module adds what that pack leaves to the
user: identity references and prompt taken straight from the MiniMax H3 Director guide,
the soundtrack locked so mouths keep their sync, and a safety net - any failure returns
the original frames with a report instead of throwing away a finished render.
"""

from __future__ import annotations

import math
import os
import time
import traceback

from .common import log, node_class, node_result
from .prompt_inject import insert

MAX_FRAMES = 500  # ~20.8 s at 24 fps
FACE_HINT = ("The face is sharply resolved: distinct eyes with wet catchlights, defined brows and lashes, "
             "a clear nose and lip line, and natural skin texture with visible pores.")


class Skip(Exception):
    """A reason not to refine; the original frames are returned."""


def _detector_choice(wanted: str) -> str:
    tracker = node_class("H3FaceTrackCrop")
    try:
        choices = list(tracker.INPUT_TYPES()["required"]["detector"][0])
    except Exception:
        choices = []
    wanted_base = os.path.basename((wanted or "").replace("\\", "/")).lower()
    for c in choices:
        if os.path.basename(str(c).replace("\\", "/")).lower() == wanted_base:
            return c
    for c in choices:
        if "face" in str(c).lower():
            return c
    if choices:
        return choices[0]
    raise Skip("No face detector found. Put face_yolov8m.pt in ComfyUI/models/ultralytics/bbox/ and restart.")


def canvas_size(choice: str, width: int, height: int) -> int:
    if choice and choice[0].isdigit():
        return int(choice)
    # Keep the face pass no heavier than the main pass, between 512 and 768.
    side = int(math.sqrt(max(1, width * height)) // 32 * 32)
    return max(512, min(768, side))


def _is_interrupt(exc: BaseException) -> bool:
    try:
        import comfy.model_management as mm

        return isinstance(exc, mm.InterruptProcessingException)
    except Exception:
        return False


def _fit_time(tensor, target_t: int, dim: int):
    import torch

    cur = tensor.shape[dim]
    if cur == target_t:
        return tensor
    if cur > target_t:
        return tensor.narrow(dim, 0, target_t)
    last = tensor.narrow(dim, cur - 1, 1)
    reps = [1] * tensor.ndim
    reps[dim] = target_t - cur
    return torch.cat([tensor, last.repeat(*reps)], dim=dim)


def _audio_latent(source_latent, audio, audio_vae, target):
    """The main pass's soundtrack as an audio latent sized like `target`, or None."""
    import torch.nn.functional as F

    z = None
    samples = (source_latent or {}).get("samples") if isinstance(source_latent, dict) else None
    if samples is not None and getattr(samples, "is_nested", False):
        members = samples.unbind()
        if len(members) > 1 and members[1].ndim == target.ndim and members[1].shape[1:3] == target.shape[1:3]:
            z = members[1][:1]
    if z is None and audio is not None and audio_vae is not None:
        waveform = audio["waveform"][:1]
        sr = int(audio["sample_rate"])
        vae_sr = int(getattr(audio_vae, "audio_sample_rate", 32000))
        if sr != vae_sr:
            import comfy.audio

            waveform = comfy.audio.resample(waveform, sr, vae_sr)
        z = audio_vae.encode(waveform.movedim(1, -1))
    if z is None:
        return None
    t = target.shape[-1]
    if z.shape[-1] > t:
        z = z[..., :t]
    elif z.shape[-1] < t:
        z = F.pad(z, (0, t - z.shape[-1]))
    return z.to(target.device, target.dtype)


def _face_prompt(guide: dict, hint: str, override: str) -> str:
    if override and override.strip():
        return override.strip()
    base = str(guide.get("resolved_prompt") or guide.get("prompt") or "")
    lead = ("This clip is a tight, face-centred crop that follows the main person's head through the scene, "
            "the face large in the middle of the frame. " + (hint or "").strip())
    out, _ = insert(base, lead=lead) if base else (lead, "")
    return out


def _conditioning(guide, clip, vae, audio_vae, prompt, width, height, length, use_refs, report):
    from comfy_extras import nodes_minimax_h3 as h3

    mode = guide.get("mode")
    refs = guide.get("ref_images") if isinstance(guide.get("ref_images"), dict) else {}
    refs = {k: v for k, v in refs.items() if v is not None}
    if mode == "REF2VA" and use_refs and refs:
        report.append(f"identity: {len(refs)} reference picture(s) from the Director")
        if guide.get("ref_videos") or guide.get("ref_audios") or guide.get("minimax_ref_items"):
            report.append("note: reference videos, audio and RefMods are not used in the face pass")
        return node_result(h3.MiniMaxH3ReferenceToVideo.execute(
            clip=clip, prompt=prompt, width=width, height=height, length=length,
            ref_image_size=guide.get("ref_image_size") or "match", vae=vae, audio_vae=audio_vae,
            ref_images=refs, ref_videos=None, ref_video_audios=None, ref_audios=None))
    if mode == "REF2VA" and use_refs and not refs:
        report.append("identity: no reference pictures in the Director, prompt only")
    elif mode != "REF2VA":
        report.append(f"identity: {mode} uses the FL2VA model, which takes no identity pictures - prompt only")
    return node_result(h3.MiniMaxH3ImageToVideo.execute(clip, vae, prompt, width, height, length, None, None))


def refine(images, guide, model, clip, vae, noise, sampler, p: dict,
           audio_vae=None, source_latent=None, audio=None):
    """Returns (images, preview, report). Never raises except for a user cancel."""
    report = []
    started = time.time()
    preview = images[:1]
    if not p.get("enabled"):
        return images, preview, "Face refine is off."
    try:
        tracker = node_class("H3FaceTrackCrop")
        per_frame = node_class("H3PerFrameDenoise")
        stitch = node_class("H3FaceStitch")
        if not (tracker and per_frame and stitch):
            raise Skip("ComfyUI-H3-FaceRefine is not installed (it does the face tracking). "
                       "Install it from the Manager or run the toolkit's install script.")
        if not isinstance(guide, dict):
            raise Skip("No Director guide connected.")
        B, H, W, _ = images.shape
        if B < 5:
            raise Skip(f"Only {B} frame(s); nothing to refine.")
        if B > MAX_FRAMES:
            raise Skip(f"{B} frames is longer than one face pass handles ({MAX_FRAMES}). "
                       "Refine shorter segments (Continuity: 'New segment only').")
        side = canvas_size(p.get("canvas", "Auto"), W, H)
        follow = p.get("follow", "Largest face")
        kw = dict(images=images, detector=_detector_choice(p.get("detector", "face_yolov8m.pt")),
                  confidence=float(p.get("confidence", 0.35)), crop_factor=float(p.get("crop_factor", 2.5)),
                  canvas_width=side, canvas_height=side, canvas_mode="manual",
                  smooth_window=21, size_smooth_window=51, smooth_method="gaussian", size_mode="per_frame",
                  select="centre_most" if follow.startswith("Centre") else "largest_face",
                  identity_track=follow.startswith("Same person"), identity_model="insightface",
                  cut_detection="auto (pyscenedetect)" if p.get("cut_detection", True) else "none",
                  absent_shots="off")
        try:
            crops, transform, preview, track_report, cw, ch, frames = node_result(tracker().run(**kw))
        except ValueError as exc:
            raise Skip(f"No usable face to refine ({exc}).")
        report.append(f"tracked a face over {frames} frame(s) on a {cw}x{ch} canvas")
        found = sum(1 for d in transform.get("detected", []) if d)
        if found == 0:
            raise Skip("The face detector never found a face.")

        prompt = _face_prompt(guide, p.get("hint", FACE_HINT), p.get("prompt_override", ""))
        positive, av_latent = _conditioning(guide, clip, vae, audio_vae, prompt, cw, ch, frames,
                                            p.get("use_refs", True), report)

        import comfy.nested_tensor
        import torch

        members = list(av_latent["samples"].unbind())
        video_t = members[0]
        encoded = vae.encode(crops[..., :3])
        if encoded.ndim == 4:
            encoded = encoded.unsqueeze(0).movedim(1, 2)
        if tuple(encoded.shape[-2:]) != tuple(video_t.shape[-2:]):
            raise Skip(f"crop latent {tuple(encoded.shape[-2:])} does not match the canvas {tuple(video_t.shape[-2:])}")
        members[0] = _fit_time(encoded, video_t.shape[-3], dim=2).to(video_t.device, video_t.dtype)
        audio_mask_value = 1.0
        if len(members) > 1:
            z = _audio_latent(source_latent, audio, audio_vae, members[1])
            if z is not None:
                members[1] = z
                audio_mask_value = 0.0
                report.append("lipsync: soundtrack locked from the main pass")
            else:
                report.append("lipsync: no soundtrack connected, audio left free (mouths may drift)")
        latent = dict(av_latent)
        latent["samples"] = comfy.nested_tensor.NestedTensor(tuple(members))
        masks = [torch.ones_like(members[0])]
        if len(members) > 1:
            masks.append(torch.full_like(members[1], audio_mask_value))
        latent["noise_mask"] = comfy.nested_tensor.NestedTensor(tuple(masks))

        latent, dn_report, model2 = node_result(per_frame().run(
            model=model, av_latent=latent, transform=transform,
            denoise_multiplier_small_face=1.0,
            denoise_multiplier_large_face=float(p.get("large_face_strength", 0.35)),
            face_px_small=float(p.get("small_face_px", 30)), face_px_large=float(p.get("large_face_px", 120)),
            gamma=1.0, smooth_frames=9, scale_mode="absolute_px"))

        from comfy_extras.nodes_custom_sampler import BasicGuider, BasicScheduler, SamplerCustomAdvanced
        import nodes as comfy_nodes

        sigmas = node_result(BasicScheduler.execute(model2, p.get("scheduler", "simple"),
                                                    int(p.get("steps", 4)), float(p.get("denoise", 0.4))))[0]
        guider = node_result(BasicGuider.execute(model2, positive))[0]
        out_latent = node_result(SamplerCustomAdvanced.execute(noise, guider, sampler, sigmas, latent))[0]
        refined = comfy_nodes.VAEDecode().decode(vae, out_latent)[0][:frames]
        result = node_result(stitch().run(
            base_images=images, refined_crops=refined, transform=transform, paste_region="face_only",
            mask_dilation=16, feather=int(p.get("feather", 24)), colour_match=float(p.get("colour_match", 1.0)),
            blend=float(p.get("blend", 1.0)), undetected_frames="fade_out"))[0]
        if tuple(result.shape) != tuple(images.shape):
            raise Skip(f"stitched video came back {tuple(result.shape)}, expected {tuple(images.shape)}")
        report.append(f"done in {time.time() - started:.0f}s (denoise {p.get('denoise', 0.4)}, {p.get('steps', 4)} steps)")
        text = "Face refine: " + "; ".join(report)
        log(text)
        return result.to(images.device, images.dtype), preview, text
    except Skip as why:
        text = f"Face refine skipped - {why}"
        log(text)
        return images, preview, text
    except BaseException as exc:  # never lose a finished render to the extra pass
        if _is_interrupt(exc) or isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        log("Face refine failed, original frames kept:\n" + traceback.format_exc())
        try:
            import comfy.model_management as mm

            mm.soft_empty_cache()
        except Exception:
            pass
        return images, preview, f"Face refine failed, original frames kept: {type(exc).__name__}: {exc}"
