"""Exercise the shipped host-plus-import application through the product CLI."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "stdlib" / "level-adjustment.project.json"


def test_application(cli):
    with TemporaryDirectory(prefix="aether-level-adjustment-") as temp:
        root = Path(temp)
        artifact = root / "level-adjustment.aeth"
        inputs = root / "input"
        inputs.mkdir()
        setting = inputs / "adjustment.txt"

        def run(*args):
            return subprocess.run([cli, *map(str, args)], capture_output=True,
                                  text=True, encoding="utf-8", timeout=45)

        built = run("project", "build", PROJECT, "--output", artifact)
        assert built.returncode == 0 and artifact.is_file(), built
        setting.write_bytes(b"-12\r\n")
        denied = run("run", artifact)
        assert denied.returncode != 0 and "AE-HOST-003" in denied.stderr, denied
        assert "accepted adjustment" not in denied.stdout, denied
        for payload, shown in ((b"-12\r\n", "-12"), (b"+12\n", "+12"),
                               (b"0", "0"), (b"-0", "-0")):
            setting.write_bytes(payload)
            result = run("run", artifact, "--grant-read", inputs)
            assert result.returncode == 0, result
            assert f"accepted adjustment (dB): {shown}\n" in result.stdout, result
            assert "exited with 0" in result.stdout, result

        for payload in (b"-13", b"+13", b"1\r", b"1\n\n", b"1\n2",
                        b"", b" 1", "１２".encode(), b"9223372036854775808"):
            setting.write_bytes(payload)
            result = run("run", artifact, "--grant-read", inputs)
            # 'run' reports the guest's Whole rather than returning it to the shell.
            assert result.returncode == 0, result
            assert "expected one signed integer" in result.stdout, result
            assert "exited with 1" in result.stdout, result
            assert "accepted adjustment" not in result.stdout, result

        # Relocation must not legitimize an originally misplaced host declaration.
        mutant = root / "mutant"
        mutant.mkdir()
        manifest = json.loads(PROJECT.read_bytes())
        (mutant / PROJECT.name).write_text(json.dumps(manifest), encoding="utf-8")
        shutil.copyfile(PROJECT.parent / "text.ae", mutant / "text.ae")
        entry = (PROJECT.parent / "level-adjustment.ae").read_text(encoding="utf-8")
        host = "host weave read_text [borrow path: Text] -> Text\n"
        assert entry.count(host) == 1
        (mutant / "level-adjustment.ae").write_text(
            entry.replace(host, "") + "\n" + host, encoding="utf-8")
        absent = mutant / "invalid.aeth"
        late = run("project", "build", mutant / PROJECT.name, "--output", absent)
        assert late.returncode != 0 and not absent.exists(), late

    print("PASS: signed file input, exact guest results, denied grant, rejected late host declaration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aether", type=Path, required=True)
    test_application(str(parser.parse_args().aether.resolve(strict=True)))
