"""Positive archived evidence and fail-closed mutations for its reader."""
from base64 import b64decode, encodebytes
from io import BytesIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
import warnings
from zipfile import ZipFile

from verify_archive import DUPLICATES, ROOT, digest, verify


class PublishedArchive(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in (*DUPLICATES["live"], "live-evidence-index.json", "live-evidence.zip.b64"):
            shutil.copyfile(ROOT / name, self.root / name)
        self.index = self.root / "live-evidence-index.json"
        self.wire = self.root / "live-evidence.zip.b64"

    def mutate_index(self, change):
        index = json.loads(self.index.read_bytes())
        change(index)
        self.index.write_text(json.dumps(index), encoding="utf-8")

    def repack(self, transform):
        packed = BytesIO()
        with ZipFile(BytesIO(b64decode(self.wire.read_bytes()))) as original:
            files = [(i.filename, original.read(i)) for i in original.infolist()]
        with ZipFile(packed, "w") as archive:
            for name, data in transform(files):
                archive.writestr(name, data)
        self.wire.write_bytes(encodebytes(packed.getvalue()))
        self.mutate_index(lambda obj: obj.update(archive_sha256=digest(packed.getvalue())))

    def test_both_published_archives(self):
        for mode, expected in (("offline", (156, 9)), ("live", (70, 3))):
            with self.subTest(mode=mode):
                result = verify(ROOT, mode)
                self.assertEqual((result["files"], result["redacted"]), expected)

    def test_wrong_archive_digest(self):
        self.mutate_index(lambda obj: obj.update(archive_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "archive digest mismatch"):
            verify(self.root, "live")

    def test_member_digest_detects_same_size_tamper_after_repack(self):
        def tamper(files):
            return [(n, b"!" + b[1:] if n == "run/outcomes.json" else b) for n, b in files]
        self.repack(tamper)
        with self.assertRaisesRegex(ValueError, "published member digest mismatch"):
            verify(self.root, "live")

    def test_duplicate_archive_member_refused(self):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
            self.repack(lambda files: files + [files[0]])
        with self.assertRaisesRegex(ValueError, "archive members differ"):
            verify(self.root, "live")

    def test_summary_drift(self):
        (self.root / "outcomes.json").write_bytes(b"{}\n")
        with self.assertRaisesRegex(ValueError, "published summary differs"):
            verify(self.root, "live")

    def test_duplicate_index_member_refused(self):
        self.mutate_index(lambda obj: obj["files"].append(obj["files"][0]))
        with self.assertRaisesRegex(ValueError, "invalid or duplicate member receipt"):
            verify(self.root, "live")

    def test_wrong_original_size_for_unmasked_member(self):
        self.mutate_index(lambda obj: obj["files"][0].update(bytes=0))
        with self.assertRaisesRegex(ValueError, "invalid member metadata"):
            verify(self.root, "live")


if __name__ == "__main__":
    unittest.main()
