"""Local-only, read-only qualification of common Aether source navigation."""
import argparse
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import time

import run_gate_drill_refactor as local
from shared_authoring_navigation import MAX_COUNT, SourceView

ROOT = "f3444a4b5e10db614485d9bb58c1e71757680a73"
TASKS = (
    ("compile_time", ("comptime-chain", "control-flow", "layout-table"),
     "comptime-chain", "comptime bind header <-"),
    ("owned_state", ("error-effect", "records", "task-frame-capacity"),
     "records", "bind active <- field"),
)
CAP, TOKENS, LIMIT, SEED = 6, 110, 120, 50839
SYSTEM = ("You have read-only tools. Source has line numbers starting at 1. "
          "Call list, then read with the numeric unit id from list. "
          "Start at 1 for short files and use count 1 to 12. "
          "Call submit with the exact line number and its text; omit leading indentation. "
          "Report source observed in a read, not a guess. Return one JSON action.")
rt = local.rt


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Trial:
    def __init__(self, repo, entry):
        self.key, names, target, self.anchor = entry
        self.sources = {}
        for n in names:
            path = f"examples/{n}.ae"
            raw = subprocess.check_output(["git", "-C", str(repo), "show", f"{ROOT}:{path}"])
            self.sources[path] = raw.decode("utf-8")
        self.target = f"examples/{target}.ae"
        self.view = SourceView(self.sources)
        self.rows = {n: row for n, row in enumerate(self.view.list()["units"], 1)}
        found = [(n, line.strip()) for n, line in
                 enumerate(self.sources[self.target].splitlines(), 1) if self.anchor in line]
        if len(found) != 1:
            raise ValueError("answer must be unique in exact source")
        self.answer = found[0]
        self.seen = {}
        self.submitted = None

    def prompt(self):
        return [{"role": "system", "content": SYSTEM},
                {"role": "user", "content":
                 f"In {self.target}, find the line containing {self.anchor!r}. "
                 "Submit the complete line and its one-based number."}]

    def request(self, messages, turn):
        int_range = lambda lo, hi: {"type": "integer", "minimum": lo, "maximum": hi}
        unit = {"type": "integer", "enum": list(self.rows)}
        variants = []
        for action, extra in {"list": {}, "read": {"unit": unit,
                "start": int_range(1, max(row["line_count"] for row in self.rows.values())),
                "count": int_range(1, MAX_COUNT)}, "submit": {"unit": unit,
                "line": int_range(1, max(row["line_count"] for row in self.rows.values())),
                "text": {"type": "string"}}}.items():
            props = {"action": {"type": "string", "const": action}, **extra}
            variants.append({"type": "object", "properties": props,
                             "required": list(props), "additionalProperties": False})
        return {"model": "local", "seed": SEED + turn - 1, "temperature": 0,
                "max_tokens": TOKENS, "cache_prompt": False, "messages": messages,
                "response_format": {"type": "json_schema", "json_schema":
                    {"name": "navigation_action", "strict": True, "schema": {"anyOf": variants}}}}

    def apply(self, raw):
        try:
            a = local.t.intent.base.decode(raw)
        except (ValueError, TypeError, RecursionError):
            return {"status": "invalid_json"}
        key = a.get("action")
        if key == "list" and set(a) == {"action"}:
            return {"status": "ok", "units": [
                {"unit": n, "path": r["path"], "line_count": r["line_count"]}
                for n, r in self.rows.items()]}
        if key not in ("read", "submit") or set(a) != (
            {"action", "unit", "start", "count"} if key == "read" else
            {"action", "unit", "line", "text"}):
            return {"status": "invalid_action_fields"}
        n = a["unit"]
        if type(n) is not int or n not in self.rows:
            return {"status": "invalid_unit", "field": "unit", "choices": list(self.rows)}
        u = self.rows[n]
        if key == "submit":
            if type(a["line"]) is not int or not isinstance(a["text"], str):
                return {"status": "invalid_submission_types"}
            self.submitted = (u["path"], a["line"], a["text"].strip())
            return {"status": "submitted"}
        answer = self.view.read(u["unit"], a["start"], a["count"])
        if "unit" in answer:
            answer["unit"] = n
        for line in answer.get("lines", []):
            self.seen[(u["path"], line["line"])] = line["text"].strip()
        return answer

    def score(self):
        point = (self.target, self.answer[0])
        if self.submitted is None:
            return "no_submission"
        if self.submitted != (*point, self.answer[1]):
            return "incorrect"
        return "pass" if self.seen.get(point) == self.answer[1] else "ungrounded"


def startup(args, folder):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    log = (folder / "runtime.log").open("xb")
    try:
        p = subprocess.Popen([str(args.server), "-m", str(args.model), "-ngl", "0",
            "-c", "8192", "-t", "4", "--host", "127.0.0.1", "--port", str(port),
            "--parallel", "1"], cwd=args.server.parent, stdout=log, stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except BaseException:
        log.close()
        raise
    return port, p, log


def episode(args, trial):
    folder = args.out / trial.key
    folder.mkdir()
    start, turns, messages = time.monotonic(), [], trial.prompt()
    result = {"slot": trial.key, "outcome": "runtime_error", "turns": turns}
    try:
        port, proc, log = startup(args, folder)
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("runtime stopped")
                try:
                    if rt.call(port, "health").get("status") == "ok":
                        break
                except OSError:
                    pass
                time.sleep(.25)
            else:
                raise TimeoutError("runtime not ready")
            for n in range(1, CAP + 1):
                prefix = f"{n:02d}"
                row = {"step": n}
                turns.append(row)
                req = trial.request(messages, n)
                rt.put(folder / f"{prefix}-request.json", req)
                tick = time.monotonic()
                reply = rt.call(port, "v1/chat/completions", req, LIMIT)
                rt.put(folder / f"{prefix}-response.json", reply)
                raw = reply["choices"][0]["message"].get("content") or ""
                row.update(usage=reply.get("usage"), inference_seconds=round(time.monotonic() - tick, 3))
                feedback = trial.apply(raw)
                rt.put(folder / f"{prefix}-tool.json", feedback)
                if trial.submitted is not None:
                    break
                messages = messages + [{"role":"assistant", "content":raw}, {"role":"user",
                    "content":"Tool response: " + local.compact(feedback) + "\nGive the next action."}]
        finally:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            finally:
                log.close()
        result["outcome"] = trial.score()
    except (OSError, RuntimeError, KeyError, ValueError, TypeError, IndexError) as exc:
        result["error_type"] = type(exc).__name__
    result["elapsed_seconds"] = round(time.monotonic() - start, 3)
    rt.put(folder / "result.json", result)
    return result


def control(repo):
    receipts = []
    for entry in TASKS:
        t = Trial(repo, entry)
        n = next(i for i, row in t.rows.items() if row["path"] == t.target)
        line, text = t.answer
        send = lambda action, **fields: t.apply(json.dumps({"action": action, **fields}))
        submit = {"unit": n, "line": line, "text": text}
        assert send("submit", **submit)["status"] == "submitted" and t.score() == "ungrounded"
        assert send("read", unit=n, start=0, count=MAX_COUNT)["field"] == "start"
        assert send("read", unit=n, start=line, count=MAX_COUNT + 1)["field"] == "count"
        assert send("read", unit=n, start=line, count=1)["lines"][0]["line"] == line
        assert t.score() == "pass"
        t.submitted = (t.target, line + 1, text)
        assert t.score() == "incorrect"
        receipts.append({"slot": t.key, "snapshot": t.view.snapshot, "answer_line": line,
                         "controls": ["ungrounded", "invalid_start", "invalid_count", "pass", "incorrect"]})
    return receipts


def main(args):
    if not __debug__:
        raise ValueError("run with offline control assertions enabled")
    controls = control(args.repo)
    if args.controls:
        print(local.compact(controls))
        return
    for n, expected in (("server", local.pin.SERVER), ("model", local.GRANITE)):
        p = getattr(args, n).resolve(strict=True)
        if rt.digest(p) != expected:
            raise ValueError(f"wrong {n} digest")
        setattr(args, n, p)
    trials = [Trial(args.repo, entry) for entry in TASKS]
    files = (Path(__file__), Path(local.__file__), local.pin.previous.previous.RUNTIME_SUPPORT,
             Path(__file__).with_name("shared_authoring_navigation.py"),
             Path(local.t.__file__), Path(local.t.gate.__file__), Path(local.t.gate.core.__file__),
             Path(local.t.intent.__file__), Path(local.t.intent.base.__file__),
             Path(local.pin.__file__), Path(local.pin.previous.__file__),
             Path(local.pin.previous.previous.__file__),
             Path(__file__).with_name("run_typed_edit_pilot.py"))
    args.out.mkdir()
    rt.put(args.out / "freeze.json", {
        "classification": "two public interface diagnostics; no edit writer comparison",
        "source_commit": ROOT, "script_hashes": {p.name: rt.digest(p) for p in files},
        "controls": controls, "cold": True, "threads": 4, "context": 8192,
        "action_cap": CAP, "max_tokens": TOKENS, "timeout": LIMIT,
        "model_sha256": local.GRANITE, "runtime_sha256": local.pin.SERVER,
        "allocation": [{"slot": t.key, "snapshot": t.view.snapshot,
                        "source_sha256": {k: sha(v.encode()) for k, v in t.sources.items()},
                        "first_request": t.request(t.prompt(), 1)} for t in trials],
        "decision": "both exact sources grounded or diagnose failure; no comparative claim"})
    result = [episode(args, t) for t in trials]
    rt.put(args.out / "results.json", result)
    print(local.compact(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--controls", action="store_true")
    for name in ("out", "model", "server"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if not args.controls and not (args.out and args.model and args.server):
        parser.error("live qualification requires --out, --model and --server")
    main(args)
