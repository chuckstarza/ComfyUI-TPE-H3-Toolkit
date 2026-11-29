import hashlib
import http.server
import json
import os
import threading

import pytest

from tpe_h3 import civitai, common, triggers

PAYLOAD = os.urandom(3 * 1024 * 1024 + 123)
SHA = hashlib.sha256(PAYLOAD).hexdigest()
SEEN = []  # (host header, path, auth header, range header)


def VERSION(api_port):
    return {"id": 777, "modelId": 55, "name": "v2", "baseModel": "MiniMax H3", "trainedWords": ["sk8rgirl"],
            "files": [{"name": "skater.safetensors", "type": "Model", "primary": True, "sizeKB": len(PAYLOAD) / 1024,
                       "hashes": {"SHA256": SHA.upper()}, "metadata": {"format": "SafeTensor"},
                       "downloadUrl": f"http://127.0.0.1:{api_port}/api/download/models/777"}]}


def make_handler(storage_port, api_port, html=False):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            SEEN.append((self.headers.get("Host"), self.path, self.headers.get("Authorization"), self.headers.get("Range")))
            if self.path.startswith("/api/v1/models/55"):
                body = json.dumps({"id": 55, "name": "Skater", "type": "LORA", "nsfw": False,
                                   "modelVersions": [VERSION(api_port)]}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            elif self.path.startswith("/api/v1/model-versions/777"):
                body = json.dumps({
                    "id": 777, "modelId": 55, "name": "v2", "baseModel": "MiniMax H3",
                    "trainedWords": ["sk8rgirl, neon rim light", "sk8rgirl"],
                    "model": {"name": "Skater", "type": "LORA", "nsfw": False},
                    "files": [{"name": "../../evil name?.safetensors", "type": "Model", "primary": True,
                               "sizeKB": len(PAYLOAD) / 1024, "hashes": {"SHA256": SHA.upper()},
                               "metadata": {"format": "SafeTensor"},
                               "downloadUrl": f"http://127.0.0.1:{api_port}/api/download/models/777"}],
                    "images": [{"url": "http://x/img.png", "width": 1, "height": 1}],
                }).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            elif self.path.startswith("/api/download/models/777"):
                self.send_response(307)
                self.send_header("Location", f"http://localhost:{storage_port}/file.bin")
                self.end_headers()
            elif self.path.startswith("/file.bin"):
                if html:
                    body = b"<html>login</html>"
                    self.send_response(200); self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
                    return
                start = 0
                rng = self.headers.get("Range")
                if rng:
                    start = int(rng.split("=")[1].split("-")[0])
                    self.send_response(206)
                else:
                    self.send_response(200)
                chunk = PAYLOAD[start:]
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(chunk))); self.end_headers(); self.wfile.write(chunk)
            else:
                self.send_response(404); self.end_headers()
    return H


@pytest.fixture()
def env(tmp_path, monkeypatch):
    srv_store = http.server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    srv_api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    sp, ap = srv_store.server_address[1], srv_api.server_address[1]
    srv_store.RequestHandlerClass = make_handler(sp, ap)
    srv_api.RequestHandlerClass = make_handler(sp, ap)
    for s in (srv_store, srv_api):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    loras = tmp_path / "loras"
    loras.mkdir()
    monkeypatch.setattr(civitai, "TRUSTED_HOSTS", civitai.TRUSTED_HOSTS | {"127.0.0.1"})
    monkeypatch.setattr(civitai, "API_BASES", (f"http://127.0.0.1:{ap}",))
    monkeypatch.setattr(civitai, "lora_roots", lambda: [str(loras)])
    monkeypatch.setattr(common, "store_dir", lambda: str(tmp_path))
    monkeypatch.setattr(civitai, "store_dir", lambda: str(tmp_path))
    for k in civitai.ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CIVITAI_TOKEN", "secret-token-1234567890")
    SEEN.clear()
    yield {"loras": loras, "api_port": ap, "store_port": sp, "srv": (srv_store, srv_api), "tmp": tmp_path}
    for s in (srv_store, srv_api):
        s.shutdown()


def test_parse_links():
    specs = civitai.parse_links("""
        # comment
        https://civitai.com/models/12345/some-name?modelVersionId=67890 | 0.7
        civitai.red/models/222
        https://civitai.com/api/download/models/999?type=Model
        urn:air:minimax:lora:civitai:11@22
        33@44
        https://evil.com/models/1
        42
        https://civitai.com/models/12345/some-name?modelVersionId=67890
    """)
    got = [(s.model_id, s.version_id, s.strength, s.domain.endswith("red"), bool(s.error)) for s in specs]
    assert got[0] == (12345, 67890, 0.7, False, False)
    assert got[1] == (222, None, None, True, False)
    assert got[2] == (None, 999, None, False, False)
    assert got[3] == (11, 22, None, False, False)
    assert got[4] == (33, 44, None, False, False)
    assert got[5][4] and got[6][4]
    assert len(specs) == 7  # the duplicate is dropped


def test_safe_names():
    assert civitai.safe_subfolder("../minimax h3/..//x") == "minimax h3/x"
    assert civitai.safe_filename("../../evil name?.safetensors", "f.safetensors") == "evil name_.safetensors"
    assert civitai.safe_filename("weights", "f") == "weights.safetensors"


def test_download_verifies_strips_key_and_writes_sidecars(env):
    spec = civitai.parse_line(f"civitai:55@777 | 0.8")
    job = civitai.fetch(spec, "minimax h3/../civitai")
    assert job.state == "done", job.message
    path = env["loras"] / "minimax h3" / "civitai" / "evil name_.safetensors"
    assert path.read_bytes() == PAYLOAD
    assert job.relative.replace(os.sep, "/") == "minimax h3/civitai/evil name_.safetensors"
    # key sent to the API host, never to the storage host
    api_hits = [s for s in SEEN if s[0].startswith("127.0.0.1")]
    store_hits = [s for s in SEEN if s[0].startswith("localhost")]
    assert api_hits and all(s[2] == "Bearer secret-token-1234567890" for s in api_hits)
    assert store_hits and all(s[2] is None for s in store_hits)
    rg = json.loads((str(path) + ".rgthree-info.json") and open(str(path) + ".rgthree-info.json").read())
    assert [w["word"] for w in rg["trainedWords"]] == ["sk8rgirl", "neon rim light"]
    assert os.path.exists(str(path) + ".civitai.info")
    man = civitai.manifest()["777"]
    assert man["file"] == "minimax h3/civitai/evil name_.safetensors" and man["sha256"] == SHA
    again = civitai.fetch(spec, "minimax h3/../civitai")
    assert again.state == "exists"


def test_resume_partial(env):
    sub = env["loras"] / "civitai"
    sub.mkdir()
    (sub / "evil name_.safetensors.part").write_bytes(PAYLOAD[:1000000])
    job = civitai.fetch(civitai.parse_line("civitai:55@777"), "civitai")
    assert job.state == "done", job.message
    assert (sub / "evil name_.safetensors").read_bytes() == PAYLOAD
    assert any(s[3] == "bytes=1000000-" for s in SEEN if s[0].startswith("localhost"))


def test_html_instead_of_file_is_an_error(env):
    srv_store, srv_api = env["srv"]
    srv_store.RequestHandlerClass = make_handler(env["store_port"], env["api_port"], html=True)
    with pytest.raises(civitai.CivitaiError, match="web page"):
        civitai.fetch(civitai.parse_line("civitai:55@777"), "civitai")


def test_key_file_and_env_priority(env, monkeypatch):
    assert civitai.get_token()[1] == "environment variable CIVITAI_TOKEN"
    monkeypatch.delenv("CIVITAI_TOKEN")
    civitai.set_token("abcdefabcdefabcdef12")
    tok, where = civitai.get_token()
    assert tok == "abcdefabcdefabcdef12" and where == "saved on this server"
    assert oct(os.stat(env["tmp"] / "civitai_key.txt").st_mode)[-3:] == "600"
    civitai.set_token("")
    assert civitai.get_token() == ("", "none")
    with pytest.raises(civitai.CivitaiError):
        civitai.set_token("no spaces allowed here!")


def test_triggers_from_prompt(env, monkeypatch):
    civitai.fetch(civitai.parse_line("civitai:55@777"), "minimax h3")
    lora_dir = env["loras"]
    (lora_dir / "plain.safetensors").write_bytes(b"x" * 2000)
    monkeypatch.setattr(triggers, "_full_path", lambda name: str(lora_dir / name) if (lora_dir / name).exists() else None)
    prompt = {
        "1": {"class_type": "Power Lora Loader (rgthree)", "inputs": {
            "lora_1": {"on": True, "lora": "minimax h3/evil name_.safetensors", "strength": 0.8},
            "lora_2": {"on": False, "lora": "plain.safetensors", "strength": 1},
            "lora_3": {"on": True, "lora": "plain.safetensors", "strength": 0},
            "➕ Add Lora": ""}},
        "2": {"class_type": "LoraLoader", "inputs": {"lora_name": "plain.safetensors", "strength_model": 1.0}},
    }
    assert triggers.enabled_loras(prompt) == [("minimax h3/evil name_.safetensors", 0.8), ("plain.safetensors", 1.0)]
    words, report = triggers.collect(prompt, max_per_lora=3, allow_lookup=False)
    assert words == ["sk8rgirl", "neon rim light"]
    assert "rgthree info" in report[0]
    words, _ = triggers.collect(prompt, overrides="evil = custom word\nplain = -", allow_lookup=False)
    assert words == ["custom word"]


def test_model_page_link_is_pinned(env):
    spec = civitai.parse_line(f"http://127.0.0.1:{env['api_port']}/models/55/skater")
    assert spec.model_id == 55 and spec.version_id is None
    job = civitai.fetch(spec, "civitai")
    assert job.state == "done", job.message
    entry = civitai.known_entry(spec)
    assert entry and entry["version_id"] == 777 and civitai.find_existing(entry["file"])
