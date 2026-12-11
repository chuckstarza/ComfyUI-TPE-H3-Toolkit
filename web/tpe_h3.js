// ComfyUI-TPE-H3-Toolkit front end: CivitAI buttons, Look & Camera preview, Prompt Forge hook.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const FETCH = "TPE_CivitaiLoraFetch";
const LOOK = "TPE_H3LookCamera";
const FINISHER = "TPE_H3PromptFinisher";
const FACE = "TPE_H3FaceRefine";
const PLL = "Power Lora Loader (rgthree)";
const FORGE_ROUTE = "/dasiwa/h3/forge";
const USE_FORGE = ["Prompt Forge drafts", "Both"];

const rawFetch = api.fetchApi.bind(api);

function toast(severity, summary, detail = "", life = 4500) {
  try {
    if (app.extensionManager?.toast?.add) { app.extensionManager.toast.add({ severity, summary, detail, life }); return; }
  } catch { /* fall through */ }
  console.log(`[TPE H3] ${summary} ${detail}`);
}

async function call(path, payload) {
  const opts = payload === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) };
  const res = await rawFetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) throw new Error(data.error || data.message || res.statusText);
  return data;
}

const W = (node, name) => node.widgets?.find(w => w.name === name);
const isType = (node, type) => node && (node.comfyClass === type || node.type === type);

function graphNodes() {
  const out = [], seen = new Set();
  const walk = g => {
    if (!g || seen.has(g)) return; seen.add(g);
    for (const n of (g._nodes || g.nodes || [])) { out.push(n); if (n.subgraph) walk(n.subgraph); }
  };
  walk(app.graph);
  try { for (const sg of app.graph?.subgraphs?.values?.() || []) walk(sg); } catch { /* older frontend */ }
  return out;
}

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  Object.assign(e, props);
  if (props.style) e.style.cssText = props.style;
  for (const k of kids) e.append(k);
  return e;
}

function panel(node, name, height = 120) {
  const root = el("div", { style: "font:11px/1.45 system-ui,sans-serif;color:#cfe3ee;background:#0f1a21;border:1px solid #2c4657;border-radius:6px;padding:6px 8px;overflow:auto;white-space:pre-wrap;box-sizing:border-box;width:100%;height:100%" });
  if (node.addDOMWidget) {
    const w = node.addDOMWidget(name, "custom", root, { serialize: false, hideOnZoom: false, getHeight: () => height });
    w.computeSize = width => [width, height];
  }
  return root;
}

function modalKey() {
  return new Promise(resolve => {
    const box = el("div", { style: "position:fixed;inset:0;z-index:10010;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.6)" });
    const input = el("input", { type: "password", placeholder: "Paste your CivitAI API key", style: "width:100%;padding:8px;margin:10px 0;background:#091117;color:#e4edf2;border:1px solid #38556a;border-radius:4px;box-sizing:border-box" });
    const done = v => { box.remove(); resolve(v); };
    const save = el("button", { textContent: "Save key", style: "padding:6px 12px;margin-right:8px;cursor:pointer" });
    const clear = el("button", { textContent: "Remove saved key", style: "padding:6px 12px;margin-right:8px;cursor:pointer" });
    const cancel = el("button", { textContent: "Cancel", style: "padding:6px 12px;cursor:pointer" });
    save.onclick = () => done(input.value.trim() || null);
    clear.onclick = () => done("");
    cancel.onclick = () => done(null);
    input.onkeydown = e => { if (e.key === "Enter") save.onclick(); if (e.key === "Escape") cancel.onclick(); };
    box.append(el("div", { style: "width:min(460px,92vw);background:#101820;color:#dbe7f0;border:1px solid #416079;border-radius:8px;padding:16px;font:13px system-ui" },
      el("div", { textContent: "CivitAI API key", style: "font-weight:600;font-size:15px" }),
      el("div", { textContent: "Create one at civitai.com → Account settings → API Keys. It is stored on this server only (never in the workflow or your videos). A CIVITAI_TOKEN environment variable on the vast.ai template takes priority.", style: "color:#91a9ba;margin-top:6px" }),
      input, save, clear, cancel));
    document.body.append(box);
    input.focus();
  });
}

// ── CivitAI LoRA Fetch ──────────────────────────────────────────────────────────

const rowsByNode = new Map(); // node.id -> Map(link -> row state)

function renderFetch(node) {
  const root = node.__tpeStatus; if (!root) return;
  const key = node.__tpeKey;
  const lines = [];
  lines.push(key ? (key.has_key ? `🔑 API key: ${key.source}` : "🔑 No API key yet - most LoRAs need one. Click 'Set CivitAI API key'.") : "🔑 checking key…");
  const rows = rowsByNode.get(node.id);
  if (rows?.size) {
    for (const r of rows.values()) {
      const icon = { done: "✅", exists: "✅", error: "❌", downloading: "⬇️", resolving: "🔎", verifying: "🔒", queued: "⏳", info: "ℹ️" }[r.state] || "•";
      const name = r.info?.name ? `${r.info.name}${r.info.version ? " · " + r.info.version : ""}` : r.link;
      let line = `${icon} ${name}`;
      if (r.state === "downloading" && r.total_mb) line += `  ${r.pct}% of ${r.total_mb} MB`;
      if (r.info?.base_model) line += `  [${r.info.base_model}]`;
      if (r.lora) line += `\n    → loras/${r.lora}`;
      if (r.info?.trained_words?.length) line += `\n    trigger: ${r.info.trained_words.slice(0, 6).join(", ")}`;
      if (r.message && (r.state === "error" || r.state === "info")) line += `\n    ${r.message}`;
      lines.push(line);
    }
  } else {
    lines.push("Paste CivitAI links above, then ⬇ Download now (or just queue).");
  }
  root.textContent = lines.join("\n");
}

async function refreshKey(node) {
  try { node.__tpeKey = await call("/tpe_h3/civitai/key"); } catch { node.__tpeKey = { has_key: false, source: "unknown" }; }
  renderFetch(node);
}

function linkedPowerLoraLoader(node) {
  const targets = [];
  for (const out of node.outputs || []) {
    for (const id of out.links || []) {
      const link = node.graph?.links?.[id] ?? node.graph?.links?.get?.(id);
      const t = link && node.graph.getNodeById(link.target_id);
      if (t) targets.push(t);
    }
  }
  return targets.find(t => isType(t, PLL)) || graphNodes().find(n => isType(n, PLL));
}

function addToPowerLoraLoader(node, lora, strength) {
  const pll = linkedPowerLoraLoader(node);
  if (!pll || typeof pll.addNewLoraWidget !== "function") return false;
  const norm = s => String(s || "").replace(/\\/g, "/");
  if ((pll.widgets || []).some(w => w.name?.startsWith("lora_") && norm(w.value?.lora) === norm(lora))) return true;
  const w = pll.addNewLoraWidget(lora);
  if (w) w.value = { ...(w.value || {}), on: true, lora, strength: typeof strength === "number" ? strength : 1, strengthTwo: w.value?.strengthTwo ?? null };
  try { pll.setSize([pll.size[0], Math.max(pll.size[1], pll.computeSize()[1])]); } catch { /* ignore */ }
  pll.setDirtyCanvas?.(true, true);
  app.graph?.setDirtyCanvas?.(true, true);
  return true;
}

const jobOwner = new Map(); // job id -> node id

api.addEventListener("tpe_h3.civitai", async ({ detail }) => {
  const nodeId = jobOwner.get(detail.id);
  const node = nodeId != null ? graphNodes().find(n => n.id === nodeId) : null;
  if (!node) return;
  const rows = rowsByNode.get(node.id) || new Map();
  rows.set(detail.link, { ...(rows.get(detail.link) || {}), ...detail });
  rowsByNode.set(node.id, rows);
  renderFetch(node);
  if ((detail.state === "done" || detail.state === "exists") && !detail.__handled) {
    jobOwner.delete(detail.id);
    try { await app.refreshComboInNodes?.(); } catch { /* ignore */ }
    if (W(node, "add_to_power_lora_loader")?.value && detail.lora) {
      const ok = addToPowerLoraLoader(node, detail.lora, detail.strength);
      toast(ok ? "success" : "info", ok ? "LoRA ready" : "LoRA downloaded", ok ? `${detail.lora} added to the Power Lora Loader` : `${detail.lora} - pick it in your LoRA loader`);
    } else {
      toast("success", "LoRA downloaded", detail.lora);
    }
  }
  if (detail.state === "error") toast("error", "CivitAI download failed", detail.message);
});

async function checkLinks(node) {
  const links = W(node, "links")?.value || "";
  if (!links.trim()) { toast("warn", "No links", "Paste a CivitAI link first."); return; }
  const rows = new Map();
  rowsByNode.set(node.id, rows);
  rows.set("__", { link: "Looking up…", state: "resolving" }); renderFetch(node);
  try {
    const data = await call("/tpe_h3/civitai/resolve", { links });
    rows.clear();
    for (const it of data.items) {
      rows.set(it.link, it.error ? { link: it.link, state: "error", message: it.error }
        : { link: it.link, state: it.downloaded ? "exists" : "info", info: it, lora: it.lora, message: it.downloaded ? "" : `${it.size_mb} MB, not downloaded yet` });
    }
    node.__tpeKey = data.key;
  } catch (e) { rows.clear(); rows.set("__", { link: "Lookup failed", state: "error", message: e.message }); }
  renderFetch(node);
}

async function downloadNow(node) {
  const links = W(node, "links")?.value || "";
  if (!links.trim()) { toast("warn", "No links", "Paste a CivitAI link first."); return; }
  try {
    const data = await call("/tpe_h3/civitai/download", { links, subfolder: W(node, "subfolder")?.value || "civitai" });
    const rows = new Map();
    for (const j of data.jobs) { jobOwner.set(j.id, node.id); rows.set(j.link, j); }
    rowsByNode.set(node.id, rows);
    renderFetch(node);
  } catch (e) { toast("error", "Could not start the download", e.message); }
}

function setupFetch(node) {
  node.addWidget("button", "⬇ Download now", null, () => downloadNow(node));
  node.addWidget("button", "🔍 Check links", null, () => checkLinks(node));
  node.addWidget("button", "🔑 Set CivitAI API key", null, async () => {
    const value = await modalKey();
    if (value === null) return;
    try { node.__tpeKey = await call("/tpe_h3/civitai/key", { key: value }); toast("success", value ? "API key saved on the server" : "Saved key removed"); }
    catch (e) { toast("error", "Key not saved", e.message); }
    renderFetch(node);
  });
  node.__tpeStatus = panel(node, "tpe_civitai_status", 150);
  refreshKey(node);
}

// ── Look & Camera ───────────────────────────────────────────────────────────────

const LOOK_KEYS = ["style_preset", "style_reference", "use_in", "shot_size", "camera_height", "camera_movement", "lens",
  "capture_format", "lighting", "colour_grade", "texture", "edit_rhythm", "strength", "custom_notes", "edited_look"];

function lookSettings(node) {
  const s = {};
  for (const k of LOOK_KEYS) s[k] = W(node, k)?.value ?? "";
  return s;
}

async function previewLook(node) {
  const root = node.__tpePreview; if (!root) return;
  try {
    const r = await call("/tpe_h3/look/compose", { settings: lookSettings(node), brief: "" });
    node.__tpeLast = r;
    const parts = [r.text || "(nothing selected yet - pick a preset, type a reference or choose options)"];
    if (r.matched?.length) parts.push(`\nMatched: ${r.matched.join(", ")}`);
    if (r.unknown) parts.push(`\nNot in the library: "${r.unknown}". Prompt Forge will translate it, or click ✨ Expand with LLM.`);
    parts.push(`\nUsed in: ${W(node, "use_in")?.value}`);
    root.textContent = parts.join("");
  } catch (e) { root.textContent = `Preview unavailable: ${e.message}`; }
}

function schedulePreview(node) {
  clearTimeout(node.__tpeTimer);
  node.__tpeTimer = setTimeout(() => previewLook(node), 250);
}

async function expandWithLLM(node, event) {
  const ref = (W(node, "style_reference")?.value || W(node, "style_preset")?.value || "").trim();
  if (!ref || ref === "None") { toast("warn", "Nothing to expand", "Type a style reference first."); return; }
  let models = [];
  try { models = (await call("/tpe_h3/look/models")).models || []; } catch (e) { toast("error", "No models", e.message); return; }
  if (!models.length) { toast("warn", "No LLM found", "Set up a model for DaSiWa Prompt Forge (models/llm, Ollama or a server) first."); return; }
  const pick = async model => {
    node.__tpePreview.textContent = `Expanding "${ref}" with ${model.label}…`;
    try {
      const r = await call("/tpe_h3/look/expand", { reference: ref, model: model.id });
      const w = W(node, "edited_look");
      if (w) { w.value = r.text; w.callback?.(r.text); }
      toast("success", "Look expanded", "Edit it in 'edited_look' - that text is used as written.");
    } catch (e) { toast("error", "Expand failed", e.message); }
    schedulePreview(node);
  };
  if (models.length === 1) return pick(models[0]);
  try {
    new LiteGraph.ContextMenu(models.map(m => ({ content: m.label, callback: () => pick(m) })), { title: "Expand with which model?", event: event || app.canvas?.last_mouse_event });
  } catch { pick(models[0]); }
}

function setupLook(node) {
  node.addWidget("button", "📋 Copy preview into edit box", null, () => {
    const t = node.__tpeLast?.text; const w = W(node, "edited_look");
    if (t && w) { w.value = t; w.callback?.(t); schedulePreview(node); }
  });
  node.addWidget("button", "✨ Expand with LLM", null, (_v, _c, _n, _p, e) => expandWithLLM(node, e));
  node.__tpePreview = panel(node, "tpe_look_preview", 190);
  for (const k of LOOK_KEYS) {
    const w = W(node, k); if (!w) continue;
    const cb = w.callback;
    w.callback = function (...a) { const r = cb?.apply(this, a); schedulePreview(node); return r; };
  }
  // text widgets do not always fire callbacks while typing
  setTimeout(() => {
    for (const k of ["style_reference", "custom_notes", "edited_look"]) {
      const input = W(node, k)?.element || W(node, k)?.inputEl;
      input?.addEventListener?.("input", () => schedulePreview(node));
    }
    schedulePreview(node);
  }, 300);
}

// ── Prompt Forge hook: feed the look into Forge drafts ───────────────────────────

async function augmentForge(options) {
  let body;
  try { body = JSON.parse(options.body); } catch { return options; }
  const idea = String(body.brief || "").trim();
  const hasShots = Array.isArray(body.shot_briefs) && body.shot_briefs.some(s => String(s || "").trim());
  if (!idea && !hasShots) return options; // an empty continuation idea means "continue naturally" - leave it
  const lookNode = graphNodes().find(n => isType(n, LOOK) && (n.mode ?? 0) === 0 && USE_FORGE.includes(W(n, "use_in")?.value));
  const shotBriefs = Array.isArray(body.shot_briefs) ? body.shot_briefs.map(s => String(s || "")) : [];
  const refs = Array.isArray(body.references) ? body.references : [];
  const refSummary = refs.map(x => ({ kind: x?.kind, easy_role: x?.easy_role, picture_kinds: x?.picture_kinds, who: x?.who, keep: x?.keep, instructions: x?.instructions }));
  const r = await call("/tpe_h3/look/compose", { settings: lookNode ? lookSettings(lookNode) : {}, brief: idea, shot_briefs: shotBriefs,
    references: refSummary, duration: body.duration, shots: body.shots, cast: body.cast });
  const parts = [];
  if (r.forge_block) parts.push(r.forge_block);
  if (r.names_line) parts.push(r.names_line);
  if (r.difference_line) parts.push(r.difference_line);
  if (r.transform_block) parts.push(r.transform_block);
  if (r.stage_plan) parts.push(r.stage_plan);
  // Shots left on Auto: a transformation needs a fixed count for its stage plan.
  if (r.shots_set) body.shots = r.shots_set;
  // Transformations between two labelled characters: empty or name-only notes become
  // "the start look" / "everything the change ends in", so the retention lines say what to keep.
  for (const [i, note] of Object.entries(r.notes || {})) {
    const ref = refs[Number(i)];
    if (ref && typeof ref === "object") Object.assign(ref, note);
  }
  parts.push(r.rule);
  body.brief = [idea, ...parts].filter(Boolean).join("\n\n");
  if (r.forge_block) toast("info", "🎬 Look & Camera sent to Forge", r.matched?.length ? `Style: ${r.matched.join(", ")}` : "");
  if (r.transform_block) toast("info", "🧬 Transformation rules sent to Forge", Object.keys(r.notes || {}).length
    ? "Start and end pictures set from your labels." : "Tip: crop the face picture so the old outfit is not in it.");
  if (r.shots_set) toast("info", "🧬 Shots set for the transformation", `Shots was on Auto - using ${r.shots_set}, one stage of the change each.`);
  if (r.transform_block && Number(body.duration) > 20)
    toast("warn", "Long clip for a transformation", `${body.duration} s: past 20 s H3 tends to invent shots to fill it. 20 s or less, or two clips, holds the change better.`);
  return { ...options, body: JSON.stringify(body), __tpeTransform: Boolean(r.transform_block) };
}

// After a transformation draft comes back: say plainly if the writer looped or never finished the change,
// so it is regenerated before a long render rather than after.
async function checkForgeDraft(res) {
  try {
    if (!res?.ok) return;
    const data = await res.clone().json();
    const prompt = data?.simple_prompt || data?.prompt || "";
    if (!prompt) return;
    const { warnings = [] } = await call("/tpe_h3/transform/check", { prompt });
    for (const w of warnings) toast("warn", "🧬 Check this draft", w, 12000);
  } catch (e) { console.warn("[TPE H3] draft check skipped:", e); }
}

if (!api.__tpeForgeHook) {
  api.__tpeForgeHook = true;
  const original = api.fetchApi;
  api.fetchApi = async function (route, options = {}) {
    let transform = false;
    try {
      const path = typeof route === "string" ? route.split("?")[0] : "";
      if (path === FORGE_ROUTE && String(options?.method || "").toUpperCase() === "POST" && typeof options.body === "string") {
        options = await augmentForge(options);
        transform = Boolean(options.__tpeTransform);
        delete options.__tpeTransform;
      }
    } catch (e) { console.warn("[TPE H3] Forge hook skipped:", e); }
    const res = await original.call(this, route, options);
    if (transform) checkForgeDraft(res);
    return res;
  };
}

// ── Finisher / Face Refine: show the report after a run ─────────────────────────

function setupReport(node, name, height) {
  node.__tpeReport = panel(node, name, height);
  node.__tpeReport.textContent = "Runs with the workflow - the report appears here.";
}

app.registerExtension({
  name: "TPE.H3Toolkit",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    const cls = nodeData?.name;
    if (![FETCH, LOOK, FINISHER, FACE].includes(cls)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = created?.apply(this, arguments);
      try {
        if (cls === FETCH) setupFetch(this);
        if (cls === LOOK) setupLook(this);
        if (cls === FINISHER) setupReport(this, "tpe_finisher_report", 170);
        if (cls === FACE) setupReport(this, "tpe_face_report", 90);
      } catch (e) { console.warn("[TPE H3] UI setup failed", e); }
      return r;
    };
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const r = executed?.apply(this, arguments);
      const text = message?.text?.join?.("\n");
      if (text && this.__tpeReport) this.__tpeReport.textContent = text;
      if (text && cls === LOOK && this.__tpePreview) this.__tpePreview.textContent = text;
      return r;
    };
    if (cls === LOOK) {
      const configure = nodeType.prototype.onConfigure;
      nodeType.prototype.onConfigure = function () { const r = configure?.apply(this, arguments); schedulePreview(this); return r; };
    }
  },
});
