"""Historical/new signed input and independent stage-0 boundary parity."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

root, cli, out = (Path(p).resolve() for p in sys.argv[1:])
out.mkdir()
sys.path.insert(0, str(root / "tools/stage0"))
from forge_primitive import forge
from run_primitive import run as run_pure
from run_text_input import run

base = "f7ca57fc51417d6bead42962229830cad20eccb3"
seed = (root / "seed/aether_seed.aeth").read_bytes()
sha = lambda data: hashlib.sha256(data).hexdigest()
units = ("level-adjustment.ae", "text.ae", "whole.ae")


def compile_case(names, loader, entry, host):
    items = [(name, "main" if name == entry else "lib", loader(name)) for name in names]
    header = f"aether.seed-modules/v1\nentry {entry}\npackages 0\nunits {len(items)}\n"
    header += "".join(f'unit {name} {role} {len(data.decode("utf-8"))}\n' for name, role, data in items)
    return forge(seed, (header + "source\n").encode("ascii") +
                 b"".join(data for _, _, data in items), modules=True, text_input_output=host)


def old_source(name):
    return subprocess.check_output(["git", "show", f"{base}:stdlib/{name}"], cwd=root)


def source(name):
    return (root / "stdlib" / name).read_bytes()


old = compile_case(units, old_source, units[0], True)
new = compile_case(units, source, units[0], True)
assert old != new
product = out / "level.aeth"
proc = subprocess.run([cli, "project", "build", root / "stdlib/level-adjustment.project.json",
                       "--output", product], cwd=root, capture_output=True, timeout=120)
(out / "build.stdout").write_bytes(proc.stdout)
(out / "build.stderr").write_bytes(proc.stderr)
assert proc.returncode == 0 and product.read_bytes() == new
bases = [str(n).encode() for n in range(-16, 17)]
bases += [b"", b"+00", b"-0", b"00012", b"+12", b"\r", b"01  ", b"\t7", b"1\n2"]
bases += [s.encode() for s in ("é", "１２", "8\u2028", "١٢", "😊")]
tails = (b"", b"\n", b"\r\n", b"\r", b"\n\n", b"\r\n\r\n", b"\r\r\n", b"\n\r")
checks = []
for data in sorted({b + t for b in bases for t in tails}):
    trimmed = data[:-2] if data.endswith(b"\r\n") else data[:-1] if data.endswith(b"\n") else data
    if re.fullmatch(rb"[+-]?[0-9]{1,19}", trimmed) and -12 <= int(trimmed) <= 12:
        expected = 0, b"accepted adjustment (dB): " + trimmed + b"\n"
    else:
        expected = 1, b"expected one signed integer from -12 to +12 dB\n"
    prev = run(old, object_name="adjustment.txt", data=data)
    after = run(new, object_name="adjustment.txt", data=data)
    assert prev == expected == after, (data, prev, after, expected)
    checks.append({"input_hex": data.hex(), "exit": after[0], "stdout_hex": after[1].hex()})

test = ("import_integer_test.ae", "text.ae")
original = compile_case(test, source, test[0], False)
assert run_pure(original)[0] == 0
text_source = source("text.ae")
needle = b"        choose same cr 13:\n"
assert text_source.count(needle) == 1
mutant = text_source.replace(needle, b"        choose same cr 12:\n")
bad = compile_case(test, lambda name: mutant if name == "text.ae" else source(name), test[0], False)
failures = run_pure(bad)[0]
assert failures == 4, failures
report = {"base": base, "seed_sha256": sha(seed), "product_cli_sha256": sha(cli.read_bytes()),
          "before_aeth_sha256": sha(old), "after_aeth_sha256": sha(new),
          "normal_product_and_python_stage0_bytes_equal": True, "input_cases": len(checks),
          "crlf_mutant_failures": failures, "cross_unit_line_ending_cases": 11,
          "results": checks}
(out / "receipt.json").write_bytes((json.dumps(report, indent=2, sort_keys=True) + "\n").encode("ascii"))
print(json.dumps({k: v for k, v in report.items() if k != "results"}, sort_keys=True))
