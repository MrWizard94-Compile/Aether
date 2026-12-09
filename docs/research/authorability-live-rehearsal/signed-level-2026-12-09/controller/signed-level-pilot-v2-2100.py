"""Public signed-input authorability pilot; immutable bounded writer + independent oracle."""
from pathlib import Path
import difflib,hashlib,http.client,json,re,secrets,shutil,socket,subprocess,sys,time
r,w,out=(Path(x).resolve() for x in sys.argv[1:4])
mode=sys.argv[4]
out.mkdir()
cli=r/'aether-bind-inspect-ba3314c.exe'
server=r/'local-model/llama-b13075/llama-server.exe'
model=r/'local-model/granite-3.3-8b-instruct-Q4_K_M.gguf'
accepted='ba3314c578e90768cfed43d8e1b751c75bcec7cc'
manifest='level-adjustment.project.json'
main='level-adjustment.ae'
stock='text.ae'
base=out/'baseline'; base.mkdir()
task=("Expand this audio level utility's accepted range to -9 through +120 dB, both inclusive. "
      "Invalid numbers must still fail, and the failure message must show the new range, "
      "using exactly the old wording and formatting apart from the limits. Preserve the "
      "successful output (including spelling of the original number), parser and newline behavior. "
      "Only the four marked lines can change. In Aether, 'less a b' is strict a < b. "
      "Respond with JSON for all four complete lines, without indentation.")
anchors={
    'parse':(main,'  bind adjustment <- call tx.parse_ascii_integer_or borrow value 99'),
    'minimum':(main,'  choose less -13 adjustment:'),
    'maximum':(main,'    choose less adjustment 13:'),
    'message':(main,r'    speak "expected one signed integer from -12 to +12 dB\n"'),
}
authored={
    'parse':anchors['parse'][1].replace('99','999'),
    'minimum':anchors['minimum'][1].replace('-13','-10'),
    'maximum':anchors['maximum'][1].replace('13','121'),
    'message':anchors['message'][1].replace('-12','-9').replace('+12','+120'),
}
allowed={
    'parse':r'bind adjustment <- call tx\.parse_ascii_integer_or borrow value -?[0-9]{1,19}',
    'minimum':r'choose less -?[0-9]{1,19} adjustment:',
    'maximum':r'choose less adjustment -?[0-9]{1,19}:',
    'message':r'speak "expected one signed integer from -?[0-9]{1,3} to \+[0-9]{1,3} dB\\n"',
}
def sha(data): return hashlib.sha256(data).hexdigest()
def pin(path):
    d=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):d.update(chunk)
    return d.hexdigest()
def write(name,value):
    (out/name).write_bytes(value if isinstance(value,bytes) else (json.dumps(value,sort_keys=True,indent=2)+'\n').encode())
def phase(label,tree,args,expect=True):
    before=time.monotonic_ns()
    try:p=subprocess.run(args,cwd=tree,capture_output=True,timeout=120)
    except subprocess.TimeoutExpired as e:
        write(label+'.stdout',e.stdout or b'');write(label+'.stderr',e.stderr or b'')
        write(label+'.receipt.json',{'status':'timeout','elapsed_ns':time.monotonic_ns()-before})
        raise
    write(label+'.stdout',p.stdout);write(label+'.stderr',p.stderr)
    write(label+'.receipt.json',{'status':'exit','code':p.returncode,'elapsed_ns':time.monotonic_ns()-before})
    if expect and p.returncode:raise RuntimeError(f'{label} exited {p.returncode}')
    return p
original={p:subprocess.check_output(['git','show',f'{accepted}:stdlib/{p}'],cwd=w) for p in (manifest,main,stock)}
for p,b in original.items():(base/p).write_bytes(b)
assert pin(cli)=='79ee696091c10df5d614806c053d26f0268557c965253e817b499a24ce40f6b1'
sys.path.insert(0,str(w/'tools/stage0'))
from forge_primitive import forge
from run_text_input import run as run_text
seed=subprocess.check_output(['git','show',f'{accepted}:seed/aether_seed.aeth'],cwd=w)
cases=[str(i).encode() for i in range(-15,130)]
cases += [b'+120',b'+121',b'-0',b'+0009',b'-0009\r\n',b'+120\r\n',b'99\n',b'-9\n',b'0\r\n',b'00120',
          b'',b'+',b'-',b'bad',b'99x',b' 1',b'1 ',b'1\n\n',b'1\n2',b'1\r',b'\n',b'9223372036854775808',
          b'-9223372036854775808',b'-9223372036854775809',b'0'*20,b'+0000000000000000001',
          '\u0661'.encode(),b'\xef\xbb\xbf1']
def expected(data):
    trimmed=data[:-2] if data.endswith(b'\r\n') else data[:-1] if data.endswith(b'\n') else data
    if re.fullmatch(rb'[+-]?[0-9]{1,19}',trimmed) and -9<=int(trimmed)<=120:
        return 0,b'accepted adjustment (dB): '+trimmed+b'\n'
    return 1,b'expected one signed integer from -9 to +120 dB\n'
order=['semantic','text']
items={name:{'line':original[p].decode().splitlines().index(line)+1,'current_body':line.strip()}
       for name,(p,line) in anchors.items()}
write('freeze.json',{'mode':mode,'task':task,'accepted':accepted,'source_sha256':{p:sha(b) for p,b in original.items()},
    'seed_sha256':sha(seed),'cli_sha256':pin(cli),'order':order,'calls_per_arm':1,'completion_limit_each':255,
    'reply_deadline_seconds':110,'model_seed':86251,'heldout':False,'anchors':items,'adapter_grammar':allowed,
    'judge_cases':[(data.hex(),expected(data)[0],expected(data)[1].hex()) for data in cases]})
def apply(changes):
    b=original[main]; spans=[]
    for key,value in changes.items():
        path,orig=anchors[key]
        assert path==main and b.count((orig+'\n').encode())==1
        if not re.fullmatch(allowed[key],value.lstrip()) or len(orig)-len(orig.lstrip())!=len(value)-len(value.lstrip()):
            raise ValueError('statement outside scoped grammar')
        off=b.index((orig+'\n').encode())
        if value!=orig:spans.append(dict(start_byte=off,end_byte=off+len(orig),before=orig,after=value))
    spans.sort(key=lambda x:x['start_byte'])
    for e in reversed(spans):b=b[:e['start_byte']]+e['after'].encode()+b[e['end_byte']:]
    return b,spans
def edit(label,arm,changes):
    tree=out/(label+'-tree');shutil.copytree(base,tree)
    candidate,spans=apply(changes)
    if not spans:raise ValueError('no edits')
    if arm=='text':
        patch=''.join(difflib.unified_diff(original[main].decode().splitlines(keepends=True),
             candidate.decode().splitlines(keepends=True),'a/'+main,'b/'+main))
        path=out/(label+'.diff');path.write_bytes(patch.encode())
        phase(label+'-git-check',tree,['git','-c','core.autocrlf=false','apply','--check',path])
        phase(label+'-git-write',tree,['git','-c','core.autocrlf=false','apply',path])
    else:
        req=out/(label+'-packet.json')
        write(req.name,{'schema':'aether.project-transaction/v2','expected_project_sha256':sha(original[manifest]),
                        'changes':[{'unit':main,'expected_unit_sha256':sha(original[main]),'edits':spans}]})
        plan=json.loads(phase(label+'-plan',tree,[cli,'project','transaction-plan',manifest,req]).stdout)
        p=out/(label+'-bundle.json')
        phase(label+'-candidate',tree,[cli,'project','transaction-candidate',manifest,req,
            '--expect-plan-sha256',plan['plan_sha256'],'--output-new',p])
        pack=json.loads(p.read_bytes())
        files={v['unit']:v['source'].encode() for v in pack['files']}
        assert files=={main:candidate,stock:original[stock]} and pack['manifest'].encode()==original[manifest]
        assert all((tree/p).read_bytes()==b for p,b in original.items())
        (tree/main).write_bytes(files[main])
    assert (tree/main).read_bytes()==candidate and (tree/stock).read_bytes()==original[stock]
    assert (tree/manifest).read_bytes()==original[manifest]
    return tree
def score(label,tree):
    started=time.monotonic_ns()
    src=(tree/main).read_bytes()
    lib=(tree/stock).read_bytes()
    output=out/(label+'.aeth')
    phase(label+'-product',tree,[cli,'project','build',manifest,'--output',output])
    c=(f'aether.seed-modules/v1\nentry {main}\npackages 0\nunits 2\n'
       f'unit {main} main {len(src)}\nunit {stock} lib {len(lib)}\nsource\n').encode()+src+lib
    raw=forge(seed,c,modules=True,text_input_output=True)
    assert raw==output.read_bytes()
    checks=[]
    for data in cases:
        got=run_text(raw,object_name='adjustment.txt',data=data)
        want=expected(data)
        checks.append({'input':data.hex(),'got':[got[0],got[1].hex()],'want':[want[0],want[1].hex()],
                       'verdict_match':got[0]==want[0],'fully_correct':got==want})
    result={'wrong_app_cases':sum(not row['fully_correct'] for row in checks),
            'wrong_verdicts':sum(not row['verdict_match'] for row in checks),'checked':len(checks),
            'app_aeth_sha256':sha(raw),'elapsed_ns':time.monotonic_ns()-started,'cases':checks}
    result['pass']=result['wrong_app_cases']==0
    write(label+'-score.json',result)
    return result
if mode=='prepare':
    pos=[score(arm,edit(arm,arm,authored)) for arm in order]
    assert all(p['pass'] for p in pos) and pos[0]['app_aeth_sha256']==pos[1]['app_aeth_sha256']
    negative={}
    for label,skip in [('baseline',tuple(anchors)),('sentinel-collision',('parse',)),('lower-off-by-old',('minimum',)),
                       ('upper-off-by-old',('maximum',)),('stale-message',('message',))]:
        tree=out/(label+'-control');shutil.copytree(base,tree)
        (tree/main).write_bytes(apply({k:v for k,v in authored.items() if k not in skip})[0])
        s=score(label,tree)
        assert not s['pass'],label
        negative[label]={k:s[k] for k in ('wrong_app_cases','wrong_verdicts')}
    write('controls.json',dict(both_writers_pass=True,app_cases=len(cases),negative_results=negative,
         app_aeth_sha256=pos[0]['app_aeth_sha256']))
    print((out/'controls.json').read_text());sys.exit(0)
assert mode=='live'
import tempfile
pre=Path(sys.argv[5]).resolve()
controls=json.loads((pre/'controls.json').read_bytes())
assert controls['both_writers_pass'] and len(controls['negative_results'])==5
before=json.loads((pre/'freeze.json').read_bytes())
now=json.loads((out/'freeze.json').read_bytes())
assert {**before,'mode':'live'}==now
pins={k:pin(v) for k,v in {'weights':model,'llama':server,'aether':cli}.items()}
assert pins['weights']=='77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca'
assert pins['llama']=='9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe'
call=json.loads(phase('actual-call-inspection',base,[cli,'project','inspect-call',manifest,'--line',str(items['parse']['line'])]).stdout)
assert call['schema']=='aether.project-call-inspection/v2' and call['caller']['sourceSha256']==sha(original[main])
assert call['callee']['sourceSha256']==sha(original[stock]) and call['manifestSha256']==sha(original[manifest])
shape={'type':'object','properties':{k:{'type':'string','maxLength':110} for k in anchors},
       'required':list(anchors),'additionalProperties':False}
doc={p:'\n'.join(f'{i}: {line}' for i,line in enumerate(original[p].decode().splitlines(),1))
     for p in (main,stock)}
def envelope(arm):
    fact={'task':task,'same_candidate_scope':items,'numbered_source':doc,
          'rules':allowed,'no_indentation':True}
    if arm=='semantic':
        fact['verified_imported_call']={'position_mapping':call['arguments'],'callee':call['callee']['export'],
                                        'binding':call['caller']['binding'],'line':call['caller']['line']}
    messages=[{'role':'system','content':'You are completing one safe local Aether programming task. Provide only JSON.'},
              {'role':'user','content':json.dumps(fact,sort_keys=True)}]
    return {'model':'local','messages':messages,'seed':86251,'temperature':0,'cache_prompt':False,
            'max_tokens':255,'stream':False,'response_format':{'type':'json_schema','json_schema':{'name':'signed_level','strict':True,'schema':shape}}}
packets={arm:json.dumps(envelope(arm),sort_keys=True,separators=(',',':')).encode() for arm in order}
for arm,packet in packets.items():write(arm+'-request.json',packet)
write('admission.json',dict(pins=pins,controls_sha256=pin(pre/'controls.json'),request_sha256={k:sha(v) for k,v in packets.items()},
    no_repair=True,order=order,scope='one public fixture; not held-out; no speed or general claim'))
# Reuse the same locally authenticated, bounded process owner as the inventory pilot.
old=(r/'inventory-caller-replay-2000.py').read_text(encoding='utf8')
tail=old[old.index('with socket.socket() as sock:'):]
tail=tail.replace('timeout=95','timeout=110').replace('response needs exactly two bounded statement strings','response needs exactly four bounded statement strings')
tail=tail.replace("row['wrong_app_cases']=sum(x['actual']!=x['expected'] for x in result['app'])\n        row['direct_helper_failed']=result['helper_exit']","row['wrong_app_cases']=result['wrong_app_cases']\n        row['wrong_verdicts']=result['wrong_verdicts']\n        row['checked']=result['checked']")
tail=tail.replace('aether-inventory-auth-','aether-level-auth-')
exec(compile(tail,'<pinned-local-runner-adapter>','exec'))
