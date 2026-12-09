"""Paired local prompt-size transport qualification. No editor, model benchmark, or network inference."""
from pathlib import Path
import hashlib,http.client,json,secrets,socket,subprocess,sys,tempfile,time
r,out=(Path(s).resolve() for s in sys.argv[1:])
out.mkdir()
def pin(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def write(name,value):
    (out/name).write_bytes(value if isinstance(value,bytes) else (json.dumps(value,indent=2,sort_keys=True)+'\n').encode())
model=r/'local-model/granite-3.3-8b-instruct-Q4_K_M.gguf'
server=r/'local-model/llama-b13075/llama-server.exe'
pins={'weights':pin(model),'runner':pin(server)}
assert pins=={'weights':'77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca',
               'runner':'9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe'}
prior=r/'signed-level-model-2100/text-request.json'
envelope=json.loads(json.loads(prior.read_bytes())['messages'][1]['content'])
source=envelope['numbered_source']
marker=envelope['same_candidate_scope']['parse']['current_body']
assert marker=='bind adjustment <- call tx.parse_ascii_integer_or borrow value 99'
task=('Read the marked Aether statement. Return only a JSON object with three strings: '
      'binding (the name immediately after bind), callee (the qualified name immediately after call), '
      'and fallback (the final written literal, as a string). Do not modify code.')
expected={'binding':'adjustment','callee':'tx.parse_ascii_integer_or','fallback':'99'}
schema={'type':'object','properties':{k:{'type':'string'} for k in expected},'required':list(expected),'additionalProperties':False}
order=(('short-a',False),('full-a',True),('full-b',True),('short-b',False))
packets={}
for label,isfull in order:
    info={'task':task,'marked_statement':marker}
    if isfull:info['project_sources_for_context']=source
    packet={'model':'local','messages':[{'role':'user','content':json.dumps(info,sort_keys=True)}],
        'seed':94233,'temperature':0,'cache_prompt':False,'max_tokens':64,'stream':False,
        'response_format':{'type':'json_schema','json_schema':{'name':'read_call','strict':True,'schema':schema}}}
    packets[label]=json.dumps(packet,sort_keys=True,separators=(',',':')).encode()
    write(label+'-request.json',packets[label])
write('freeze.json',{'purpose':'unscored local transport/latency qualification, publicly exposed source',
    'prior_prompt_sha256':pin(prior),'pins':pins,'order':[label for label,_ in order],'expected':expected,
    'reply_socket_deadline_s':160,'cap_output_tokens':64,'retries':0,
    'request_sha256':{k:hashlib.sha256(v).hexdigest() for k,v in packets.items()}})
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
key=secrets.token_hex(32)
def request(method,path,body=None,auth=True,timeout=160):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    heads={'Content-Type':'application/json'}
    if auth:heads['Authorization']='Bearer '+key
    try:
        conn.request(method,path,body=body,headers=heads)
        response=conn.getresponse()
        return response.status,response.read(262145)
    finally:conn.close()
def episode(label):
    start=time.monotonic_ns(); item={'name':label,'state':'transport_failure'}
    try:
        code,body=request('POST','/v1/chat/completions',packets[label])
        write(label+'-raw.json',body)
        item['status']=code
        if code!=200 or len(body)>262144:raise ValueError('response bounds')
        item['state']='format_failure'
        data=json.loads(body); item['usage']=data['usage'];item['timings']=data.get('timings')
        actual=json.loads(data['choices'][0]['message']['content'])
        write(label+'-selected.json',actual)
        item['state']='pass' if actual==expected else 'wrong'
    except Exception as e:item.update(error_type=type(e).__name__,error=str(e))
    item['elapsed_ns']=time.monotonic_ns()-start
    write(label+'-outcome.json',item)
    return item
results={}
with tempfile.TemporaryDirectory(prefix='aether-size-auth-') as tmp:
    secret_file=Path(tmp)/'key';secret_file.write_text(key+'\n',encoding='ascii')
    with (out/'runner.out.txt').open('xb') as stdout,(out/'runner.err.txt').open('xb') as stderr:
        child=subprocess.Popen([server,'-m',model,'--host','127.0.0.1','--port',str(port),'-t','4','--parallel','1',
             '-ngl','0','-c','4096','--alias','local','--api-key-file',secret_file],cwd=server.parent,
             creationflags=subprocess.CREATE_NO_WINDOW,stdout=stdout,stderr=stderr)
        try:
            deadline=time.monotonic()+90
            while time.monotonic()<deadline and child.poll() is None:
                try:
                    c,data=request('GET','/health',timeout=2)
                    if c==200 and json.loads(data).get('status')=='ok':break
                except (OSError,ValueError,http.client.HTTPException):pass
                time.sleep(.25)
            else:raise RuntimeError('runner readiness deadline')
            status,data=request('POST','/v1/chat/completions',b'{}',False)
            write('auth-control.json',{'status':status,'response':data.decode()});assert status==401
            secret_file.unlink()
            for label,_ in order:results[label]=episode(label)
        finally:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
            write('outcome.json',{'results':results,'runner_exit':child.returncode})
for f in out.rglob('*'):
    if f.is_file():assert key.encode() not in f.read_bytes(),f.name
print(json.dumps(results,sort_keys=True))
