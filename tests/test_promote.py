"""The promotion against a small server that behaves the way Microsoft's pages describe.

A deployment there points a pipeline at the items next to it and leaves a Direct Lake model
reading dev, which is what the page on deployments says happens. It leaves the refresh alone,
because nothing says otherwise. The parameter rules can be switched on, as a person would in
the portal.
"""

import base64
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from matterfab import stages
from matterfab.fabric_api import Fabric

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import label_items  # noqa: E402
import promote  # noqa: E402

NAMES = ["dev", "test", "prod"]
KINDS = {"lh_matter": "Lakehouse", "wh_matter": "Warehouse", "nb_silver": "Notebook", "pl_land_bronze": "DataPipeline",
         "sm_matter": "SemanticModel"}
FIXED = "f1f1f1f1-0000-4000-8000-000000000001"
PIPELINE = "p1"


def guid(stage, n):
    return f"{NAMES.index(stage) + 1}0000000-0000-4000-8000-{n:012d}"


def item_id(stage, name):
    return guid(stage, list(KINDS).index(name) + 1)


def files(name):
    folder = REPO / "fabric" / f"{name}.{KINDS[name]}"
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}


class Tenant:
    """Three workspaces. Only dev has anything in it to begin with."""

    def __init__(self):
        self.items = {s: {} for s in NAMES}
        self.rules, self.bound, self.uploads, self.labels = set(), {}, {}, None
        self.calls, self.operations, self.fail_deploy, self.throttle = [], {}, False, 0
        logical = {json.loads(files(n)[".platform"])["config"]["logicalId"]: n for n in KINDS}
        for n in KINDS:
            text = files(n)
            # What Git does on the way in. Logical ids become real ones.
            self.items["dev"][n] = {p: re.sub(stages.GUID, lambda m: item_id("dev", logical[m[0]]) if m[0] in logical else m[0], t)
                                    if p != ".platform" else t for p, t in text.items()}
        self.set_source("dev", "dev")

    def set_source(self, stage, source):
        t = self.items[stage]["sm_matter"]
        t["definition/expressions.tmdl"] = re.sub(r'(WarehouseId = ")[^"]*', rf'\g<1>{item_id(source, "wh_matter")}', re.sub(
            r'(WorkspaceId = ")[^"]*', rf"\g<1>{guid(source, 99)}", t["definition/expressions.tmdl"]))

    def deploy(self, source, target):
        for n, text in self.items[source].items():
            self.items[target][n] = dict(text)
        before = self.refresh(target)
        self.items[target]["pl_land_bronze"] = {p: re.sub(stages.GUID, lambda m: next(
            (item_id(target, n) for n in KINDS if m[0] == item_id(source, n)), m[0]), t) for p, t in self.items[target]["pl_land_bronze"].items()}
        whole = json.loads(self.items[target]["pl_land_bronze"]["pipeline-content.json"])
        stages.refresh_of(whole).update(before)
        self.items[target]["pl_land_bronze"]["pipeline-content.json"] = json.dumps(whole)
        if target in self.rules:
            self.set_source(target, target)

    def refresh(self, stage):
        return stages.refresh_of(json.loads(self.items[stage]["pl_land_bronze"]["pipeline-content.json"]))

    def answer(self, method, path, body):
        """Status and body. An operation is a function that gives its result when asked for."""
        part = path.split("?")[0].strip("/").split("/")
        stage = {guid(s, 99): s for s in NAMES}
        if part[0] == "deploymentPipelines" and part[2] == "stages":
            return 200, {"value": [{"id": f"stage-{s}", "order": i, "displayName": s.title(), "workspaceId": guid(s, 99)}
                                   for i, s in reversed(list(enumerate(NAMES)))]}
        if part[0] == "deploymentPipelines" and part[2] == "deploy":
            if self.fail_deploy:
                return 202, None
            self.deploy(body["sourceStageId"][6:], body["targetStageId"][6:])
            return 202, {}
        if part[0] == "admin":
            self.labels = body
            return 200, {"itemsChangeLabelStatus": [{**i, "status": "InsufficientUsageRights" if i["type"] == "Warehouse" else "Succeeded"}
                                                    for i in body["items"]]}
        s = stage[part[1]]
        name = {item_id(s, n): n for n in KINDS}.get(part[3]) if len(part) > 3 else None
        if part[2:] == ["items"]:
            all_of = [{"id": item_id(s, n), "displayName": n, "type": KINDS[n]} for n in self.items[s]]
            # Two pages, because the real thing has them.
            return 200, {"value": all_of[2:]} if "continuationToken=next" in path else {"value": all_of[:2], "continuationToken": "next"}
        if part[-1] == "getDefinition":
            return 202, {"definition": {"parts": [{"path": p, "payload": base64.b64encode(t.encode()).decode()} for p, t in self.items[s][name].items()]}}
        if part[-1] == "updateDefinition":
            self.items[s][name] = {p["path"]: base64.b64decode(p["payload"]).decode() for p in body["definition"]["parts"]}
            return 202, {}
        source = re.search(r'WorkspaceId = "([^"]*)', self.items[s]["sm_matter"]["definition/expressions.tmdl"])[1]
        details = {"type": "AzureDataLakeStorage", "path": f"https://onelake.dfs.fabric.microsoft.com/{source}"}
        if part[-1] == "connections":
            one = self.bound.get(s)
            return 200, {"value": [{"id": one, "connectivityType": "ShareableCloud", "connectionDetails": details} if one
                                   else {"connectivityType": "Automatic", "connectionDetails": details}]}
        assert part[-1] == "bindConnection" and body["connectionBinding"]["connectionDetails"] == details
        self.bound[s] = body["connectionBinding"]["id"]
        return 200, {}


@pytest.fixture
def tenant():
    t = Tenant()

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            t.calls.append(f"{self.command} {self.path}")
            headers, status, out = {}, 200, {}
            if t.throttle:
                t.throttle -= 1
                status, headers = 429, {"Retry-After": "7"}
            elif self.path.startswith("/lake/"):
                assert self.headers["Authorization"] == "Bearer for-storage"
                where, query = self.path[6:].split("?")
                if query == "resource=file":
                    t.uploads[where] = [b"", None]
                elif query.startswith("action=append"):
                    t.uploads[where][0] = raw
                else:
                    t.uploads[where][1] = int(query.split("position=")[1])
            elif self.path.startswith("/v1/operations/"):
                n = self.path.split("/")[3]
                left, result = t.operations[n]
                if self.path.endswith("/result"):
                    # Asking for one where there is none is refused.
                    out, status = result, 200 if result else 400
                elif left:
                    t.operations[n], out, headers = (left - 1, result), {"status": "Running"}, {"Retry-After": "2"}
                else:
                    out = {"status": "Succeeded"} if result is not None else {"status": "Failed", "error": {"errorCode": "Blocked"}}
            else:
                assert self.headers["Authorization"] == "Bearer for-fabric"
                status, out = t.answer(self.command, self.path[4:], json.loads(raw) if raw else None)
                if status == 202:
                    n = f"op{len(t.operations)}"
                    t.operations[n], out, headers = (1, out), {}, {"x-ms-operation-id": n, "Retry-After": "3"}
            data = json.dumps(out).encode()
            self.send_response(status)
            for k, v in {**headers, "Content-Length": str(len(data))}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_PATCH = respond

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root, t.slept = f"http://127.0.0.1:{server.server_port}", []
    t.fabric = Fabric("for-fabric", "for-storage", f"{root}/v1", f"{root}/lake", t.slept.append)
    yield t
    server.shutdown()
    server.server_close()


def go(t, target):
    return promote.promote(t.fabric, PIPELINE, target, FIXED)


def test_dev_gets_its_library_its_refresh_and_its_connection(tenant):
    assert tenant.refresh("dev")["groupId"] == "00000000-0000-0000-0000-000000000000"
    assert go(tenant, "dev") == []
    assert tenant.refresh("dev")["groupId"] == guid("dev", 99) and tenant.refresh("dev")["datasetId"] == item_id("dev", "sm_matter")
    assert tenant.bound == {"dev": FIXED}
    assert not any("/deploy" in c and "Pipelines" in c and c.startswith("POST") for c in tenant.calls)


def test_the_first_deployment_leaves_test_on_dev_and_says_so(tenant):
    go(tenant, "dev")
    assert go(tenant, "test") == [
        "sm_matter in test points at wh_matter in dev",
        "sm_matter in test points at the dev workspace",
        f"WorkspaceId in the test model is {guid('dev', 99)} and should be {guid('test', 99)}",
        f"WarehouseId in the test model is {item_id('dev', 'wh_matter')} and should be {item_id('test', 'wh_matter')}"]
    assert "test" not in tenant.bound, "the fixed identity for test went onto dev's warehouse"


def test_with_the_rules_set_it_goes_all_the_way(tenant):
    go(tenant, "dev")
    tenant.rules = {"test", "prod"}
    for name in ("test", "prod"):
        assert go(tenant, name) == []
        assert tenant.refresh(name) | {"groupId": guid(name, 99), "datasetId": item_id(name, "sm_matter")} == tenant.refresh(name)
    # A later deployment brings dev's refresh along again.
    assert go(tenant, "test") == [] and tenant.refresh("test")["groupId"] == guid("test", 99)


def test_a_stage_that_is_wrong_is_not_passed_on(tenant):
    go(tenant, "dev")
    go(tenant, "test")
    got = go(tenant, "prod")
    assert got and all(p.startswith("nothing was deployed. ") for p in got)
    assert tenant.items["prod"] == {}


def test_a_pipeline_that_was_not_pointed_home_is_named(tenant):
    go(tenant, "dev")
    tenant.rules = {"test"}
    go(tenant, "test")
    p = tenant.items["test"]["pl_land_bronze"]
    p["pipeline-content.json"] = p["pipeline-content.json"].replace(item_id("test", "lh_matter"), item_id("dev", "lh_matter").upper())
    found = promote.survey(tenant.fabric, PIPELINE)
    assert promote.check(tenant.fabric, "test", found) == ["pl_land_bronze in test points at lh_matter in dev"]
    p["pipeline-content.json"] = stages.refresh_here(p["pipeline-content.json"], guid("dev", 99), "nothing")
    assert promote.check(tenant.fabric, "test", found)[-2:] == [
        f"the refresh in test has groupId {guid('dev', 99)} and should have {guid('test', 99)}",
        f"the refresh in test has datasetId nothing and should have {item_id('test', 'sm_matter')}"]
    del tenant.items["test"]["sm_matter"]
    assert promote.check(tenant.fabric, "test", promote.survey(tenant.fabric, PIPELINE)) == ["test has no sm_matter"]


def test_a_failed_deployment_stops_everything(tenant):
    go(tenant, "dev")
    tenant.fail_deploy, tenant.uploads = True, {}
    with pytest.raises(RuntimeError, match="deploy failed.*Blocked"):
        go(tenant, "test")
    assert tenant.uploads == {}


def test_a_throttled_call_waits_as_long_as_it_is_told(tenant):
    tenant.throttle = 2
    promote.survey(tenant.fabric, PIPELINE)
    assert tenant.slept == [7, 7]
    tenant.throttle = 5
    with pytest.raises(RuntimeError, match="throttled five times"):
        promote.survey(tenant.fabric, PIPELINE)


def test_single_sign_on_and_a_wrong_connection_are_both_reported(tenant):
    go(tenant, "dev")
    found = promote.survey(tenant.fabric, PIPELINE)
    tenant.bound = {}
    assert ["single sign on" in p for p in promote.check(tenant.fabric, "dev", found, FIXED)] == [True]
    tenant.bound = {"dev": "somebody-elses"}
    assert ["somebody-elses" in p for p in promote.check(tenant.fabric, "dev", found, FIXED)] == [True]
    assert stages.connection_problems("dev", [], FIXED) == ["the dev model lists no connection at all"]


def test_the_uploaded_library_is_what_the_notebook_imports(tenant, tmp_path):
    go(tenant, "dev")
    lake = f"{guid('dev', 99)}/{item_id('dev', 'lh_matter')}/Files/lib"
    assert set(tenant.uploads) == {f"{lake}/matterfab.zip", f"{lake}/practice_map.json"}
    assert all(len(data) == flushed for data, flushed in tenant.uploads.values())
    notebook = (REPO / "fabric" / "nb_silver.Notebook" / "notebook-content.py").read_text(encoding="utf-8")
    assert all(f"/lib/{p.split('/')[-1]}" in notebook for p in tenant.uploads)
    z = tmp_path / "matterfab.zip"
    z.write_bytes(tenant.uploads[f"{lake}/matterfab.zip"][0])
    # From an empty folder, so the copy in the repo cannot answer for it.
    where = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'matterfab.zip')\nfrom matterfab import bronze, silver; print(silver.__file__)"],
                           cwd=tmp_path, capture_output=True, text=True, check=True).stdout
    assert "matterfab.zip" in where
    assert promote.library() == promote.library()


def test_labels_report_the_items_that_failed_inside_a_200(tenant):
    go(tenant, "dev")
    tenant.rules = {"test"}
    go(tenant, "test")
    types = json.loads((REPO / "config" / "labels.json").read_text(encoding="utf-8"))["item_types"]
    got = label_items.label(tenant.fabric, PIPELINE, ["test"], "a-label", types)
    assert got == [f"Warehouse {item_id('test', 'wh_matter')} was not labelled: InsufficientUsageRights"]
    assert {i["type"] for i in tenant.labels["items"]} == {"Lakehouse", "Warehouse", "SemanticModel"}
    assert label_items.label(tenant.fabric, PIPELINE, ["prod"], "a-label", types) == ["there was nothing to label"]
    for names, label_id in ((["dev"], "a-label"), (["test"], "")):
        with pytest.raises(ValueError):
            label_items.label(tenant.fabric, PIPELINE, names, label_id, types)


@pytest.fixture
def from_the_shell(tenant, monkeypatch):
    for module in (promote, label_items):
        monkeypatch.setattr(module, "Fabric", lambda *tokens: tenant.fabric)
    for k, v in {"FABRIC_TOKEN": "x", "DEPLOYMENT_PIPELINE_ID": PIPELINE, "MODEL_CONNECTION_ID": FIXED, "GITHUB_SHA": "abc123"}.items():
        monkeypatch.setenv(k, v)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["promote.py", *args])
        return promote.main()
    return run


def test_the_exit_code_and_that_check_changes_nothing(tenant, from_the_shell, capsys):
    assert from_the_shell("dev", "--check") == 1
    said = capsys.readouterr().out
    assert "groupId" in said and "single sign on" in said
    assert (tenant.uploads, tenant.bound, tenant.refresh("dev")["groupId"]) == ({}, {}, "00000000-0000-0000-0000-000000000000")
    assert from_the_shell("dev") == 0 and from_the_shell("dev", "--check") == 0
    assert "dev reads nothing outside dev" in capsys.readouterr().out
    assert from_the_shell("test") == 1


def test_labelling_from_the_shell_stops_without_a_label(from_the_shell):
    with pytest.raises(ValueError, match="label_id"):
        label_items.main(["test"])


def test_an_answer_that_is_not_a_wait_is_an_error_at_once(tenant):
    with pytest.raises(RuntimeError, match="answered 501"):
        tenant.fabric._send("DELETE", tenant.fabric.api, None, "x", "text/plain")
    assert tenant.slept == []
