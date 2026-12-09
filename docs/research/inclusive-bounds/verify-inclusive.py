"""Compare the unchanged public application behavior across the inclusive-range refactor."""
from pathlib import Path
import hashlib,json,re,subprocess,sys
w,cli,out,record=map(Path,sys.argv[1:])
out.mkdir()
sys.path.insert(0,str(w/'tools/stage0'))
from forge_primitive import forge
from run_text_input import run
from run_primitive import run as run_pure
seed=(w/'seed/aether_seed.aeth').read_bytes()
sha=lambda b:hashlib.sha256(b).hexdigest()
base='ecf11de2133a92fe41383cfb30bc7f031c87b351'
def artifact(names,source,entry,host=True):
    xs=[(name,'main' if name==entry else 'lib',source(name)) for name in names]
    header=f'aether.seed-modules/v1\nentry {entry}\npackages 0\nunits {len(xs)}\n'
    header+=''.join(f'unit {name} {role} {len(data)}\n' for name,role,data in xs)+'source\n'
    return forge(seed,header.encode()+b''.join(data for _,_,data in xs),modules=True,text_input_output=host)
def from_git(name):
    return subprocess.check_output(['git','show',f'{base}:stdlib/{name}'],cwd=w)
old=artifact(['level-adjustment.ae','text.ae'],from_git,'level-adjustment.ae')
new=artifact(['level-adjustment.ae','text.ae','whole.ae'],lambda p:(w/'stdlib'/p).read_bytes(),'level-adjustment.ae')
assert old!=new
p=out/'inclusive-app.aeth'
result=subprocess.run([cli,'project','build',w/'stdlib/level-adjustment.project.json','--output',p],
                      cwd=w,capture_output=True,timeout=120)
(out/'product.stdout').write_bytes(result.stdout);(out/'product.stderr').write_bytes(result.stderr)
assert result.returncode==0 and p.read_bytes()==new,result.stderr
old_results=[]
for payload,_,_ in json.loads(record.read_bytes())['judge_cases']:
    data=bytes.fromhex(payload)
    trimmed=data[:-2] if data.endswith(b'\r\n') else data[:-1] if data.endswith(b'\n') else data
    valid=bool(re.fullmatch(rb'[+-]?[0-9]{1,19}',trimmed)) and -12<=int(trimmed)<=12
    wanted=(0,b'accepted adjustment (dB): '+trimmed+b'\n') if valid else (1,b'expected one signed integer from -12 to +12 dB\n')
    a=run(old,object_name='adjustment.txt',data=data)
    b=run(new,object_name='adjustment.txt',data=data)
    assert wanted==a==b,(payload,a,b)
    old_results.append({'input':payload,'code':a[0],'stdout':a[1].hex()})
source=(w/'stdlib/whole.ae').read_bytes()
def check(changed):
    raw=artifact(['import_whole_test.ae','whole.ae'],lambda k:changed if k=='whole.ae' else (w/'stdlib'/k).read_bytes(),
                 'import_whole_test.ae',host=False)
    return run_pure(raw)[0]
assert check(source)==0
mutant=source.replace(b'choose less value lower:',b'choose less value lower:\n    revise inside <- 0\n  choose same value lower:')
assert mutant!=source
failed=check(mutant)
assert failed>0
receipt={'historical_source_base':base,'input_count':len(old_results),'seed_sha256':sha(seed),'old_sha256':sha(old),
         'new_sha256':sha(new),'product_independent_equal':True,'cross_unit_range_checks':10,
         'exclusive_lower_mutant_failure_count':failed,'cli_sha256':sha(cli.read_bytes()),'results':old_results}
(out/'receipt.json').write_bytes((json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode())
print(json.dumps({k:v for k,v in receipt.items() if k!='results'}))
