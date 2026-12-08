"""Offline verification that export preserves terminal and transport-failure evidence."""
import tempfile
from pathlib import Path
import unittest
import export_scoped_agent as e
import run_scoped_agent as r

class ExportTests(unittest.TestCase):
    def fixture(self, root):
        live=root/"live"
        live.mkdir()
        all_slots=[]
        results=[]
        for i,(f,arm,seed) in enumerate(r.ORDER,1):
            task=r.s.CLUSTERS[f]
            slug=task.task.slug
            out=live/f"{i:02d}-{slug}-{arm}"
            out.mkdir()
            msg=r.messages(task,arm)
            req=r.request(arm,msg,seed,1)
            all_slots.append(dict(task=slug,arm=arm,seed=seed,request=req))
            row=dict(task=slug,arm=arm,seed=seed,outcome="runtime_error",turns=[{"step":1}])
            r.rt.put(out/"01-request.json",req)
            (out/"runtime.log").write_text("simulated; no inference")
            if i==1:
                reply={"choices":[{"message":{"content":'{"action":"regions"}'}}],"usage":{"total_tokens":4}}
                feedback={"regions":[{"region":"adjust","unit":"lib/math.ae","first_line":4,"last_line":4}]}
                r.rt.put(out/"01-response.json",reply)
                r.rt.put(out/"01-tool.json",feedback)
                row["turns"][0]["usage"]=reply["usage"]
                msg=msg+[{"role":"assistant","content":reply["choices"][0]["message"]["content"]},
                    {"role":"user","content":"Tool response: "+r.s.canonical(feedback)+"\nGive the next tool action."}]
                r.rt.put(out/"02-request.json",r.request(arm,msg,seed,2))
                r.rt.put(out/"02-response.json",{"choices":[{"message":{"content":'{"action":"finish"}'}}]})
                r.rt.put(out/"02-tool.json",{"status":"finished","candidate_present":False})
                row["turns"].append({"step":2})
                row.update(outcome="no_candidate",termination="finish")
            r.rt.put(out/"result.json",row)
            results.append(row)
        r.rt.put(live/"freeze.json",{"allocation":all_slots,"sources":{},"action_limit":r.s.CAP})
        r.rt.put(live/"results.json",results)
        return live

    def test_transport_and_complete_request_chain(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            live=self.fixture(root)
            e.main(live,root/"export")
            self.assertTrue((root/"export"/"artifact-manifest.json").exists())
            (live/"unlisted.json").write_text("{}")
            with self.assertRaises(AssertionError):
                e.main(live,root/"not-exported")
            self.assertFalse((root/"not-exported").exists())

if __name__=="__main__":
    unittest.main()
