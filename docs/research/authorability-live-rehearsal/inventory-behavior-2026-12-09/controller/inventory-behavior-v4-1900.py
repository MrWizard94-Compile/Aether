"""Public model/rehearsal qualification: one two-file Aether behavioral task."""
from pathlib import Path
import difflib, hashlib, http.client, json, os, re, secrets, shutil, socket
import subprocess, sys, time

root, w, out = (Path(x).resolve() for x in sys.argv[1:4])
mode = sys.argv[4]
out.mkdir()
cli = root/'aether-rename-review-86b2318.exe'
server = root/'local-model/llama-b13075/llama-server.exe'
model = root/'local-model/granite-3.3-8b-instruct-Q4_K_M.gguf'
accepted = '046acab0cb161dbc703ec2d9414bb1c63913f5e8'
manifest = 'arena-inventory.project.json'
main = 'showcases/arena_inventory/main.ae'
stock = 'showcases/arena_inventory/stock.ae'
base = out/'baseline'
base.mkdir()
task = ("Change the stock total helper to return its left argument minus its right argument for valid values. "
        "The inventory app should return the second quantity minus the first one by passing the arguments "
        "to that helper in the right order. Keep the existing -6 invalid-input behavior. Alter only the "
        "two marked full statement lines, preserving indentation, function names, and all other source. "
        "Aether uses prefix arithmetic, e.g. difference 7 3, and function arguments follow call namespace.name.")
def pin(path):
    with path.open('rb') as f:
        d=hashlib.sha256()
        for chunk in iter(lambda: f.read(1048576),b''): d.update(chunk)
        return d.hexdigest()
def sha(data):
    return hashlib.sha256(data).hexdigest()
def write(name, value):
    (out/name).write_bytes(value if isinstance(value, bytes) else (json.dumps(value, sort_keys=True, indent=2)+'\n').encode())
def git_blob(name):
    return subprocess.check_output(['git','show',f'{accepted}:{name}'],cwd=w)
original = {p:git_blob(p) for p in (manifest, main, stock)}
for p, data in original.items():
    path=base/p
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)
assert pin(cli)=='fa3865ae46e30e82257085b2c0782c615545e434c840e40da2cd29025031738f'
anchors = {
    'app_statement':(main, '            yield call stock.total left right'),
    'stock_statement':(stock, '      revise result <- sum left right'),
}
authored = {'app_statement':'            yield call stock.total right left','stock_statement':'      revise result <- difference left right'}
judged = {bytes(f'{a} {b}', 'ascii'): b-a for a in range(10) for b in range(10)}
judged.update({x:-6 for x in (b'',b'7',b'7x5',b'7 5\n',b'7 x',b'10 5')})
helper_cases = [(9,2,7),(2,9,-7),(3,3,0),(0,9,-9),(-1,4,-6),(3,-1,-6)]
safe = re.compile(r' +[a-z][a-z0-9 _.:<-]{0,110}')
sys.path.insert(0,str(w/'tools/stage0'))
from forge_primitive import forge
from run_primitive import run as run_primitive
from run_text_input import run as run_text
seed = subprocess.check_output(['git','show',f'{accepted}:seed/aether_seed.aeth'],cwd=w)
write('freeze.json',{'mode': mode, 'task':task,'accepted':accepted,'source_sha256':{p:sha(b) for p,b in original.items()},
    'seed_sha256':sha(seed),'cli_sha256':pin(cli),'order':['semantic','text'],'calls_per_arm':1,
    'completion_limit_each':180,'time_cap_reply_seconds':95,'model_seed':74152,'eligible_as_heldout':False,
    'app_expected':[(b.hex(),v) for b,v in judged.items()],'direct_helper_expected':helper_cases})
def phase(label, tree, args, expect=True):
    before=time.monotonic_ns()
    try:
        p=subprocess.run(args, cwd=tree, capture_output=True,timeout=160)
    except subprocess.TimeoutExpired as e:
        write(label+'.stdout',e.stdout or b'');write(label+'.stderr',e.stderr or b'')
        write(label+'.receipt.json',{'status':'timeout','elapsed_ns':time.monotonic_ns()-before})
        raise
    write(label+'.stdout',p.stdout);write(label+'.stderr',p.stderr)
    write(label+'.receipt.json',{'status':'exit','code':p.returncode,'elapsed_ns':time.monotonic_ns()-before})
    if expect and p.returncode: raise RuntimeError(f'{label} exited {p.returncode}')
    return p
typed=phase('stock-inspection',base,[cli,'inspect-statement','--bootstrap',stock,'--weave','total','--line',anchors['stock_statement'][1].strip()],False)
(out/'stock-inspect-copy.ae').write_bytes(original[stock]+b'\n\nweave main [] -> Whole:\n  yield 0\n')
typed_copy=phase('typed-stock-copy',base,[cli,'inspect-statement','--bootstrap',out/'stock-inspect-copy.ae','--weave','total','--line',anchors['stock_statement'][1].strip()],False)
app_inspect=phase('app-inspection',base,[cli,'inspect-statement','--bootstrap',main,'--weave','main','--line',anchors['app_statement'][1].strip()],False)
def apply(changes):
    if not all(name in anchors and type(row) is str and safe.fullmatch(row) for name,row in changes.items()):
        raise ValueError('the adapter accepts only bounded complete Aether statement lines')
    modified=dict(original)
    patches=[]
    for key,value in changes.items():
        path,before=anchors[key]; old=original[path]
        if old.count((before+'\n').encode())!=1: raise ValueError('ambiguous anchor')
        if len(before)-len(before.lstrip())!=len(value)-len(value.lstrip()): raise ValueError('wrong indentation')
        offset=old.index(before.encode()+b'\n')
        if value!=before:
            modified[path]=old[:offset]+value.encode()+old[offset+len(before):]
            patches.append({'unit':path,'expected_unit_sha256':sha(old),'edits':[{'start_byte':offset,
                'end_byte':offset+len(before),'before':before,'after':value}]})
    return modified, patches
def materialize(tree, contents):
    for path in (manifest,main,stock): (tree/path).write_bytes(contents[path])
def edit(label, arm, changes):
    tree=out/(label+'-tree')
    shutil.copytree(base,tree)
    modified,patches=apply(changes)
    if not patches: raise ValueError('no edit')
    if arm=='text':
        diff=''.join(s for p in (main,stock) for s in difflib.unified_diff(
            original[p].decode().splitlines(keepends=True),modified[p].decode().splitlines(keepends=True),'a/'+p,'b/'+p))
        path=out/(label+'.diff'); path.write_bytes(diff.encode())
        phase(label+'-git-check',tree,['git','-c','core.autocrlf=false','apply','--check',path])
        phase(label+'-git-write',tree,['git','-c','core.autocrlf=false','apply',path])
    else:
        req=out/(label+'-packet.json')
        write(req.name,{'schema':'aether.project-transaction/v2','expected_project_sha256':sha(original[manifest]),'changes':patches})
        plan=json.loads(phase(label+'-plan',tree,[cli,'project','transaction-plan',manifest,req]).stdout)
        bundle_path=out/(label+'-bundle.json')
        phase(label+'-candidate',tree,[cli,'project','transaction-candidate',manifest,req,
            '--expect-plan-sha256',plan['plan_sha256'],'--output-new',bundle_path])
        bundle=json.loads(bundle_path.read_bytes())
        received={e['unit']:e['source'].encode() for e in bundle['files']}
        assert received=={p:modified[p] for p in (main,stock)}
        assert bundle['manifest'].encode()==original[manifest]
        assert all((tree/p).read_bytes()==original[p] for p in (manifest,main,stock))
        materialize(tree,{**received,manifest:bundle['manifest'].encode()})
    assert all((tree/p).read_bytes()==modified[p] for p in (manifest,main,stock))
    return tree
def catalog(main_source, library):
    units=((main,'main',main_source),(stock,'lib',library))
    return (f'aether.seed-modules/v1\nentry {main}\npackages 0\nunits 2\n'+
            ''.join(f'unit {p} {role} {len(b)}\n' for p,role,b in units)+'source\n').encode()+main_source+library
def score(label, tree):
    first=time.monotonic_ns()
    app = (tree/main).read_bytes()
    lib = (tree/stock).read_bytes()
    candidate = out/(label+'.aeth')
    phase(label+'-product',tree,[cli,'project','build',manifest,'--output',candidate])
    binary = forge(seed,catalog(app,lib),modules=True,text_input_output=True,arena_buffers_output=True)
    if binary!=candidate.read_bytes(): raise ValueError('independent app bytes differ')
    app_data=[]
    for data,expected in judged.items():
        actual,stdout=run_text(binary,object_name='inventory',data=data,arena_buffers=True)
        app_data.append({'input_hex':data.hex(),'expected':expected,'actual':actual,'stdout_hex':stdout.hex()})
    lines=[f'world helper_probe','',f'import unit "{stock}" as stock','','weave main [] -> Whole:',
           '  bind mutable failures <- 0']
    for i,(left,right,expected) in enumerate(helper_cases,1):
        lines += [f'  bind case_{i} <- call stock.total {left} {right}',
                  f'  choose less case_{i} {expected}:','    revise failures <- sum failures 1',
                  f'  choose less {expected} case_{i}:','    revise failures <- sum failures 1']
    lines += ['  yield failures','']
    probe='\n'.join(lines).encode()
    write(label+'-helper.ae',probe)
    helper=forge(seed,catalog(probe,lib),modules=True)
    helper_exit=run_primitive(helper)[0]
    row={'app':app_data,'helper_exit':helper_exit,'helper_sha256':sha(helper),'app_aeth_sha256':sha(binary),
         'pass':helper_exit==0 and all(r['expected']==r['actual'] and not r['stdout_hex'] for r in app_data),
         'elapsed_ns':time.monotonic_ns()-first}
    write(label+'-helper.aeth',helper);write(label+'-helper.ae',probe);write(label+'-score.json',row)
    return row
def authored_controls():
    out.mkdir(exist_ok=True)
    x=score('authored-text',edit('authored-text','text',authored))
    y=score('authored-semantic',edit('authored-semantic','semantic',authored))
    assert x['pass'] and y['pass'] and x['app_aeth_sha256']==y['app_aeth_sha256']
    negatives={}
    for key, changes in [('baseline',{}),('app-only',{'app_statement':authored['app_statement']}),('stock-only',{'stock_statement':authored['stock_statement']})]:
        tree=out/(key+'-control');shutil.copytree(base,tree)
        materialize(tree,apply(changes)[0])
        z=score(key+'-negative',tree)
        assert not z['pass']
        negatives[key]={'app_fail':sum(r['actual']!=r['expected'] for r in z['app']),'helper_exit':z['helper_exit']}
    write('controls.json',{'both_writers_pass':True,'app_cases':len(judged),'helper_cases':len(helper_cases),
        'negative_results':negatives,'app_aeth_sha256':x['app_aeth_sha256']})
if mode=='prepare':
    authored_controls()
    print((out/'controls.json').read_text())
    sys.exit(0)