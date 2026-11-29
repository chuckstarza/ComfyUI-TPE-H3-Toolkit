"""The four TPE H3 nodes."""

from __future__ import annotations

import copy
import json

from . import civitai, face, looks, triggers
from .common import log
from .prompt_inject import insert, mentions_wide

CATEGORY = "TPE/MiniMax H3"
GUIDE = "MINIMAX_H3_DIRECTOR_GUIDE"


# ── 1. CivitAI LoRA fetch ──────────────────────────────────────────────────────

class TPE_CivitaiLoraFetch:
    """Paste CivitAI links; the files land in models/loras/<subfolder> and show up in the
    LoRA chooser. Sits in front of the LoRA loader so a fresh server downloads anything
    missing before the loader runs."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "links": ("STRING", {"multiline": True, "default": "",
                                      "placeholder": "One CivitAI link per line, e.g.\nhttps://civitai.com/models/12345?modelVersionId=67890\n"
                                                     "Add | 0.8 after a link to set its strength in the Power Lora Loader.",
                                      "tooltip": "Model page links, download links or AIR ids (civitai:123@456). "
                                                 "A page link without a version takes the newest version."}),
                "subfolder": ("STRING", {"default": "civitai",
                                          "tooltip": "Folder inside ComfyUI/models/loras for the downloads."}),
                "add_to_power_lora_loader": ("BOOLEAN", {"default": True,
                                                          "tooltip": "After a download, add the LoRA to the Power Lora Loader (switched on)."}),
                "download_missing_on_queue": ("BOOLEAN", {"default": True,
                                                           "tooltip": "When the workflow runs, download any listed LoRA that is not on this "
                                                                      "server yet - so a fresh vast.ai instance restores them by itself."}),
            },
            "optional": {
                "model": ("MODEL", {"tooltip": "Pass-through. Wire it in front of the LoRA loader so downloads finish first."}),
                "clip": ("CLIP", {"tooltip": "Pass-through."}),
            },
        }

    RETURN_TYPES = ("MODEL", "CLIP", "STRING")
    RETURN_NAMES = ("model", "clip", "trigger_words")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = "Download LoRAs from CivitAI with your API key (stored on the server, never in the workflow)."

    @classmethod
    def IS_CHANGED(cls, links, subfolder, add_to_power_lora_loader, download_missing_on_queue, **_):
        seen = []
        for spec in civitai.parse_links(links):
            entry = civitai.known_entry(spec)
            seen.append(bool(entry and civitai.find_existing(entry.get("file", ""))))
        return json.dumps([links, subfolder, download_missing_on_queue, seen])

    def run(self, links, subfolder, add_to_power_lora_loader, download_missing_on_queue, model=None, clip=None):
        words, problems = [], []
        specs = civitai.parse_links(links)
        for spec in specs:
            if spec.error:
                problems.append(f"{spec.raw}: {spec.error}")
                continue
            entry = civitai.known_entry(spec)
            if entry and civitai.find_existing(entry.get("file", "")):
                words += [w for w in entry.get("trained_words", []) if w not in words]
                continue
            if not download_missing_on_queue:
                problems.append(f"{spec.raw}: not on this server (downloads on queue are off)")
                continue
            pbar = None
            try:
                import comfy.utils

                pbar = comfy.utils.ProgressBar(100)
            except Exception:
                pass

            def progress(job, _bar=pbar):
                if _bar is not None:
                    _bar.update_absolute(int(job.pct), 100)

            job = civitai.fetch(spec, subfolder, progress=progress)
            if job.state == "error":
                raise RuntimeError(f"CivitAI download failed for {spec.raw}: {job.message}")
            words += [w for w in job.info.get("trained_words", []) if w not in words]
            log(f"{spec.raw} -> loras/{job.relative} ({job.state})")
        for p in problems:
            log(p)
        return (model, clip, ", ".join(words))


# ── 2. Look & Camera ───────────────────────────────────────────────────────────

class TPE_H3LookCamera:
    """Camera moves, film formats, light and colour grades - plus 'in the style of ...'
    references expanded into what H3 can actually render."""

    @classmethod
    def INPUT_TYPES(cls):
        auto = {"default": looks.D.AUTO}
        return {
            "required": {
                "style_preset": (looks.preset_labels(), {"default": looks.NO_PRESET,
                                 "tooltip": "Pick a director, film, photographer or genre look from the library."}),
                "style_reference": ("STRING", {"multiline": True, "default": "",
                                    "placeholder": "Or type it: in the style of Wes Anderson's Moonrise Kingdom",
                                    "tooltip": "Names in the library are expanded into concrete camera, light and colour "
                                               "description. Names it does not know are passed to Prompt Forge to translate, "
                                               "or use 'Expand with LLM'."}),
                "use_in": (looks.APPLY_MODES, {"default": looks.APPLY_FORGE,
                           "tooltip": "Prompt Forge drafts: Forge writes the look into every shot when you click Generate. "
                                      "Add when queued: the look is added to the prompt at run time (for hand-written prompts). "
                                      "Both can repeat the look, so pick one unless you want it reinforced."}),
                "shot_size": (looks.option_labels("shot_size"), auto),
                "camera_height": (looks.option_labels("camera_height"), auto),
                "camera_movement": (looks.option_labels("camera_movement"), auto),
                "lens": (looks.option_labels("lens"), auto),
                "capture_format": (looks.option_labels("capture_format"), auto),
                "lighting": (looks.option_labels("lighting"), auto),
                "colour_grade": (looks.option_labels("colour_grade"), auto),
                "texture": (looks.option_labels("texture"), auto),
                "edit_rhythm": (looks.option_labels("edit_rhythm"), auto),
                "strength": (looks.STRENGTHS, {"default": "Full",
                             "tooltip": "Full: everything. Standard: format, colour, light, texture, framing and camera. "
                                        "Light: format and colour only."}),
                "custom_notes": ("STRING", {"multiline": True, "default": "",
                                 "placeholder": "Extra look notes in your own words (added as written)"}),
                "edited_look": ("STRING", {"multiline": True, "default": "",
                                "placeholder": "Optional. Paste or edit the look text here and it is used exactly as written."}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("look_text", "preview")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = "Cinematography presets and style references for MiniMax H3 prompts."

    @classmethod
    def VALIDATE_INPUTS(cls, style_preset=None, shot_size=None, camera_height=None, camera_movement=None, lens=None,
                        capture_format=None, lighting=None, colour_grade=None, texture=None, edit_rhythm=None,
                        use_in=None, strength=None):
        # Unknown labels (an older or newer library) fall back to Auto instead of blocking the run.
        return True

    def run(self, **settings):
        result = looks.compose(settings)
        use = settings.get("use_in", looks.APPLY_FORGE)
        text = result["text"] if use in (looks.APPLY_QUEUE, looks.APPLY_BOTH) else ""
        lines = [result["text"] or "(no look selected)"]
        if result["matched"]:
            lines.append("Matched: " + ", ".join(result["matched"]))
        if result["unknown"]:
            lines.append(f"Not in the library: {result['unknown']} - Prompt Forge will translate it, or use Expand with LLM.")
        return {"ui": {"text": ["\n".join(lines)]}, "result": (text, result["text"])}


# ── 3. Prompt Finisher ────────────────────────────────────────────────────────

FACE_LINE = ("Faces stay clearly resolved at every shot size, even small in a wide frame: distinct eyes with "
             "catchlights, defined brows, a clear nose and lip line, and natural skin texture")
POS_DESC = "Start of description (recommended)"
POS_TOP = "Very start of prompt"
FACE_AUTO = "Wide shots only (auto)"
FACE_ALWAYS = "Always"
FACE_OFF = "Off"


def _continuing(guide: dict) -> bool:
    c = guide.get("continuity")
    if isinstance(c, str):
        try:
            c = json.loads(c)
        except ValueError:
            return False
    if not isinstance(c, dict):
        return False
    if int(c.get("version", 2)) >= 3:
        sel = c.get("source_video_id") if c.get("source_kind") == "video" else c.get("source_id")
        return bool(sel)
    return c.get("operation") == "continue"


class TPE_H3PromptFinisher:
    """Last stop before the H3 Director Guide: adds the trigger words of every LoRA that is
    switched on, the queued look, and a face-detail line, each in the right section."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "guide": (GUIDE,),
                "add_lora_triggers": ("BOOLEAN", {"default": True,
                                      "tooltip": "Add the trigger words of every LoRA switched on in your LoRA loaders."}),
                "max_triggers_per_lora": ("INT", {"default": 3, "min": 0, "max": 20,
                                          "tooltip": "Some LoRAs list many words; 0 = all of them."}),
                "trigger_position": ([POS_DESC, POS_TOP], {"default": POS_DESC}),
                "face_detail_line": ([FACE_AUTO, FACE_ALWAYS, FACE_OFF], {"default": FACE_AUTO,
                                     "tooltip": "Adds one sentence asking for resolved faces. Auto: only when the prompt "
                                                "mentions wide, full, aerial or crowd shots."}),
                "look_up_unknown_triggers": ("BOOLEAN", {"default": True,
                                             "tooltip": "For a LoRA with no info file, look its trigger words up on CivitAI "
                                                        "by file hash (once; the answer is saved next to the file)."}),
            },
            "optional": {
                "look_text": ("STRING", {"forceInput": True}),
                "lora_stack_model": ("MODEL", {"tooltip": "Connect your LoRA loader's MODEL output. It is not used - it just "
                                                          "makes switching a LoRA on or off refresh the trigger words."}),
                "extra_text": ("STRING", {"multiline": True, "default": "",
                               "placeholder": "Always add this at the start of the description (optional)"}),
                "trigger_overrides": ("STRING", {"multiline": True, "default": "",
                                      "placeholder": "Per-LoRA words, one per line:\npart-of-filename = your words\n"
                                                     "part-of-filename = -   (adds nothing for that LoRA)"}),
            },
            "hidden": {"prompt": "PROMPT", "unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = (GUIDE, "STRING", "STRING")
    RETURN_NAMES = ("guide", "final_prompt", "report")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = "Adds LoRA trigger words, the look and a face line to the Director's prompt."

    def run(self, guide, add_lora_triggers, max_triggers_per_lora, trigger_position, face_detail_line,
            look_up_unknown_triggers, look_text="", lora_stack_model=None, extra_text="", trigger_overrides="",
            prompt=None, unique_id=None):
        if not isinstance(guide, dict):
            raise ValueError("Connect the MiniMax H3 Director's guide output.")
        report = []
        words = []
        if add_lora_triggers:
            words, lines = triggers.collect(prompt, max_per_lora=max_triggers_per_lora,
                                            overrides=trigger_overrides, allow_lookup=look_up_unknown_triggers)
            report += lines or ["No LoRA is switched on."]
        lead_parts = []
        if words:
            lead_parts.append(", ".join(words) + ".")
        if extra_text and extra_text.strip():
            lead_parts.append(extra_text.strip())
        if look_text and look_text.strip():
            lead_parts.append(look_text.strip())
            report.append("Look added.")
        base = str(guide.get("resolved_prompt") or guide.get("prompt") or "")
        tail = ""
        if face_detail_line == FACE_ALWAYS or (face_detail_line == FACE_AUTO and mentions_wide(base + " " + (look_text or ""))):
            has_ref = bool(guide.get("ref_images") or guide.get("first_frame") is not None or guide.get("minimax_ref_items"))
            tail = FACE_LINE + (", each face matching its reference." if has_ref else ".")
            report.append("Face-detail line added.")
        lead = " ".join(lead_parts)
        position = "start" if trigger_position == POS_TOP else "description"

        out = dict(guide)
        if _continuing(guide):
            c = guide.get("continuity")
            c = json.loads(c) if isinstance(c, str) else copy.deepcopy(c)
            text = str(c.get("continuation_prompt") or "")
            if text and "subject_definitions:" not in text:
                c["continuation_prompt"], where = insert(text, lead, tail, position)
                out["continuity"] = c
                report.append(f"Continuation prompt: added at {where}.")
            else:
                report.append("Continuation run with a structured prompt: left unchanged.")
            final = c.get("continuation_prompt") or base
        else:
            final, where = insert(base, lead, tail, position)
            out["resolved_prompt"] = final
            payload = dict(guide.get("prompt_payload") or {})
            payload["full_prompt"] = final
            out["prompt_payload"] = payload
            if lead or tail:
                report.append(f"Inserted at: {where}.")
        text = "\n".join(report)
        return {"ui": {"text": [text + "\n\n--- final prompt ---\n" + final]}, "result": (out, final, text)}


# ── 4. Face Refine ────────────────────────────────────────────────────────────

def _schedulers():
    try:
        import comfy.samplers

        return list(comfy.samplers.SCHEDULER_NAMES)
    except Exception:
        return ["simple"]


class TPE_H3FaceRefine:
    """Re-renders faces that came out small (wide shots) from a tight crop, with the Director's
    references for identity and the soundtrack locked for lipsync. If anything goes wrong it
    returns the original frames and says why - it never fails a finished render."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "guide": (GUIDE,),
                "model": ("MODEL",),
                "clip": ("CLIP",),
                "vae": ("VAE",),
                "noise": ("NOISE",),
                "sampler": ("SAMPLER",),
                "enabled": ("BOOLEAN", {"default": False}),
                "denoise": ("FLOAT", {"default": 0.40, "min": 0.05, "max": 0.90, "step": 0.01,
                            "tooltip": "How much the face is re-rendered on the smallest faces. 0.30-0.45 works; "
                                       "higher drifts the head away from the body."}),
                "steps": ("INT", {"default": 4, "min": 1, "max": 60}),
                "scheduler": (_schedulers(), {"default": "simple"}),
                "canvas": (["Auto (up to 768)", "512", "640", "768"], {"default": "Auto (up to 768)",
                           "tooltip": "Size of the face crop H3 renders. Auto keeps it no heavier than the main pass."}),
                "follow": (["Largest face", "Centre-most face", "Same person throughout (identity)"],
                           {"default": "Largest face"}),
                "crop_factor": ("FLOAT", {"default": 2.5, "min": 1.5, "max": 5.0, "step": 0.1,
                                "tooltip": "Crop size as a multiple of the face height. 2.5 leaves hair and a little background."}),
                "detector": ("STRING", {"default": "face_yolov8m.pt",
                             "tooltip": "Face detector in ComfyUI/models/ultralytics/bbox/."}),
                "confidence": ("FLOAT", {"default": 0.35, "min": 0.05, "max": 0.95, "step": 0.05}),
                "cut_detection": ("BOOLEAN", {"default": True, "tooltip": "Treat each shot separately at hard cuts."}),
                "use_identity_references": ("BOOLEAN", {"default": True,
                                            "tooltip": "REF2VA: send the Director's reference pictures with the face pass."}),
                "large_face_strength": ("FLOAT", {"default": 0.35, "min": 0.0, "max": 1.0, "step": 0.05,
                                        "tooltip": "Share of the denoise used where the face is already big (close-ups)."}),
                "small_face_px": ("INT", {"default": 30, "min": 4, "max": 400}),
                "large_face_px": ("INT", {"default": 120, "min": 16, "max": 1000}),
                "feather": ("INT", {"default": 24, "min": 0, "max": 128, "step": 2}),
                "colour_match": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.05}),
                "blend": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.05}),
                "face_hint": ("STRING", {"multiline": True, "default": face.FACE_HINT}),
            },
            "optional": {
                "audio_vae": ("VAE",),
                "source_latent": ("LATENT", {"tooltip": "The main pass latent: its soundtrack keeps the mouths in sync."}),
                "audio": ("AUDIO", {"tooltip": "Alternative soundtrack for lipsync if no latent is connected."}),
                "prompt_override": ("STRING", {"multiline": True, "default": "", "forceInput": True}),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE", "STRING")
    RETURN_NAMES = ("images", "face_track_preview", "report")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = "Face fidelity for wide shots: crop, re-render with H3, paste back."

    def run(self, images, guide, model, clip, vae, noise, sampler, enabled, denoise, steps, scheduler, canvas,
            follow, crop_factor, detector, confidence, cut_detection, use_identity_references,
            large_face_strength, small_face_px, large_face_px, feather, colour_match, blend, face_hint,
            audio_vae=None, source_latent=None, audio=None, prompt_override=""):
        params = dict(enabled=enabled, denoise=denoise, steps=steps, scheduler=scheduler, canvas=canvas,
                      follow=follow, crop_factor=crop_factor, detector=detector, confidence=confidence,
                      cut_detection=cut_detection, use_refs=use_identity_references,
                      large_face_strength=large_face_strength, small_face_px=small_face_px,
                      large_face_px=large_face_px, feather=feather, colour_match=colour_match, blend=blend,
                      hint=face_hint, prompt_override=prompt_override)
        out, preview, report = face.refine(images, guide, model, clip, vae, noise, sampler, params,
                                           audio_vae=audio_vae, source_latent=source_latent, audio=audio)
        return {"ui": {"text": [report]}, "result": (out, preview, report)}


NODE_CLASS_MAPPINGS = {
    "TPE_CivitaiLoraFetch": TPE_CivitaiLoraFetch,
    "TPE_H3LookCamera": TPE_H3LookCamera,
    "TPE_H3PromptFinisher": TPE_H3PromptFinisher,
    "TPE_H3FaceRefine": TPE_H3FaceRefine,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "TPE_CivitaiLoraFetch": "📥 CivitAI LoRA Fetch (TPE)",
    "TPE_H3LookCamera": "🎬 H3 Look & Camera (TPE)",
    "TPE_H3PromptFinisher": "✍️ H3 Prompt Finisher (TPE)",
    "TPE_H3FaceRefine": "👤 H3 Face Refine - wide shots (TPE)",
}
