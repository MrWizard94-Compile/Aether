import re,subprocess,sys
p=subprocess.run([sys.argv[1],"run",sys.argv[2]],capture_output=True,timeout=60)
s=re.findall(rb"exited with (-?[0-9]+)(?=\D|$)",p.stdout)
expected={"primary.aeth":b"43","probe.aeth":b"29"}[__import__("pathlib").Path(sys.argv[2]).name]
print(s)
raise SystemExit(not(p.returncode==0 and s==[expected]))
