"""One matched, local-only public thermostat rehearsal. No retries."""
import http.client
import json
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time

root, repo, cli, out, preflight_out = (Path(p).resolve() for p in sys.argv[1:])
sys.argv = [sys.argv[0], str(repo), str(cli), str(out)]
import preflight as p

contract = json.loads((p.ROOT/"prospective-budget.json").read_bytes())
limits = contract["limits"]
runner = root/"local-model/llama-b13075/llama-server.exe"
weights = root/"local-model/granite-3.3-8b-instruct-Q4_K_M.gguf"


def file_sha(path):
    import hashlib
    d = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            d.update(block)
    return d.hexdigest()


for asset, exact in ((runner, contract["runner_sha256"]), (weights, contract["weights_sha256"])):
    if file_sha(asset) != exact:
        raise ValueError("local model pin mismatch")
source_freeze = (out/"offline-freeze.json").read_bytes()
assert source_freeze == (preflight_out/"offline-freeze.json").read_bytes()
controls = json.loads((preflight_out/"controls.json").read_bytes())
assert len(controls) == 8
assert all((v["wrong_app"] + v["wrong_helper"] == 0) == label.startswith("authored-")
           for label, v in controls.items())
assert controls["hardcoded"]["wrong_app"] == 0 and controls["hardcoded"]["wrong_helper"] > 0
numbered = {n: "\n".join(f"{i} {line}" for i, line in enumerate(p.initial[n].decode().splitlines(),1))
            for n in (p.MAIN,p.LIB)}
anchors = {n: p.initial[n].decode().splitlines().index(line)+1 for n,line in p.old.items()}
inspection = json.loads(p.command("inspect-call", cli,"project","inspect-call",p.CASE,
                                  "--line", str(anchors[p.MAIN]),cwd=p.BASE))
assert inspection["schema"] == "aether.project-call-inspection/v2"
assert inspection["caller"]["sourceSha256"] == p.digest(p.initial[p.MAIN])
assert inspection["callee"]["sourceSha256"] == p.digest(p.initial[p.LIB])
assert inspection["manifestSha256"] == p.digest(p.initial[p.CASE])
assert inspection["artifactSha256"] == controls["baseline"]["sha256"]
assert inspection["caller"]["binding"] == "cooling" and inspection["caller"]["line"] == anchors[p.MAIN]
schema = {"type":"object","properties":{"caller":{"type":"string"},"policy":{"type":"string"}},
          "additionalProperties":False,"required":["caller","policy"]}
system = "Edit a small Aether application. Return only JSON."
common = (contract["task"] + "\n"
          + f"Edit only main.ae line {anchors[p.MAIN]} and demand.ae line {anchors[p.LIB]}. "
          + "JSON caller is a complete bind cooling line with same member and reading, and a literal target. "
          + "JSON policy is a complete choose line, either choose not NAME: for an existing Truth "
          + "or choose less LEFT RIGHT: for existing Whole names and integer literals. "
          + "less is strict. Leave the other lines alone. Return just those two JSON fields.\n"
          + "\n".join(f"{k}\n{v}" for k,v in numbered.items()))
extra = ("\nVerified call: "
         + json.dumps({"arguments":inspection["arguments"],"callee":inspection["callee"]["export"]},
                      sort_keys=True,separators=(",",":")))
order = contract["order"]
messages = {arm:[{"role":"system","content":system},
                 {"role":"user","content":common+(extra if arm=="semantic" else "")}] for arm in order}


def json_bytes(o):
    return json.dumps(o,separators=(",",":"),sort_keys=True,allow_nan=False).encode("ascii")


key = secrets.token_hex(32)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
response_max = 2*1024*1024


def request(label, path, obj=None, auth=True, timeout=15):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Content-Type":"application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + key
    t = time.monotonic_ns()
    try:
        conn.request("GET" if obj is None else "POST",path,
                     None if obj is None else json_bytes(obj),headers)
        resp = conn.getresponse()
        data = resp.read(response_max+1)
        if len(data)>response_max:
            raise ValueError("response too large")
        if key.encode() in data:
            raise ValueError("secret leaked by service")
        (out/(label+".http")).write_bytes(data)
        p.dump(label+"-wire.json", {"http_status":resp.status,"elapsed_ns":time.monotonic_ns()-t})
        return resp.status,json.loads(data)
    except Exception as error:
        p.dump(label+"-wire-error.json", {"type":type(error).__name__,
                                         "elapsed_ns":time.monotonic_ns()-t})
        raise
    finally:
        conn.close()


def validated_slots(obj):
    if type(obj) is not dict or obj.keys() != {"caller","policy"}:
        raise ValueError("wrong slot envelope")
    call, rule = (obj[n] for n in ("caller","policy"))
    num = r"-?[0-9]{1,2}"
    term = rf"(?:reading|target|boundary|{num})"
    if (type(call) is not str or not re.fullmatch(rf"bind cooling <- call policy\.cooling reading {num}",call)
            or type(rule) is not str
            or not re.fullmatch(rf"choose (?:not below|less {term} {term}):",rule)):
        raise ValueError("statement outside agreed grammar")
    return {p.MAIN:"  "+call,p.LIB:"  "+rule}


def unique_pairs(items):
    if len({k for k,v in items}) != len(items):
        raise ValueError("duplicate slot")
    return dict(items)


results = {}
packets = {arm:{"model":"local","messages":messages[arm],"seed":contract["seed"],
                "temperature":0,"cache_prompt":False,"stream":False,
                "max_tokens":limits["completion_cap_tokens_each"],
                "response_format":{"type":"json_schema","json_schema":{
                    "name":"thermostat","strict":True,"schema":schema}}} for arm in order}
for arm, packet in packets.items():
    (out/(arm+"-request.json")).write_bytes(json_bytes(packet)+b"\n")
with tempfile.TemporaryDirectory(prefix="aether-thermostat-") as tmp:
    secret = Path(tmp)/"key"
    secret.write_text(key+"\n",encoding="ascii")
    with (out/"runner.out.txt").open("xb") as stdout,(out/"runner.err.txt").open("xb") as stderr:
        child = subprocess.Popen([runner,"-m",weights,"--host","127.0.0.1","--port",str(port),
                                  "-t",str(limits["cpu_threads"]),"--parallel","1","-ngl","0",
                                  "-c","4096","--alias","local","--api-key-file",secret],
                                 cwd=runner.parent,creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdout=stdout,stderr=stderr)
        try:
            deadline = time.monotonic()+90
            readiness = 0
            while time.monotonic()<deadline and child.poll() is None:
                readiness += 1
                try:
                    status, report = request(f"health-{readiness}","/health",timeout=2)
                    if status == 200 and report.get("status") == "ok":
                        break
                except (ValueError, OSError, http.client.HTTPException):
                    pass
                time.sleep(0.5)
            else:
                raise RuntimeError("runner readiness deadline")
            status, _ = request("auth-negative","/v1/chat/completions",{},auth=False)
            assert status == 401
            secret.unlink()
            token_counts = {}
            for arm in order:
                status, envelope = request(arm+"-render","/apply-template",{"messages":messages[arm]})
                assert status == 200 and type(envelope["prompt"]) is str
                status, counts = request(arm+"-count","/tokenize",{
                    "content":envelope["prompt"],"add_special":True,"parse_special":True})
                assert status == 200 and all(type(x) is int for x in counts["tokens"])
                token_counts[arm] = len(counts["tokens"])
            p.dump("admission.json", {"order":order,"counts":token_counts,
                "contract_sha256":file_sha(p.ROOT/"prospective-budget.json"),
                "controls_sha256":file_sha(preflight_out/"controls.json"),
                "request_sha256":{arm:p.digest(json_bytes(packet)) for arm,packet in packets.items()}})
            if max(token_counts.values()) > limits["prompt_admission_cap_tokens_each"]:
                raise ValueError("rendered prompt exceeds frozen common cap")
            for arm in order:
                t = time.monotonic_ns()
                row = {"outcome":"request_failure","prompt_tokens":None,"completion_tokens":None}
                try:
                    status, raw = request(arm+"-reply","/v1/chat/completions",packets[arm],
                        timeout=limits["request_communication_deadline_seconds"])
                    if status != 200:
                        raise RuntimeError("model server rejected request")
                    row["outcome"] = "format_failure"
                    row["prompt_tokens"] = raw.get("usage",{}).get("prompt_tokens")
                    row["completion_tokens"] = raw.get("usage",{}).get("completion_tokens")
                    if type(row["prompt_tokens"]) is not int or not 1 <= row["prompt_tokens"] <= limits["prompt_admission_cap_tokens_each"]:
                        raise ValueError("runtime prompt exceeds frozen cap or missing token usage")
                    choice = raw["choices"][0]
                    if choice["finish_reason"] != "stop":
                        raise ValueError("model response did not finish")
                    obj = json.loads(choice["message"]["content"],object_pairs_hook=unique_pairs)
                    changes = {k:v for k,v in validated_slots(obj).items() if v != p.old[k]}
                    if not changes:
                        raise ValueError("unchanged")
                    row["outcome"] = "writer_or_judge_failure"
                    tree = p.make_tree(arm,changes,arm)
                    grade = p.grade(arm,tree)
                    row.update(grade)
                    row["outcome"] = "pass" if grade["wrong_app"] + grade["wrong_helper"] == 0 else "wrong"
                except (ValueError,KeyError,IndexError,TypeError,OSError,http.client.HTTPException,
                        subprocess.SubprocessError,RuntimeError,AssertionError) as error:
                    row["error_type"] = type(error).__name__
                    if isinstance(error, (TimeoutError,subprocess.TimeoutExpired)):
                        row["outcome"] += "_timeout"
                row["elapsed_ns"] = time.monotonic_ns()-t
                results[arm] = row
                p.dump(arm+"-outcome.json",row)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(10)
            p.dump("outcomes.json", {"results":results,"runner_exit":child.returncode,
                                     "status":"public qualification; not a holdout"})
for path in out.rglob("*"):
    if path.is_file() and key.encode() in path.read_bytes():
        raise RuntimeError("local auth appears in a captured file")
print(json.dumps(results,sort_keys=True))
