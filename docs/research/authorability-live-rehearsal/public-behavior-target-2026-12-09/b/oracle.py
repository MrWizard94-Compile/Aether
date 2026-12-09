import re,subprocess,sys
p=subprocess.run([sys.argv[1],"run",sys.argv[2]],capture_output=True,timeout=60)
s=re.findall(rb"exited with (-?[0-9]+)(?=\D|$)",p.stdout)
expected=sys.argv[3].encode("ascii")
print(s)
raise SystemExit(not(p.returncode==0 and s==[expected]))
