from pathlib import Path
import hashlib, shutil, sys
r=Path(sys.argv[1])
old=r/'inventory-behavior-live-1900.py'
new=r/'inventory-caller-replay-2000.py'
exe=r/'workspace-edit-1230-cargo/debug/aether.exe'
pinned=r/'aether-call-inspection-66b3186.exe'
assert hashlib.sha256(exe.read_bytes()).hexdigest()=='d225cb3f06562766ad514825c013e322b449a4a74de5f14bddd0289665e9cfaf'
assert not pinned.exists()
shutil.copyfile(exe,pinned)
s=old.read_text(encoding='utf8')
a=s.index('def apply(changes)')
s=s[:a]+'''caller_tool=root/'aether-call-inspection-66b3186.exe'
assert pin(caller_tool)=='d225cb3f06562766ad514825c013e322b449a4a74de5f14bddd0289665e9cfaf'
caller=phase('project-caller-inspect',base,[caller_tool,'project','inspect-call',manifest,'--line','21'])
caller_report=json.loads(caller.stdout)
assert caller_report['caller']['sourceSha256']==sha(original[main])
assert caller_report['callee']['sourceSha256']==sha(original[stock])
assert caller_report['manifestSha256']==sha(original[manifest])
assert caller_report['artifactSha256']=='04f69c330efb56ec8371a544df6f111572bb8744081494b636c3f2c48054df1a'
assert caller_report['verifiedStaticCallsFromMain']==1
'''+s[a:]
s=s.replace("['semantic','text']","['text','semantic']").replace("in ('semantic','text')","in ('text','semantic')")
s=s.replace("    messages=[",'''        fact['semantic_inspection']['project_caller']={'kind':'verified static imported Whole call',
            'line':caller_report['caller']['line'],'export':caller_report['callee']['export'],
            'arguments':caller_report['arguments']}
    messages=[''')
s=s.replace("'oracle':'independent", "'public_replay':True,'caller_cli_sha256':pin(caller_tool),'oracle':'independent")
s=s.replace('app uses the same text view because the importer needs a closed catalog','project caller additionally uses a verified closed catalog')
with new.open('x',encoding='utf8',newline='\n') as f:f.write(s)
