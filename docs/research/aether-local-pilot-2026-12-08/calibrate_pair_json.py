import hashlib, importlib.util, json, os, re, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import URLError

root = Path(os.environ["LOCALAPPDATA"]) / "Atlas-Aether-Study-20261208"
modeldir = root / "local-model"
model = modeldir / "qwen2.5-coder-3b-instruct-q4_k_m.gguf"
server, = (modeldir / "llama-b13075").rglob("llama-server.exe")
aether = root / "target/debug/aether.exe"
judge_path = root / "snapshot/tools/authoring-bench/run.py"
spec = importlib.util.spec_from_file_location("judge", judge_path)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
source = bench.FIXTURE.read_text(encoding="utf-8")
opener = build_opener(ProxyHandler({}))
def sha(p):
    dig = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(8 << 20), b""):
            dig.update(b)
    return dig.hexdigest()

model_sha = sha(model)
assert model_sha == "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7"
out = modeldir / "paired-calibration-02"
out.mkdir(exist_ok=False)
cfg = {"classification": "live two-episode calibration, not a study effect estimate",
       "model": "Qwen2.5-Coder-3B-Instruct Q4_K_M", "model_sha256": model_sha,
       "engine_sha256": sha(server), "engine_release": "b13075",
       "aether_sha256": sha(aether), "judge_sha256": sha(judge_path),
       "source_sha256": bench.digest(source.encode()), "adapter_sha256": sha(Path(__file__)),
       "ordered_arms": ["plain", "semantic"], "seed": 3982, "max_tokens": 128,
       "context": 4096, "temperature": 0, "max_actions": 1, "wall_timeout_seconds": 120}
(out / "configuration.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

def request(port, suffix, body=None, timeout=2):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(f"http://127.0.0.1:{port}/{suffix}", data=data,
                  headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=timeout) as response:
        return json.load(response)

def run_model(arm, prompt):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with (out / f"{arm}-server.log").open("wb") as log:
        p = subprocess.Popen([str(server), "-m", str(model), "-ngl", "0", "-c", "4096",
                              "-t", "4", "--host", "127.0.0.1", "--port", str(port),
                              "--parallel", "1"], cwd=server.parent, stdout=log, stderr=log,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(200):
                if p.poll() is not None:
                    raise RuntimeError(f"{arm} local server exited {p.returncode}")
                try:
                    if request(port, "health").get("status") == "ok":
                        break
                except (URLError, OSError):
                    pass
                time.sleep(.3)
            else:
                raise TimeoutError("local model not ready")
            body = {"model": "local", "messages": [{"role": "system", "content":
                    'Return exactly one JSON object with keys "target" (string) and "value" (integer). '
                    "Do not output Markdown or other text."}, {"role": "user", "content": prompt}],
                    "temperature": cfg["temperature"], "seed": cfg["seed"],
                    "max_tokens": cfg["max_tokens"], "cache_prompt": False,
                    "response_format": {"type": "json_schema", "json_schema": {"name": "edit",
                    "strict": True, "schema": {"type": "object", "properties": {
                    "target": {"type": "string"}, "value": {"type": "integer"}},
                    "required": ["target", "value"], "additionalProperties": False}}}}
            (out / f"{arm}-request.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
            return request(port, "v1/chat/completions", body, timeout=cfg["wall_timeout_seconds"])
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()

def semantic_view(doc):
    view, rev = [], {}
    def walk(value, ancestors):
        if isinstance(value, dict):
            if value.get("kind") == "Choose":
                ancestors = ancestors + [value.get("condition", {})]
            if value.get("kind") == "Revise":
                ident = value["id"]
                view.append({"target": ident, "line": value["span"]["line"],
                             "binding": value["name"], "inside": ancestors})
                rev[ident] = value
            for k, v in value.items():
                if k in ("body", "whenBright", "whenDim", "weaves"):
                    walk(v, ancestors + ([k] if k != "weaves" else []))
        elif isinstance(value, list):
            for item in value:
                walk(item, ancestors)
    walk(doc["program"], [])
    return view, rev

results = []
for arm in cfg["ordered_arms"]:
    with tempfile.TemporaryDirectory(prefix="aether-study-") as td:
        wd = Path(td)
        bench.write_source(wd, "input.ae", source)
        listing = "\n".join(f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1))
        common = bench.INSTRUCTION + "\n\nNumbered source:\n" + listing
        doc = bench.structure(aether, wd, "input.ae")
        view, rev = semantic_view(doc)
        prompt = common + (("\n\nUse the AST target string. AST view:\n" + json.dumps(view, separators=(",", ":")))
                           if arm == "semantic" else "\n\nUse the line number as the target string.")
        started = time.monotonic()
        response = run_model(arm, prompt)
        model_seconds = time.monotonic() - started
        (out / f"{arm}-response.json").write_text(json.dumps(response, indent=2), encoding="utf-8")
        try:
            selection = json.loads(response["choices"][0]["message"]["content"])
            target, value = selection["target"], selection["value"]
            if set(selection) != {"target", "value"} or type(target) is not str or type(value) is not int or not 0 <= value <= 99:
                raise ValueError("invalid action")
            if arm == "plain":
                if not re.fullmatch(r"[1-9][0-9]{0,2}", target):
                    raise ValueError("invalid line")
                lines = source.splitlines(keepends=True)
                i = int(target) - 1
                if i >= len(lines) or not re.fullmatch(r" +revise value <- [0-9]+\n", lines[i]):
                    raise ValueError("not an editable integer assignment")
                lines[i] = re.sub(r"[0-9]+\n$", f"{value}\n", lines[i])
                bench.write_source(wd, "candidate.ae", "".join(lines))
            else:
                if target not in rev or rev[target]["name"] != "value":
                    raise ValueError("not an editable integer assignment")
                packet = {"protocol": "aether.edit/v8", "schema": doc["schema"],
                          "baseSource": doc["canonicalSource"], "operations": [{
                          "op": "replaceStatement", "path": target, "statement": {
                          "kind": "Revise", "name": "value", "value": {
                          "kind": "Atom", "atom": {"kind": "Whole", "value": value}}}}]}
                bench.apply_packet(aether, wd, packet)
            expected_src = bench.patch_text(doc["canonicalSource"])
            assert (wd / "input.ae").read_bytes() == source.encode()
            verdict = bench.judge(aether, wd, expected_src)
        except (ValueError, RuntimeError, KeyError, IndexError, TypeError) as error:
            verdict = {"outcome": "invalid_action", "error": type(error).__name__}
        entry = {"arm": arm, "usage": response.get("usage"), "model_startup_plus_response_s": round(model_seconds, 3),
                 "total_seconds": round(time.monotonic() - started, 3), **verdict}
        results.append(entry)
        print(json.dumps(entry), flush=True)
(out / "result.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
