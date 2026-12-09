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
    'seed_sha256':sha(seed),'cli_sha256':pin(cli),'order':['text','semantic'],'calls_per_arm':1,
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
caller_tool=root/'aether-call-inspection-66b3186.exe'
assert pin(caller_tool)=='d225cb3f06562766ad514825c013e322b449a4a74de5f14bddd0289665e9cfaf'
caller=phase('project-caller-inspect',base,[caller_tool,'project','inspect-call',manifest,'--line','21'])
caller_report=json.loads(caller.stdout)
assert caller_report['caller']['sourceSha256']==sha(original[main])
assert caller_report['callee']['sourceSha256']==sha(original[stock])
assert caller_report['manifestSha256']==sha(original[manifest])
assert caller_report['artifactSha256']=='04f69c330efb56ec8371a544df6f111572bb8744081494b636c3f2c48054df1a'
assert caller_report['verifiedStaticCallsFromMain']==1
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

if mode!='live':
    raise SystemExit('choose prepare or live')
import tempfile
pre=Path(sys.argv[5]).resolve()
controls=json.loads((pre/'controls.json').read_bytes())
assert controls['both_writers_pass'] and set(controls['negative_results'])=={'baseline','app-only','stock-only'}
previous=json.loads((pre/'freeze.json').read_bytes())
assert previous['source_sha256']=={p:sha(b) for p,b in original.items()}
assert previous['seed_sha256']==sha(seed) and previous['task']==task
pins={k:pin(v) for k,v in {'weights':model,'llama':server,'aether':cli}.items()}
assert pins['weights']=='77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca'
assert pins['llama']=='9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe'
assert typed_copy.returncode==0 and typed.returncode and app_inspect.returncode
t=json.loads(typed_copy.stdout)['statement']
shape={'type':'object','properties':{name:{'type':'string','maxLength':110} for name in anchors},
       'required':list(anchors),'additionalProperties':False}
items={name:{'unit':p,'line':original[p].decode().splitlines().index(line)+1,'current_body':line.strip()}
       for name,(p,line) in anchors.items()}
doc={p:'\n'.join(f'{i}: {line}' for i,line in enumerate(original[p].decode().splitlines(),1)) for p in (main,stock)}
def envelope(arm):
    fact={'task':task,'numbered_source':doc,'editable_slots':items,
          'response':'Return one JSON object with app_statement and stock_statement, complete replacement statements without indentation. The adapter preserves existing indentation.'}
    if arm=='semantic':
        value=t['value']
        fact['semantic_inspection']={'stock_statement':{'syntax_kind':t['kind'],'assignment_target':t['name'],
            'operation':value['operation'],'left_name':value['left']['name'],'right_name':value['right']['name'],
            'provenance':'real typed inspection of source-identical library body in a disposable standalone wrapper; project caller additionally uses a verified closed catalog'}}
        fact['semantic_inspection']['project_caller']={'kind':'verified static imported Whole call',
            'line':caller_report['caller']['line'],'export':caller_report['callee']['export'],
            'arguments':caller_report['arguments']}
    messages=[{'role':'system','content':'You are completing one safe local Aether programming task. Provide only a JSON object with the requested fields.'},
              {'role':'user','content':json.dumps(fact,sort_keys=True)}]
    return {'model':'local','messages':messages,'seed':74152,'temperature':0,'cache_prompt':False,
            'max_tokens':180,'stream':False,'response_format':{'type':'json_schema','json_schema':{'name':'replacement_pair','strict':True,'schema':shape}}}
packets={arm:json.dumps(envelope(arm),sort_keys=True,separators=(',',':')).encode() for arm in ('text','semantic')}
for arm, packet in packets.items():write(arm+'-request.json',packet)
write('live-admission.json',{'pins':pins,'authored_controls_sha256':pin(pre/'controls.json'),
    'request_sha256':{arm:sha(b) for arm,b in packets.items()},'order':list(packets),'no_repairs':True,
    'public_replay':True,'caller_cli_sha256':pin(caller_tool),'oracle':'independent restricted execution + product byte equality, same scorer for both candidate modes',
    'general_claim':False,'timing':'model request through judge, separate durations in receipts; no fixture setup / runner startup'})
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
key=secrets.token_hex(32)
def request(method,path,body=None,auth=True,timeout=95):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    headers={'Content-Type':'application/json'}
    if auth: headers['Authorization']='Bearer '+key
    try:
        conn.request(method,path,body=body,headers=headers)
        resp=conn.getresponse()
        return resp.status,resp.read(262145)
    finally: conn.close()
def unique(rows):
    obj={}
    for k,v in rows:
        if k in obj: raise ValueError('duplicate response key')
        obj[k]=v
    return obj
results={}
def episode(arm):
    start=time.monotonic_ns(); row={'arm':arm,'state':'transport_or_format_failure'}
    try:
        status,b=request('POST','/v1/chat/completions',packets[arm])
        write(arm+'-raw.json',b)
        row['http_status']=status
        row['reply_elapsed_ns']=time.monotonic_ns()-start
        if status!=200 or len(b)>262144: raise ValueError('reply refused')
        response=json.loads(b)
        row['usage']=response['usage']
        row['finish_reason']=response['choices'][0].get('finish_reason')
        write(arm+'-model-metrics.json',row)
        values=json.loads(response['choices'][0]['message']['content'],object_pairs_hook=unique)
        if type(values) is not dict or set(values)!=set(anchors) or not all(type(v) is str and 1<=len(v)<=110 for v in values.values()):
            raise ValueError('response needs exactly two bounded statement strings')
        write(arm+'-selected.json',values)
        replacements={}
        for name,(_,before) in anchors.items():
            if values[name]!=values[name].strip(): raise ValueError('unexpected surrounding whitespace')
            replacements[name]=' '*(len(before)-len(before.lstrip()))+values[name]
        row['state']='writer_failure'
        stamp=time.monotonic_ns()
        tree=edit(arm,arm,replacements)
        row['writer_elapsed_ns']=time.monotonic_ns()-stamp
        row['state']='judge_error'
        result=score(arm,tree)
        row['judge_elapsed_ns']=result['elapsed_ns']
        row['state']='pass' if result['pass'] else 'wrong'
        row['wrong_app_cases']=sum(x['actual']!=x['expected'] for x in result['app'])
        row['direct_helper_failed']=result['helper_exit']
        row['artifact_sha256']=result['app_aeth_sha256']
    except Exception as error:
        row['error_type']=type(error).__name__
        row['error']=str(error)
    row['elapsed_ns']=time.monotonic_ns()-start
    write(arm+'-outcome.json',row)
    return row
with tempfile.TemporaryDirectory(prefix='aether-inventory-auth-') as tmp:
    secret_file=Path(tmp)/'key'
    secret_file.write_text(key+'\n',encoding='ascii')
    with (out/'runner.out.txt').open('xb') as stdout,(out/'runner.err.txt').open('xb') as stderr:
        child=subprocess.Popen([server,'-m',model,'--host','127.0.0.1','--port',str(port),'-t','4','--parallel','1',
            '-ngl','0','-c','4096','--alias','local','--api-key-file',secret_file],cwd=server.parent,
            creationflags=subprocess.CREATE_NO_WINDOW,stdout=stdout,stderr=stderr)
        try:
            deadline=time.monotonic()+90
            while time.monotonic()<deadline and child.poll() is None:
                try:
                    code,data=request('GET','/health',timeout=2)
                    if code==200 and json.loads(data).get('status')=='ok':break
                except (OSError,ValueError,http.client.HTTPException):pass
                time.sleep(.25)
            else: raise RuntimeError('runner readiness deadline')
            status,data=request('POST','/v1/chat/completions',b'{}',auth=False)
            write('auth-control.json',{'status':status,'response':data.decode()})
            assert status==401
            secret_file.unlink()
            for arm in packets:
                results[arm]=episode(arm)
        finally:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=10)
                except subprocess.TimeoutExpired: child.kill();child.wait(timeout=10)
            write('outcome.json',{'results':results,'runner_exit':child.returncode})
for p in out.rglob('*'):
    if p.is_file(): assert key.encode() not in p.read_bytes(), p.name
print(json.dumps(results,sort_keys=True))