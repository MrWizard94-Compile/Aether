"""Smoke-check the study's shared syntax reference with Aether's CLI."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

def verify(exe, reference):
    raw=reference.read_bytes()
    matches=re.findall(rb"(?:^|\n)\x60\x60\x60aether\n(.*?)\n\x60\x60\x60(?:\n|$)", raw,re.S)
    if len(matches)!=1:
        raise ValueError("expected exactly one executable example")
    with tempfile.TemporaryDirectory() as t:
        d=Path(t)
        source=d/"reference.ae"
        source.write_bytes(matches[0]+b"\n")
        def call(*args):
            return subprocess.run([str(exe),*args],cwd=d,text=True,capture_output=True,check=True,timeout=90)
        call("check",str(source))
        call("compile",str(source),"--output","reference.aeth")
        result=call("run","reference.aeth")
        if not re.search(r" exited with 32(?:\r?\n|$)",result.stdout):
            raise ValueError("executable reference returned an unexpected result")
    print("Shared reference SHA-256:",hashlib.sha256(raw).hexdigest(),"verified exit 32")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--aether",type=Path,required=True)
    p.add_argument("--reference",type=Path,default=Path(__file__).with_name("authoring-language-reference.md"))
    q=p.parse_args()
    verify(q.aether.resolve(strict=True),q.reference.resolve())
