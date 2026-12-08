"""Generate the exploratory focused-view runner from the pinned, archived pilot runner."""
from pathlib import Path
import hashlib,sys
base,target=map(Path,sys.argv[1:])
data=base.read_bytes()
s=data.decode("utf-8")
def replace(old,new):
    global s
    if s.count(old)!=1:
        raise ValueError("base runner changed")
    s=s.replace(old,new)
a=s.index("def corpus():")
b=s.index("def load_bench",a)
s=s[:a]+'''def corpus():
    for i, amount in enumerate((6, 8, 7)):
        x, y = i+2, i+12
        src = f"""world focused_nested_{i}

weave adjust [mode: Whole, level: Whole] -> Whole:
  bind mutable value <- 1
  choose same mode {x}:
    choose same level {y}:
      revise value <- 1
    otherwise:
      revise value <- 1
  otherwise:
    revise value <- 1
  yield value

weave main [] -> Whole:
  bind a <- call adjust {x} {y}
  bind b <- call adjust {x} 0
  bind c <- call adjust 0 0
  bind p <- product a 16
  bind q <- product b 4
  bind score <- sum p q
  yield sum score c
"""
        idx=(6,8,10)[i]
        condition=(f"only when mode equals {x} and level equals {y}",
                   f"only when mode equals {x} and level does not equal {y}",
                   f"only when mode does not equal {x}")[i]
        yield (f"nested-{i+1}","nested-branch",src,
               f"In adjust change the assignment to value {condition} from 1 to {amount}. Leave all else unchanged.",
               idx,amount,21+(amount-1)*(16,4,1)[i])
    for i, amount in enumerate((9, 5, 8)):
        target=("pack_input","unpack_input","finish_input")[i]
        src = f"""world focused_route_{i}

weave pack_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave unpack_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave finish_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave main [] -> Whole:
  bind written <- call pack_input
  bind read <- call unpack_input
  bind done <- call finish_input
  bind a <- product written 16
  bind b <- product read 4
  bind partial <- sum a b
  yield sum partial done
"""
        yield (f"route-{i+1}","multi-weave",src,
               f"Change the assignment to value in {target} from 1 to {amount}. Do not touch the other weaves.",
               (4,9,14)[i],amount,21+(amount-1)*(16,4,1)[i])

'''+s[b:]
replace("import hashlib\n","import hashlib\nimport itertools\n")
replace('    for i,(key,family,src,instruction,site,amount,expected) in enumerate(tasks):\n        # Explicit counterbalancing of order, including within each family.\n        seen = sum(t["family"] == family for t in plan)\n        arm_order = ["plain", "semantic"] if seen % 2 == 0 else ["semantic", "plain"]',
'''    # One of the six possible arm orders per task; each arm appears twice in each position.
    orders = list(itertools.permutations(("plain","semantic","focused")))
    rng.shuffle(orders)
    for i,(key,family,src,instruction,site,amount,expected) in enumerate(tasks):
        arm_order = orders[i]''')
replace('exploratory two-arm pilot, not the four-arm preregistration','exploratory three-arm focused-view pilot, not the four-arm preregistration')
replace('                if arm=="semantic":','                if arm in ("semantic","focused"):')
replace('                    prompt+="\\n\\nUse the AST id as target. AST view:\\n"+json.dumps(views,separators=(",",":"))',
'''                    if arm == "semantic":
                        rendered = json.dumps(views,separators=(",",":"))
                    else:
                        # Same AST targets and condition data, compact presentation.
                        def edge_fmt(step):
                            if "edge" in step:
                                return {"body":"body","whenDim":"else","whenBright":"then"}[step["edge"]]
                            cond = step["test"] or {}
                            left,right = cond.get("left",{}),cond.get("right",{})
                            return f"{step['kind']} {left.get('name',left.get('value','?'))} {cond.get('operation','?')} {right.get('name',right.get('value','?'))}"
                        rendered = "\\n".join(f"{v['id']} : line {v['line']} : " +
                            " > ".join(edge_fmt(e) for e in v["inside"] if e.get("edge") not in ("body","weaves"))
                            for v in views)
                    prompt+="\\n\\nUse the AST id as target. AST view:\\n"+rendered''')
target.write_bytes(s.encode("utf-8"))
print("base",hashlib.sha256(data).hexdigest())
