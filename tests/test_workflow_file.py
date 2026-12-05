import glob
import json
import os
import re

PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = sorted(glob.glob(os.path.join(PACK, "workflows", "*.json")))
TPE_NODES = {"TPE_CivitaiLoraFetch", "TPE_H3LookCamera", "TPE_H3PromptFinisher", "TPE_H3FaceRefine"}


def _all_nodes(wf):
    yield from wf.get("nodes", [])
    for sg in wf.get("definitions", {}).get("subgraphs", []):
        yield from sg.get("nodes", [])


def test_shipped_workflow_loads_and_has_the_toolkit():
    assert WORKFLOWS, "no workflow shipped in workflows/"
    for path in WORKFLOWS:
        with open(path, encoding="utf-8") as f:
            wf = json.load(f)
        types = {n.get("type") for n in _all_nodes(wf)}
        assert TPE_NODES <= types, f"{os.path.basename(path)} is missing {TPE_NODES - types}"


def test_shipped_workflow_holds_no_keys():
    key_like = re.compile(r'"[^"]*(api[_-]?key|token|secret|password)[^"]*"\s*:\s*"[^"]{6,}"', re.I)
    for path in WORKFLOWS:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        assert not key_like.search(text), os.path.basename(path)
