"""CivitAI: link parsing, authenticated API access, resumable verified downloads, sidecars.

Pure Python (stdlib only) so it can be tested without ComfyUI. The API key never enters
a workflow: it comes from an environment variable or a private key file on the server.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from .common import log, read_json, store_dir, write_json

TRUSTED_HOSTS = {"civitai.com", "www.civitai.com", "civitai.red", "www.civitai.red",
                 "civitai.green", "www.civitai.green"}
API_BASES = ("https://civitai.com", "https://civitai.red")
ENV_KEYS = ("CIVITAI_TOKEN", "CIVITAI_API_KEY", "CIVITAI_API_TOKEN", "CIVITAI_KEY")
USER_AGENT = "ComfyUI-TPE-H3-Toolkit/1.0"
LORA_TYPES = {"LORA", "LOCON", "LYCORIS", "DORA"}
CHUNK = 4 * 1024 * 1024


class CivitaiError(Exception):
    def __init__(self, message: str = "", network: bool = False):
        super().__init__(message)
        self.network = network


# ── Key handling ─────────────────────────────────────────────────────────────

def _key_path() -> str:
    return os.path.join(store_dir(), "civitai_key.txt")


def get_token() -> tuple[str, str]:
    """(token, where it came from). Environment first, so a vast.ai template value wins."""
    for name in ENV_KEYS:
        value = os.environ.get(name, "").strip()
        if value:
            return value, f"environment variable {name}"
    try:
        with open(_key_path(), encoding="utf-8") as fh:
            value = fh.read().strip()
        if value:
            return value, "saved on this server"
    except OSError:
        pass
    return "", "none"


def set_token(value: str) -> None:
    value = (value or "").strip()
    path = _key_path()
    if not value:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    if not re.fullmatch(r"[A-Za-z0-9_\-\.]{16,200}", value):
        raise CivitaiError("That does not look like a CivitAI API key.")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(value)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def token_status() -> dict:
    token, where = get_token()
    return {"has_key": bool(token), "source": where, "hint": (token[:4] + "…" + token[-3:]) if len(token) > 10 else ""}


# ── Links ───────────────────────────────────────────────────────────────────

@dataclass
class LinkSpec:
    raw: str
    model_id: int | None = None
    version_id: int | None = None
    domain: str = "https://civitai.com"
    strength: float | None = None
    error: str = ""

    @property
    def key(self) -> str:
        if self.version_id:
            return f"v{self.version_id}"
        return f"m{self.model_id}"


_MODEL_URL = re.compile(r"/models/(\d+)")
_DOWNLOAD_URL = re.compile(r"/api/download/models/(\d+)")
_VERSION_API = re.compile(r"/api/v1/model-versions/(\d+)")
_AIR = re.compile(r"civitai:(\d+)@(\d+)", re.I)
_PAIR = re.compile(r"^(\d+)@(\d+)$")


def parse_line(line: str) -> LinkSpec | None:
    """One line of the node's link box: `url` or `url | strength`. Comments start with #."""
    text = (line or "").strip()
    if not text or text.startswith("#"):
        return None
    strength = None
    if "|" in text:
        text, _, rest = text.partition("|")
        text = text.strip()
        try:
            strength = float(rest.strip())
        except ValueError:
            strength = None
    spec = LinkSpec(raw=text, strength=strength)
    air = _AIR.search(text) or _PAIR.match(text)
    if air:
        spec.model_id, spec.version_id = int(air.group(1)), int(air.group(2))
        return spec
    if text.isdigit():
        spec.error = "A bare number is ambiguous - paste the full CivitAI link."
        return spec
    if "://" not in text:
        text = "https://" + text
    try:
        parsed = urllib.parse.urlparse(text)
    except ValueError:
        spec.error = "Not a link."
        return spec
    host = (parsed.hostname or "").lower()
    if host not in TRUSTED_HOSTS:
        spec.error = "Only civitai.com / civitai.red links are accepted."
        return spec
    spec.domain = "https://civitai.red" if host.endswith("civitai.red") else "https://civitai.com"
    path = parsed.path
    query = urllib.parse.parse_qs(parsed.query)
    m = _DOWNLOAD_URL.search(path) or _VERSION_API.search(path)
    if m:
        spec.version_id = int(m.group(1))
        return spec
    m = _MODEL_URL.search(path)
    if m:
        spec.model_id = int(m.group(1))
        vid = (query.get("modelVersionId") or [""])[0]
        if vid.isdigit():
            spec.version_id = int(vid)
        return spec
    spec.error = "Could not find a model or version id in that link."
    return spec


def parse_links(text: str) -> list[LinkSpec]:
    out, seen = [], set()
    for line in (text or "").splitlines():
        spec = parse_line(line)
        if spec is None:
            continue
        k = spec.key if not spec.error else spec.raw
        if k in seen:
            continue
        seen.add(k)
        out.append(spec)
    return out


# ── HTTP ────────────────────────────────────────────────────────────────────

class _AuthRedirect(urllib.request.HTTPRedirectHandler):
    """Carry the key across civitai -> civitai redirects only; never to the file host."""

    def __init__(self, token: str):
        super().__init__()
        self.token = token

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            host = (urllib.parse.urlparse(newurl).hostname or "").lower()
            if self.token and host in TRUSTED_HOSTS:
                new.add_unredirected_header("Authorization", f"Bearer {self.token}")
            # A Range header (resume) must follow the redirect to the storage host.
            rng = req.get_header("Range")
            if rng:
                new.add_header("Range", rng)
        return new


def _open(url: str, token: str, timeout: float = 30, headers: dict | None = None):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    if token and host in TRUSTED_HOSTS:
        # unredirected: urllib does not copy it onto the next hop by itself
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    opener = urllib.request.build_opener(_AuthRedirect(token))
    return opener.open(req, timeout=timeout)


def _explain_http(code: int, has_token: bool) -> str:
    if code in (401, 403):
        return ("CivitAI refused access (HTTP %d). %s" % (
            code, "Check the API key is valid and your account can see this model (mature models need the key and the matching account setting)."
            if has_token else "This model needs a CivitAI API key - click 'Set CivitAI API key'."))
    if code == 404:
        return "CivitAI says this model or version does not exist (HTTP 404)."
    if code == 429:
        return "CivitAI is rate-limiting requests (HTTP 429). Wait a minute and try again."
    return f"CivitAI returned HTTP {code}."


class CivitaiClient:
    def __init__(self, token: str | None = None, preferred: str | None = None):
        self.token = get_token()[0] if token is None else token
        bases = list(API_BASES)
        if preferred in bases:
            bases.remove(preferred)
            bases.insert(0, preferred)
        self.bases = bases

    def get_json(self, path: str) -> dict:
        last = None
        for base in self.bases:
            try:
                with _open(base + path, self.token, timeout=30) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                last = CivitaiError(_explain_http(exc.code, bool(self.token)), network=exc.code == 429 or exc.code >= 500)
                if exc.code in (400, 401, 403, 404):
                    continue  # the other front door may see it
                raise last
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = CivitaiError(f"Could not reach CivitAI ({exc}).", network=True)
                continue
        raise last or CivitaiError("CivitAI lookup failed.")

    def version_info(self, spec: LinkSpec) -> dict:
        if spec.version_id:
            data = self.get_json(f"/api/v1/model-versions/{spec.version_id}")
        elif spec.model_id:
            model = self.get_json(f"/api/v1/models/{spec.model_id}")
            versions = model.get("modelVersions") or []
            if not versions:
                raise CivitaiError("That model has no published versions.")
            data = dict(versions[0])
            data.setdefault("modelId", model.get("id"))
            data["model"] = {"name": model.get("name"), "type": model.get("type"), "nsfw": model.get("nsfw")}
        else:
            raise CivitaiError(spec.error or "No model id in that link.")
        return data

    def by_hash(self, sha256: str) -> dict | None:
        """The version for a file hash, None if CivitAI does not know it. Network trouble raises."""
        try:
            return self.get_json(f"/api/v1/model-versions/by-hash/{sha256}")
        except CivitaiError as exc:
            if exc.network:
                raise
            return None


# ── Versions -> files ─────────────────────────────────────────────────────────

def pick_file(version: dict) -> dict:
    files = [f for f in (version.get("files") or []) if (f.get("type") or "Model") == "Model"]
    if not files:
        raise CivitaiError("This version has no downloadable model file.")

    def score(f):
        fmt = ((f.get("metadata") or {}).get("format") or "").lower()
        name = (f.get("name") or "").lower()
        return (fmt == "safetensor" or name.endswith(".safetensors"), bool(f.get("primary")))

    return sorted(files, key=score, reverse=True)[0]


def trained_words(version: dict) -> list[str]:
    words = []
    for raw in list(version.get("trainedWords") or []) + list(version.get("triggerWords") or []):
        for part in re.split(r",\s*(?![^()]*\))", str(raw)):
            w = part.strip().strip(",").strip()
            if w and w not in words and len(w) <= 160:
                words.append(w)
    return words


def summary(version: dict) -> dict:
    model = version.get("model") or {}
    try:
        f = pick_file(version)
    except CivitaiError:
        f = {}
    return {
        "version_id": version.get("id"),
        "model_id": version.get("modelId"),
        "name": model.get("name") or version.get("name") or "",
        "version": version.get("name") or "",
        "type": model.get("type") or "",
        "base_model": version.get("baseModel") or "",
        "trained_words": trained_words(version),
        "file": f.get("name") or "",
        "size_mb": round(float(f.get("sizeKB") or 0) / 1024.0, 1),
        "nsfw": bool(model.get("nsfw")),
    }


_SAFE_PART = re.compile(r"[^A-Za-z0-9 ._()\-+]")


def safe_filename(name: str, fallback: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/")) or fallback
    name = _SAFE_PART.sub("_", name).strip(" .") or fallback
    stem, ext = os.path.splitext(name)
    if ext.lower() not in (".safetensors", ".pt", ".ckpt", ".bin", ".pth", ".sft"):
        name = name + ".safetensors"
    return name[:200]


def safe_subfolder(sub: str) -> str:
    parts = []
    for p in re.split(r"[\\/]+", sub or ""):
        p = _SAFE_PART.sub("_", p).strip(" .")
        if p and p not in (".", ".."):
            parts.append(p[:80])
    return "/".join(parts[:4])


def lora_roots() -> list[str]:
    try:
        import folder_paths

        return list(folder_paths.get_folder_paths("loras"))
    except Exception:  # pragma: no cover - outside ComfyUI
        return [os.path.join(os.getcwd(), "models", "loras")]


def refresh_lora_cache() -> None:
    try:
        import folder_paths

        folder_paths.filename_list_cache.pop("loras", None)
    except Exception:
        pass


def find_existing(relative: str) -> str | None:
    """Absolute path of loras/<relative> in any configured loras folder."""
    for root in lora_roots():
        path = os.path.join(root, relative)
        if os.path.isfile(path):
            return path
    return None


# ── Manifest (which link landed where, on this server) ─────────────────────────

def _manifest_path() -> str:
    return os.path.join(store_dir(), "civitai_manifest.json")


def manifest() -> dict:
    return read_json(_manifest_path(), {}) or {}


def remember(version_id, entry: dict) -> None:
    data = manifest()
    data[str(version_id)] = entry
    write_json(_manifest_path(), data)


def sha256_file(path: str, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            if cancel is not None and cancel.is_set():
                raise CivitaiError("Cancelled.")
            block = fh.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


# ── Sidecars, readable by rgthree, Civitai Helper and LoRA Manager style tools ─────

def write_sidecars(path: str, relative: str, version: dict, sha256: str) -> None:
    model = version.get("model") or {}
    try:
        with open(path + ".civitai.info", "w", encoding="utf-8") as fh:
            json.dump(version, fh, indent=2, ensure_ascii=False)
    except OSError as exc:
        log(f"could not write .civitai.info for {relative}: {exc}")
    rg = path + ".rgthree-info.json"
    if os.path.exists(rg):
        return  # never overwrite words the user edited in rgthree's info dialog
    link = f"https://civitai.com/models/{version.get('modelId')}?modelVersionId={version.get('id')}"
    images = []
    for img in (version.get("images") or [])[:8]:
        if img.get("url"):
            images.append({"url": img.get("url"), "type": img.get("type") or "image",
                           "width": img.get("width"), "height": img.get("height"), "civitai": True})
    info = {
        "file": relative,
        "name": f"{model.get('name') or ''} - {version.get('name') or ''}".strip(" -"),
        "type": model.get("type") or "LORA",
        "baseModel": version.get("baseModel") or "",
        "trainedWords": [{"word": w, "civitai": True} for w in trained_words(version)],
        "sha256": sha256,
        "links": [link, f"https://civitai.com/api/v1/model-versions/{version.get('id')}"],
        "images": images,
        "raw": {"civitai": version},
    }
    try:
        with open(rg, "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=2, ensure_ascii=False)
    except OSError as exc:
        log(f"could not write rgthree info for {relative}: {exc}")


# ── Download ─────────────────────────────────────────────────────────────────

@dataclass
class Job:
    link: str
    subfolder: str
    strength: float | None = None
    state: str = "queued"           # queued | resolving | downloading | verifying | done | exists | error
    pct: float = 0.0
    done_bytes: int = 0
    total_bytes: int = 0
    message: str = ""
    relative: str = ""
    info: dict = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def public(self) -> dict:
        return {"link": self.link, "state": self.state, "pct": round(self.pct, 1),
                "done_mb": round(self.done_bytes / 1048576, 1), "total_mb": round(self.total_bytes / 1048576, 1),
                "message": self.message, "lora": self.relative.replace(os.sep, "/"), "info": self.info,
                "strength": self.strength}


def _download_url(version: dict, file: dict, domain: str) -> str:
    url = file.get("downloadUrl") or version.get("downloadUrl") or f"{domain}/api/download/models/{version.get('id')}"
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host not in TRUSTED_HOSTS:
        url = f"{domain}/api/download/models/{version.get('id')}"
    return url


def fetch(spec: LinkSpec, subfolder: str, job: Job | None = None, progress=None,
          cancel: threading.Event | None = None, client: CivitaiClient | None = None) -> Job:
    """Resolve one link and make sure its file is on disk. Blocking."""
    job = job or Job(link=spec.raw, subfolder=subfolder, strength=spec.strength)

    def emit():
        if progress:
            try:
                progress(job)
            except Exception:
                pass

    if spec.error:
        job.state, job.message = "error", spec.error
        emit()
        return job
    client = client or CivitaiClient(preferred=spec.domain)
    job.state, job.message = "resolving", "Looking up the model on CivitAI…"
    emit()
    version = client.version_info(spec)
    info = summary(version)
    job.info = info
    mtype = (info["type"] or "").upper()
    file = pick_file(version)
    filename = safe_filename(file.get("name"), f"civitai_{version.get('id')}.safetensors")
    sub = safe_subfolder(subfolder)
    relative = os.path.join(sub, filename) if sub else filename
    expected = ((file.get("hashes") or {}).get("SHA256") or "").lower()
    size = int(float(file.get("sizeKB") or 0) * 1024)

    # Already here? Same name with the right hash, or recorded in the manifest.
    known = manifest().get(str(version.get("id")))
    for candidate, trusted in ([(known.get("file"), True)] if known else []) + [(relative, False)]:
        if not candidate:
            continue
        existing = find_existing(candidate)
        if existing and not trusted and size and abs(os.path.getsize(existing) - size) > 2048:
            existing = None  # same name, different file: download alongside it
        if existing:
            job.relative = candidate
            job.state, job.pct = "exists", 100.0
            job.message = "Already downloaded."
            _finish(existing, candidate, version, known.get("sha256") if known else "", model_link=not spec.version_id)
            emit()
            return job

    root = lora_roots()[0]
    dest = os.path.join(root, relative)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    # A different file already uses that name: keep both.
    if os.path.exists(dest):
        stem, ext = os.path.splitext(filename)
        filename = f"{stem}_{version.get('id')}{ext}"
        relative = os.path.join(sub, filename) if sub else filename
        dest = os.path.join(root, relative)
    job.relative = relative
    part = dest + ".part"
    url = _download_url(version, file, spec.domain)

    hasher = hashlib.sha256()
    have = 0
    if os.path.exists(part):
        have = os.path.getsize(part)
        with open(part, "rb") as fh:
            for block in iter(lambda: fh.read(CHUNK), b""):
                hasher.update(block)
    headers = {"Range": f"bytes={have}-"} if have else {}
    job.state, job.message = "downloading", "Downloading…"
    job.total_bytes = size
    emit()
    try:
        resp = _open(url, client.token, timeout=60, headers=headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and have:  # already complete
            resp = None
        else:
            raise CivitaiError(_explain_http(exc.code, bool(client.token)))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CivitaiError(f"Download failed to start ({exc}).")
    if resp is not None:
        with resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in ctype or "application/json" in ctype:
                body = resp.read(2000).decode("utf-8", "replace")
                raise CivitaiError("CivitAI sent a web page instead of the file - usually the API key is missing "
                                   "or the model needs you to be logged in. " + body[:160])
            status = getattr(resp, "status", 200)
            mode = "ab" if (have and status == 206) else "wb"
            if mode == "wb":
                have, hasher = 0, hashlib.sha256()
            length = resp.headers.get("Content-Length")
            if length and length.isdigit():
                job.total_bytes = have + int(length)
            last = 0.0
            with open(part, mode) as out:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise CivitaiError("Cancelled - the partial file is kept and will resume next time.")
                    block = resp.read(CHUNK)
                    if not block:
                        break
                    out.write(block)
                    hasher.update(block)
                    have += len(block)
                    job.done_bytes = have
                    if job.total_bytes:
                        job.pct = min(99.0, 100.0 * have / job.total_bytes)
                    now = time.time()
                    if now - last > 0.5:
                        last = now
                        emit()
    job.state, job.message = "verifying", "Checking the file…"
    emit()
    got = hasher.hexdigest()
    if expected and got != expected:
        try:
            os.remove(part)
        except OSError:
            pass
        raise CivitaiError("The downloaded file did not match CivitAI's checksum and was deleted. Try again.")
    if os.path.getsize(part) < 1024:
        raise CivitaiError("The download was empty.")
    os.replace(part, dest)
    _finish(dest, relative, version, got, model_link=not spec.version_id)
    job.state, job.pct, job.message = "done", 100.0, f"Saved to loras/{relative.replace(os.sep, '/')}"
    if mtype and mtype not in LORA_TYPES:
        job.message += f" (note: CivitAI lists this as {info['type']}, not a LoRA)"
    emit()
    return job


def _finish(path: str, relative: str, version: dict, sha256: str, model_link: bool = False) -> None:
    rel = relative.replace(os.sep, "/")
    if not os.path.exists(path + ".civitai.info") or not os.path.exists(path + ".rgthree-info.json"):
        write_sidecars(path, rel, version, sha256)
    entry = {"file": rel, "sha256": sha256, "model_id": version.get("modelId"), "version_id": version.get("id"),
             "trained_words": trained_words(version), "base_model": version.get("baseModel"),
             "name": (version.get("model") or {}).get("name")}
    remember(version.get("id"), entry)
    if model_link and version.get("modelId"):
        # a page link without a version stays pinned to the version first downloaded
        remember(f"m{version.get('modelId')}", entry)
    refresh_lora_cache()


def known_entry(spec: LinkSpec) -> dict | None:
    """What this server already has for a link, without asking CivitAI."""
    man = manifest()
    if spec.version_id:
        return man.get(str(spec.version_id))
    if spec.model_id:
        return man.get(f"m{spec.model_id}")
    return None


# ── Background jobs for the Download button ────────────────────────────────────

class JobManager:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None
        self.pending: list[tuple[str, LinkSpec, str]] = []
        self.listener = None  # callable(job_id, payload)

    def submit(self, text: str, subfolder: str) -> list[dict]:
        out = []
        with self.lock:
            for spec in parse_links(text):
                job_id = f"{spec.key if not spec.error else abs(hash(spec.raw))}:{int(time.time() * 1000)}"
                job = Job(link=spec.raw, subfolder=subfolder, strength=spec.strength)
                self.jobs[job_id] = job
                self.pending.append((job_id, spec, subfolder))
                out.append({"id": job_id, **job.public()})
            if self.pending and (self.worker is None or not self.worker.is_alive()):
                self.cancel.clear()
                self.worker = threading.Thread(target=self._run, name="tpe-civitai", daemon=True)
                self.worker.start()
        return out

    def _notify(self, job_id: str, job: Job) -> None:
        if self.listener:
            self.listener(job_id, job.public())

    def _run(self):
        while True:
            with self.lock:
                if not self.pending:
                    return
                job_id, spec, sub = self.pending.pop(0)
                job = self.jobs[job_id]
            try:
                fetch(spec, sub, job=job, progress=lambda j, i=job_id: self._notify(i, j), cancel=self.cancel)
            except Exception as exc:  # report, keep going with the next link
                job.state, job.message = "error", str(exc)
                self._notify(job_id, job)
                log(f"CivitAI download failed for {spec.raw}: {exc}")

    def status(self) -> list[dict]:
        with self.lock:
            return [{"id": k, **v.public()} for k, v in self.jobs.items() if time.time() - v.started < 6 * 3600]

    def stop(self) -> None:
        self.cancel.set()


JOBS = JobManager()
