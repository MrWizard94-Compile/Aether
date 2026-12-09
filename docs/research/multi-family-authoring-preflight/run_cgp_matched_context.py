"""Two-task matched-context Granite qualification; not a confirmatory study."""
import argparse
import difflib
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

import qualify_shared_reference as pins
import semver_record_preflight as u

rt = pins.rt
MODEL = "77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca"
COMPILER = "db8c5a1aa75a8975dfed7f58f33b7afdd0daea9799fc23472e877f7c2c2082bb"
COMPILER_COMMIT = "30e5c13f59e272c94110e6d638dd6ca3f92bc28b"
RECEIPT = "03cb9ce1d4f2c0df1e5f6535c7432f3b8649b25420455bb51183ef6fc0b9bc6c"
ALLOCATION = (
    ("runtime", "ordinary"), ("runtime", "semantic"),
    ("foundations", "semantic"), ("foundations", "ordinary"),
)
SEEDS = {"runtime": 44133, "foundations": 44134}
TOKENS, SECONDS, CONTEXT = 160, 120, 8192
SCHEMA = {
    "ordinary": {"matches": {"type": "array", "minItems": 1, "maxItems": 3,
                              "items": {"type": "integer", "minimum": 1, "maximum": 3}}},
    "semantic": {k: {"type": "string", "minLength": 1} for k in ("unit", "before", "after")},
}
DESCRIPTION = {
    "ordinary": "Submit the list of match numbers to change in one Git patch. A match can be unrelated.",
    "semantic": "Submit the declaring unit path and the exact old and new identifiers for the Aether rename command.",
}
TYPES = {
    "runtime": ("runtime_main", "games", "gm", "step_lantern", "advance_lantern_board"),
    "foundations": ("foundations_main", "save", "sv", "migrate_save_v1_to_v2", "upgrade_legacy_save"),
}


class Case:
    def __init__(self, repo, name, verified):
        main, lib, self.alias, self.old, self.new = TYPES[name]
        self.name, self.project = name, f"cgp-{name}.project.json"
        self.main, self.lib = (f"platforms/cgp/{x}.ae" for x in (main, lib))
        self.full = json.loads(u.exact(repo, self.project))
        self.test_unit, = [row["path"] for row in self.full["units"] if row["role"] == "test"]
        self.test_src = u.exact(repo, self.test_unit)
        self.manifest = {**self.full, "units": [row for row in self.full["units"] if row["role"] != "test"]}
        self.initial = {row["path"]: u.exact(repo, row["path"]) for row in self.manifest["units"]}
        main_kw = "weave main [] -> Whole:"
        if self.initial[self.main].count(main_kw) != 1:
            raise ValueError("unexpected main")
        diagnostic = f'  speak "{self.old}: stable diagnostic identifier"'
        self.initial[self.main] = self.initial[self.main].replace(main_kw, main_kw+"\n"+diagnostic)
        if {key: u.core.sha(val.encode()) for key,val in self.initial.items()} != verified["source_hashes"]:
            raise ValueError("fixture differs from authored control")
        self.matches = {}
        regex = re.compile(r"\b"+self.old+r"\b", re.ASCII)
        for path in sorted(self.initial):
            src = self.initial[path]
            for m in regex.finditer(src):
                left = src.rfind("\n", 0, m.start())+1
                right = src.find("\n", m.end())
                if right == -1:
                    right = len(src)
                self.matches[len(self.matches)+1] = (
                    path, m.start(), m.end(), src.count("\n", 0, m.start())+1, src[left:right],
                )
        if len(self.matches) != 3:
            raise ValueError("unexpected match inventory")
        self.expected = dict(self.initial)
        self.expected[self.lib] = self.expected[self.lib].replace("export weave "+self.old+" ", "export weave "+self.new+" ")
        self.expected[self.main] = self.expected[self.main].replace("call "+self.alias+"."+self.old+" ",
                                                                   "call "+self.alias+"."+self.new+" ")
        self.expected_aeth = verified["candidate_hash"]
        self.task = (f"Rename the exported weave {self.old} to {self.new} and update its callers. "
                     "Do not change visible diagnostics, other symbols or behavior.")
        rows = [f"{i}. {f}:{line}: {text}" for i,(f,_,_,line,text) in self.matches.items()]
        imports = [f"{f}: {line}" for f in sorted({v[0] for v in self.matches.values()})
                   for line in self.initial[f].splitlines() if line.startswith("import ")]
        self.prompt = self.task+"\n\nImport declarations:\n"+"\n".join(imports)+"\n\nAll exact matches:\n"+"\n".join(rows)
        if len(self.prompt.encode()) > 5000:
            raise ValueError("shared context bound exceeded")

    def write(self, folder, src, tests=False):
        for name, body in src.items():
            u.core.write(folder/name, body)
        u.core.write(folder/self.project, json.dumps(self.full if tests else self.manifest)+"\n")
        if tests:
            old, new = (f"call {self.alias}.{v} " for v in (self.old, self.new))
            u.core.write(folder/self.test_unit, self.test_src.replace(old,new))

    def request(self, arm):
        fields = SCHEMA[arm]
        return {"model": "local", "seed": SEEDS[self.name], "temperature": 0,
                "max_tokens": TOKENS, "cache_prompt": False,
                "messages": [{"role": "system", "content": "Submit one JSON edit according to the provided schema. "+DESCRIPTION[arm]},
                             {"role": "user", "content": self.prompt}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "edit",
                    "strict": True, "schema": {"type": "object", "properties": fields,
                    "required": list(fields), "additionalProperties": False}}}}

    def interpret(self, raw, arm):
        if len(raw.encode()) > 4000:
            raise ValueError("proposal too large")
        def keys(rows):
            result = dict(rows)
            if len(rows) != len(result):
                raise ValueError("duplicate proposal fields")
            return result
        req = json.loads(raw, object_pairs_hook=keys)
        if not isinstance(req, dict) or set(req) != set(SCHEMA[arm]):
            raise ValueError("unsupported shape")
        if arm == "ordinary":
            chosen = req["matches"]
            if (not isinstance(chosen, list) or not 1 <= len(chosen) <= len(self.matches)
                or not all(type(i) is int and i in self.matches for i in chosen) or len(set(chosen)) != len(chosen)):
                raise ValueError("invalid match IDs")
            return chosen
        selected = req["unit"], req["before"], req["after"]
        if not all(isinstance(k, str) for k in selected) or selected[0] not in self.initial or selected[1:] != (self.old,self.new):
            raise ValueError("unknown unit or identifiers")
        return selected

    def apply_score(self, arm, selection, exe, work, archive):
        src = dict(self.initial)
        self.write(work, src)
        if arm=="ordinary":
            for f,left,right,_,_ in sorted((self.matches[i] for i in selection),reverse=True):
                src[f] = src[f][:left]+self.new+src[f][right:]
            patch = "".join(line for key in sorted(src) for line in difflib.unified_diff(
                self.initial[key].splitlines(keepends=True), src[key].splitlines(keepends=True), "a/"+key, "b/"+key))
            u.core.write(archive/"selection.diff", patch)
            u.core.write(work/"selection.diff", patch)
            for check in (("--check",), ()):
                u.core.cli(work,"git","-c","core.autocrlf=false","apply",*check,"selection.diff")
            if src != {k:(work/k).read_bytes().decode() for k in src}:
                raise RuntimeError("Git apply diverged")
        else:
            args = self.project, *selection
            plan = json.loads(u.core.cli(work,exe,"project","rename-plan",*args)[0])
            rt.put(archive/"plan.json",plan)
            u.core.cli(work,exe,"project","rename-candidate",*args,
                       "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json")
            raw = (work/"candidate.json").read_bytes()
            (archive/"candidate-bundle.json").write_bytes(raw)
            bundle = json.loads(raw)
            if self.initial != {k:(work/k).read_bytes().decode() for k in self.initial}:
                raise RuntimeError("semantic writer touched source")
            src = {row["unit"]: row["source"] for row in bundle["files"]}
            if set(src) != set(self.initial):
                raise RuntimeError("unexpected output unit graph")
            self.write(work,src)
        rt.put(archive/"candidate-source.json",src)
        try:
            stdout,stderr = u.core.cli(work,exe,"project","build",self.project,"--output","review.aeth")
            build_stdout,build_stderr = stdout,stderr
            stdout,stderr = u.core.cli(work,exe,"run","review.aeth")
            sha = rt.digest(work/"review.aeth")
            result = {"build_stdout": build_stdout, "build_stderr": build_stderr,
                      "run_stdout": stdout, "run_stderr": stderr, "aeth_sha256": sha,
                      "scope_exact": src==self.expected}
        except (ValueError, subprocess.TimeoutExpired) as exc:
            return "build_or_smoke_failed", {"type":type(exc).__name__,"diagnostic":str(exc)}
        if src != self.expected:
            return "scope_mismatch", result
        if sha != self.expected_aeth or not re.search(r" exited with 0(?:\n|$)",stdout):
            return "behavior_mismatch", result
        self.write(work,src,tests=True)
        try:
            stdout,stderr = u.core.cli(work,exe,"project","test",self.project)
            result.update(test_stdout=stdout,test_stderr=stderr)
        except (ValueError, subprocess.TimeoutExpired) as exc:
            result.update(type=type(exc).__name__,diagnostic=str(exc))
            return "test_failed",result
        if "1 passed; 0 failed" not in stdout:
            return "test_failed",result
        return "pass",result


def episode(case, arm, a):
    folder=a.out/(case.name+"-"+arm)
    folder.mkdir()
    request=case.request(arm)
    rt.put(folder/"request.json",request)
    report={"case":case.name,"arm":arm,"outcome":"runtime_error"}
    start=time.monotonic()
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        with (folder/"runtime.log").open("xb") as log:
            proc=subprocess.Popen([str(a.server),"-m",str(a.model),"-ngl","0","-c",str(CONTEXT),
                "-t","4","--host","127.0.0.1","--port",str(port),"--parallel","1"],cwd=a.server.parent,
                stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                for _ in range(140):
                    if proc.poll() is not None:
                        raise RuntimeError("local server stopped before request")
                    try:
                        if rt.call(port,"health").get("status")=="ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.25)
                else:
                    raise TimeoutError("ready deadline")
                report["ready_seconds"]=round(time.monotonic()-start,3)
                tick=time.monotonic()
                try:
                    response=rt.call(port,"v1/chat/completions",request,SECONDS)
                finally:
                    report["inference_seconds"]=round(time.monotonic()-tick,3)
                rt.put(folder/"response.json",response)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        choice=response["choices"][0]
        report.update(usage=response.get("usage"),finish_reason=choice.get("finish_reason"))
        try:
            selection=case.interpret(choice["message"].get("content") or "",arm)
        except (ValueError,TypeError) as exc:
            report.update(outcome="invalid_action",diagnostic=str(exc))
        else:
            rt.put(folder/"selection.json",selection)
            tick=time.monotonic()
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    report["outcome"], judge=case.apply_score(arm,selection,a.aether,Path(tmp),folder)
                    rt.put(folder/"judge.json",judge)
            except (ValueError, subprocess.TimeoutExpired) as exc:
                report.update(outcome="writer_refused",diagnostic=str(exc))
            finally:
                report["writer_and_judge_seconds"]=round(time.monotonic()-tick,3)
    except (OSError,ValueError,KeyError,IndexError,TypeError,RuntimeError,subprocess.TimeoutExpired) as exc:
        report.update(error_type=type(exc).__name__,diagnostic=str(exc))
    report["total_seconds"]=round(time.monotonic()-start,3)
    rt.put(folder/"result.json",report)
    print(json.dumps(report,sort_keys=True),flush=True)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("repo","aether","model","server","out","authored"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--freeze-only",action="store_true")
    a=p.parse_args()
    for k in ("repo","aether","model","server","out","authored"):
        setattr(a,k,getattr(a,k).resolve())
    evidence=json.loads(a.authored.read_bytes())
    checks=((a.authored,RECEIPT),(a.aether,COMPILER),(a.model,MODEL),(a.server,pins.SERVER))
    for f,expected in checks:
        if rt.digest(f)!=expected:
            raise ValueError("pin mismatch "+f.name)
    cases={n:Case(a.repo,n,next(x for x in evidence if x["project"]==f"cgp-{n}.project.json")) for n in TYPES}
    for c in cases.values():
        if c.request("ordinary")["messages"][1] != c.request("semantic")["messages"][1]:
            raise ValueError("unequal source context")
        for arm, invalid in (("ordinary",'{"matches":[true]}'),("semantic",'{"unit":"missing","before":"x","after":"y"}')):
            try:
                c.interpret(invalid,arm)
            except ValueError:
                pass
            else:
                raise ValueError("invalid proposal was accepted")
    freeze={"classification":"matched-context qualification; public fixtures; not confirmatory",
            "source_pin":u.PIN,"compiler_commit":COMPILER_COMMIT,"compiler_sha256":COMPILER,
            "model_sha256":MODEL,"runtime_sha256":pins.SERVER,"authored_receipt_sha256":RECEIPT,
            "driver_sha256":rt.digest(Path(__file__)),"source_helpers":{
                Path(f).name:rt.digest(Path(f)) for f in (u.__file__,u.core.__file__,pins.__file__,rt.__file__)},
            "git_version":subprocess.check_output(["git","--version"],text=True).strip(),
            "tokens":TOKENS,"timeout_seconds":SECONDS,"context":CONTEXT,"threads":4,
            "proposals_per_episode":1,"order":[{"case":name,"arm":arm,"request":cases[name].request(arm)}
                                              for name,arm in ALLOCATION],
            "scoring":"Exact candidate source, authored AETH digest, zero exit, and full CGP project test; all errors retained."}
    if a.freeze_only:
        a.out.mkdir()
        rt.put(a.out/"freeze.json",freeze)
        print(rt.digest(a.out/"freeze.json"),flush=True)
        return
    if json.loads((a.out/"freeze.json").read_bytes())!=freeze:
        raise ValueError("freeze identity or ordering changed")
    if set(x.name for x in a.out.iterdir())!={"freeze.json"}:
        raise ValueError("non-empty record; never rerun observed episodes")
    rt.put(a.out/"results.json",[episode(cases[name],arm,a) for name,arm in ALLOCATION])


if __name__=="__main__":
    main()
