"""HTTP routes for the node buttons. Nothing here ever returns the API key."""

from __future__ import annotations

import asyncio

from . import civitai, looks, transform
from .common import find_module, log


def _llm():
    """DaSiWa's LLM backends (local GGUF, Ollama, OpenAI-compatible), if that pack is loaded."""
    backends = find_module("nodes.llm_backends", "workflow_server_settings")
    forge = find_module("nodes.h3_forge", "list_all")
    return backends, forge


def register() -> None:
    try:
        from aiohttp import web
        from server import PromptServer
    except ImportError:  # outside ComfyUI
        return
    server = getattr(PromptServer, "instance", None)
    if server is None:
        return
    routes = server.routes

    def notify(job_id, payload):
        try:
            server.send_sync("tpe_h3.civitai", {"id": job_id, **payload})
        except Exception:
            pass

    civitai.JOBS.listener = notify

    async def body(request):
        try:
            return await request.json()
        except Exception:
            return {}

    @routes.get("/tpe_h3/civitai/key")
    async def key_status(request):
        return web.json_response(civitai.token_status())

    @routes.post("/tpe_h3/civitai/key")
    async def key_set(request):
        data = await body(request)
        try:
            civitai.set_token(str(data.get("key") or ""))
        except civitai.CivitaiError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response(civitai.token_status())

    @routes.post("/tpe_h3/civitai/resolve")
    async def resolve(request):
        data = await body(request)

        def work():
            out = []
            for spec in civitai.parse_links(str(data.get("links") or "")):
                if spec.error:
                    out.append({"link": spec.raw, "error": spec.error})
                    continue
                try:
                    info = civitai.summary(civitai.CivitaiClient(preferred=spec.domain).version_info(spec))
                    entry = civitai.manifest().get(str(info.get("version_id")))
                    info["downloaded"] = bool(entry and civitai.find_existing(entry.get("file", "")))
                    info["lora"] = entry.get("file") if entry else ""
                    out.append({"link": spec.raw, "strength": spec.strength, **info})
                except Exception as exc:
                    out.append({"link": spec.raw, "error": str(exc)})
            return out

        return web.json_response({"items": await asyncio.to_thread(work), "key": civitai.token_status()})

    @routes.post("/tpe_h3/civitai/download")
    async def download(request):
        data = await body(request)
        jobs = civitai.JOBS.submit(str(data.get("links") or ""), str(data.get("subfolder") or "civitai"))
        return web.json_response({"jobs": jobs})

    @routes.get("/tpe_h3/civitai/jobs")
    async def jobs(request):
        return web.json_response({"jobs": civitai.JOBS.status()})

    @routes.post("/tpe_h3/civitai/cancel")
    async def cancel(request):
        civitai.JOBS.stop()
        return web.json_response({"cancelled": True})

    @routes.post("/tpe_h3/look/compose")
    async def compose(request):
        data = await body(request)
        try:
            shots = data.get("shot_briefs")
            brief = str(data.get("brief") or "")
            result = looks.compose(data.get("settings") or {}, brief, shots if isinstance(shots, list) else None)
            if result.get("transform_block"):
                result.update(transform.prepare_forge(brief, data.get("references"), data.get("duration"),
                                                      data.get("shots"), shots if isinstance(shots, list) else None,
                                                      data.get("cast")))
            return web.json_response(result)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=500)

    @routes.post("/tpe_h3/transform/check")
    async def transform_check(request):
        data = await body(request)
        return web.json_response({"warnings": transform.check_prompt(str(data.get("prompt") or "")[:60000])})

    @routes.get("/tpe_h3/look/models")
    async def models(request):
        backends, forge = _llm()
        if not backends or not forge:
            return web.json_response({"models": [], "error": "DaSiWa nodes not found - Expand with LLM uses its model list."})

        def work():
            settings = backends.workflow_server_settings()
            found, errors = forge.list_all(settings)
            return [m for m in found if not m.get("disabled")], errors

        found, errors = await asyncio.to_thread(work)
        return web.json_response({"models": found, "errors": errors})

    @routes.post("/tpe_h3/look/expand")
    async def expand(request):
        data = await body(request)
        reference = str(data.get("reference") or "").strip()[:500]
        model = str(data.get("model") or "")
        if not reference:
            return web.json_response({"error": "Type a style reference first."}, status=400)
        if server.prompt_queue.get_tasks_remaining() > 0:
            return web.json_response({"error": "A workflow is running - try again when it finishes."}, status=409)
        backends, _ = _llm()
        if not backends:
            return web.json_response({"error": "DaSiWa nodes not found."}, status=400)
        kind, _, name = model.partition(":")

        def work():
            settings = backends.workflow_server_settings()
            backend = backends.backends(settings).get(kind)
            if backend is None or not name:
                raise ValueError("Pick a model.")
            if kind == "local":
                try:
                    import comfy.model_management as mm

                    mm.unload_all_models()
                    mm.soft_empty_cache()
                except Exception:
                    pass
            try:
                raw, _stats = backend.chat(name, looks.EXPAND_SYSTEM, f"Style reference: {reference}", [],
                                           {"temperature": 0.4, "top_p": 0.9}, 8192, 300)
            finally:
                if kind != "local":
                    try:
                        backend.unload(name)
                    except Exception:
                        pass
            return looks.parse_expansion(raw)

        try:
            text = await asyncio.to_thread(work)
        except Exception as exc:
            log(f"Expand with LLM failed: {exc}")
            return web.json_response({"error": str(exc)}, status=500)
        return web.json_response({"text": text})

    log("routes ready")
