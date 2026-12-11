# ComfyUI TPE H3 Toolkit

Four nodes that sit alongside the **DaSiWa MiniMax H3 Director** workflow.

| Node | What it does |
|---|---|
| 📥 **CivitAI LoRA Fetch** | Paste CivitAI links → the LoRA downloads into `models/loras/<subfolder>`, shows up in the LoRA chooser and is added (switched on) to the Power Lora Loader. Its trigger words are saved next to the file. Sits in front of the LoRA loader, so on a fresh instance a queued run re-downloads anything missing first. |
| 🎬 **H3 Look & Camera** | Camera moves, shot size, camera height, lens, capture format, light, colour grade, texture and edit rhythm — plus a library of directors, films, photographers and genres. *"In the style of Wes Anderson's Moonrise Kingdom"* becomes concrete, renderable description (Super 16mm grain, mustard/khaki/faded-red palette, symmetrical centred frames, level lateral trucks…). Names never reach the prompt: H3 renders what is described, not what is named. |
| ✍️ **H3 Prompt Finisher** | Last stop before the Director Guide. Adds the trigger words of every LoRA that is switched on, the look (when set to *Add when queued*) and a face-detail sentence on wide shots — each in the right section of the H3 prompt (before `[Shot 1]` in the description). Shows the final prompt on the node. |
| 👤 **H3 Face Refine (wide shots)** | Tracks the face, crops it so it fills a 512–768 px canvas, re-renders that crop with H3 (with the Director's reference pictures in REF2VA and the soundtrack locked so the mouth keeps sync) and pastes it back with a feathered mask. If anything fails it returns the original frames and says why — it never throws away a finished render. |

## Install (vast.ai)

1. Upload `ComfyUI-TPE-H3-Toolkit.zip` and `install_vast.sh` to the instance (JupyterLab file browser → `/workspace`).
2. Terminal: `bash install_vast.sh`
3. Restart ComfyUI and reload the browser tab.

The script also installs [ComfyUI-H3-FaceRefine](https://github.com/Carasibana/ComfyUI-H3-FaceRefine) (face tracking), its Python packages, and `face_yolov8m.pt`. Add `TPE_INSTALL_INSIGHTFACE=1` in front of the command if you want *Same person throughout* tracking for crowd scenes.

### The workflow

`workflows/MiniMaxH3_MythicAlchemy_vast_TPE.json` is the MythicAlchemy H3 workflow with the toolkit wired in. The installer copies it into ComfyUI's **Workflows** list (if you saved your own edits under the same name, your copy is kept with *(before update …)* in its name). To have a vast.ai template download it directly, use:

```
https://raw.githubusercontent.com/chuckstarza/ComfyUI-TPE-H3-Toolkit/main/workflows/MiniMaxH3_MythicAlchemy_vast_TPE.json
```

## CivitAI API key

Click **🔑 Set CivitAI API key** on the fetch node, or set `CIVITAI_TOKEN` in your vast.ai template's environment (it wins, and every new instance gets it). The key is kept in `ComfyUI/user/tpe_h3/civitai_key.txt` (owner-only) and is **never** written into a workflow or into the metadata of your videos. It is only ever sent to civitai.com / civitai.red — never to the file-storage host a download redirects to. Mature (civitai.red) models need the key.

Links can be model pages, version links, download links or AIR ids:

```
https://civitai.com/models/12345/some-lora?modelVersionId=67890
https://civitai.red/models/12345 | 0.8        ← strength for the Power Lora Loader
civitai:12345@67890
```

A page link without a version takes the newest version and stays pinned to it on this instance. Downloads resume if interrupted and are checked against CivitAI's SHA-256.

## Trigger words

The Prompt Finisher reads the LoRAs that are **on** in the queued graph (Power Lora Loader and core LoRA loaders; bypassed loaders do not count) and finds their words in this order: rgthree's info file (edit words there via the ⓘ in the Power Lora Loader), `.civitai.info`, LoRA Manager's `.metadata.json`, then a one-off CivitAI lookup by file hash (saved next to the file). `max_triggers_per_lora` keeps prompts tidy; `trigger_overrides` lets you set or silence words per LoRA:

```
skater = sk8rgirl, rim light
motion_booster = -
```

## Look & Camera with Prompt Forge

- **Prompt Forge drafts** (default): when you click *Generate* in Forge, the look is added to the brief and the writer weaves it into the style sentence and every shot.
- **Add when queued**: for prompts you write by hand — the Finisher puts the look before `[Shot 1]` at run time.
- Typing *in the style of …* straight into the Forge idea works too: library names are expanded; unknown names are passed to the writer with an instruction to describe the look concretely and never write the name.
- **✨ Expand with LLM** fills `edited_look` for a reference that is not in the library, using the same models as Prompt Forge.
- Add your own looks in `ComfyUI/user/tpe_h3/looks_custom.json` (a JSON list, same keys as `tpe_h3/looks_data.py`).
- **Thinking models (Qwen3.8-27B and other Qwen3.x hybrids).** These think before answering by default. Through Forge's local GGUF loader that thinking used up the whole answer allowance, so Forge reported *"no ===SEGMENT: markers"*. The toolkit switches thinking off for models whose chat template supports it (the same thing Forge already does for Ollama). Set `TPE_ALLOW_LLM_THINKING=1` to keep thinking on.

## Transformations in Prompt Forge

When a Forge idea (or a shot box) has someone's clothing, look or material changing on screen — *"her shirt transforms into…"*, *"his suit turns into armour"*, *"her outfit changes"*, *"Look A … Look B"* — the toolkit adds transformation rules to the brief (a 🧬 toast says so). Without them the writer tends to produce a cross-fade (a wash) or a jump between looks (a snap). The rules are built for each idea: a core that fits any change, plus a part for each kind of change the idea describes — clothes, body and face, turning into a material (stone, metal, glass, ice…), growing creature anatomy (fur, claws, horns, a tail…), or ageing — and the tone it asks for: *painful/scary/horror* gives violent surges and cries, *graceful/beautiful/serene* gives a gentle, wondering change, anything else a physical, involuntary one. Blood and torn skin only appear if the idea asks for gore. With them the writer is told to describe:

- a sudden start at one point, mid-action, moving in violent surges that throw her whole body (doubling over, staggering, knees buckling) — never a line passing over a figure standing still
- a change that is real and hurts: bones cracking under the skin, muscles spasming, sweat, shaking hands, cries and gasps (no gore unless the idea asks)
- one close-up to open, then medium and wider shots with a handheld camera that reacts to her
- the body reacting just ahead of the change, and the old material straining before it converts; behind it only the new material, with the outline narrower
- hair, face and body changes as living tissue: colour rising from the roots, features reshaping under unbroken skin, tattoos darkening up from beneath, the face last
- a new stage in every shot (no repeated shots), an extreme close-up first, and the change finished with time to spare: the last shot names every part of the end look in the reference's own words
- hands placed in frame at the start of each shot so nothing appears from nowhere, and only one person in frame when she becomes someone else

**Two labelled characters** (one person turning into another): the toolkit works out which picture is the start and which is the end (whoever comes after *into*, else the higher character number). A picture note that is empty or just a name (*sara*) is replaced with a proper keep note — the start look only for the first, everything the change ends in for the second — because in labelled-picture mode those notes become the retention lines H3 follows. Notes you actually wrote are left alone.

**A stage plan** goes with the rules: one target per shot at evenly spaced times (outfit, then body and hair, then face), with the change complete 1.5 s before the end. If Shots is on *Auto*, a transformation uses 3 shots, or 4 for clips over 12 s — so the workflow's default 20 s clip gets four 5-second stages. When the draft comes back, the toolkit checks it and warns if shots repeat or the change never finishes, so you can regenerate before a long render.

Type *transformation* anywhere in the idea to force the rules on. Set `TPE_TRANSFORM_RULES=0` in the template's environment to switch them off. For the best result, crop the face picture so the outfit being replaced is not in it — a picture beats any text.

## Face fidelity in wide shots — what helps most

1. **Resolution.** H3's native size is a 768 px short side (~1 MP). At 480p a head in a wide shot is a few dozen pixels — no model can draw a face there. Use *Native (ShortEdge 768px)* in the Director for wide shots.
2. **A clean face reference.** In REF2VA, give each person a head-and-shoulders crop as well as any full-body picture, and describe the face (eyes, brows, lips, marks) in the subject definition. Restate the face at every cut.
3. **Face Refine** for what is left. Defaults: denoise 0.40 on the smallest faces, 35 % of that on faces that are already big, 4 steps with your turbo setup, cut detection on. It roughly doubles render time.

## Credits

Face tracking, per-frame denoise and stitch-back are [ComfyUI-H3-FaceRefine](https://github.com/Carasibana/ComfyUI-H3-FaceRefine) by Carasibana, called through ComfyUI's node registry. Prompt Forge, the Director and the LLM backends are [ComfyUI-DaSiWa-Nodes](https://github.com/darksidewalker/ComfyUI-DaSiWa-Nodes). Power Lora Loader is [rgthree-comfy](https://github.com/rgthree/rgthree-comfy).

## Tests

```
cd ComfyUI && COMFYUI_DIR=$PWD python -m pytest custom_nodes/ComfyUI-TPE-H3-Toolkit/tests
```
