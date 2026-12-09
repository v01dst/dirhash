import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import dirhash
from dirhash import build_manifest, parse_manifest, verify


class TestDirhash(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "tree"
        (self.root / "sub").mkdir(parents=True)
        (self.root / "a.txt").write_text("alpha", encoding="utf-8")
        (self.root / "sub" / "b.txt").write_text("beta", encoding="utf-8")
        (self.root / "debug.log").write_text("noise", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_manifest_skips_ignored(self):
        manifest = build_manifest(self.root, ignore=["*.log"])
        self.assertEqual(sorted(manifest["files"]), ["a.txt", "sub/b.txt"])
        self.assertEqual(manifest["files"]["a.txt"]["size"], 5)

    def test_verify_clean_then_changes(self):
        manifest = build_manifest(self.root)
        clean = verify(self.root, manifest)
        self.assertEqual(clean["modified"], [])
        self.assertEqual(clean["missing"], [])
        self.assertEqual(clean["added"], [])

        (self.root / "a.txt").write_text("tampered", encoding="utf-8")
        (self.root / "sub" / "b.txt").unlink()
        (self.root / "extra.txt").write_text("new", encoding="utf-8")
        result = verify(self.root, manifest)
        self.assertEqual(result["modified"], ["a.txt"])
        self.assertEqual(result["missing"], ["sub/b.txt"])
        self.assertEqual(result["added"], ["extra.txt"])

    def test_verify_no_added(self):
        manifest = build_manifest(self.root)
        (self.root / "extra.txt").write_text("new", encoding="utf-8")
        self.assertEqual(verify(self.root, manifest, check_added=False)["added"], [])

    def test_text_roundtrip(self):
        manifest = build_manifest(self.root)
        parsed = parse_manifest(dirhash.manifest_to_text(manifest))
        self.assertEqual(parsed["algo"], "sha256")
        self.assertEqual(parsed["files"]["a.txt"]["hash"], manifest["files"]["a.txt"]["hash"])
        self.assertEqual(verify(self.root, parsed)["modified"], [])

    def test_bad_algo_and_root(self):
        with self.assertRaises(ValueError):
            build_manifest(self.root, algo="not-a-hash")
        with self.assertRaises(NotADirectoryError):
            build_manifest(self.root / "missing")

    def test_hidden_files_excluded_by_default(self):
        (self.root / ".secret").write_text("s", encoding="utf-8")
        manifest = build_manifest(self.root)
        self.assertNotIn(".secret", manifest["files"])
        self.assertEqual(verify(self.root, manifest)["added"], [])

    def test_cli_verify_json(self):
        import io as _io
        from contextlib import redirect_stdout as _rs
        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = Path(tmp) / "M"
            with _rs(_io.StringIO()):
                dirhash.main(["create", str(self.root), "--out", str(manifest_path)])
            (self.root / "a.txt").write_text("changed", encoding="utf-8")
            out = _io.StringIO()
            with _rs(out):
                rc = dirhash.main(["verify", str(self.root), "--manifest",
                                   str(manifest_path), "--format", "json"])
            self.assertEqual(rc, 1)
            payload = __import__("json").loads(out.getvalue())
            self.assertEqual(payload["modified"], ["a.txt"])

    def test_cli_create_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = Path(tmp) / "MANIFEST"
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(dirhash.main(
                    ["create", str(self.root), "--out", str(manifest_path)]), 0)
            self.assertTrue(manifest_path.exists())
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(dirhash.main(
                    ["verify", str(self.root), "--manifest", str(manifest_path)]), 0)
            self.assertIn("OK", out.getvalue())

            (self.root / "a.txt").write_text("changed", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(dirhash.main(
                    ["verify", str(self.root), "--manifest", str(manifest_path)]), 1)
            self.assertIn("MODIFIED a.txt", out.getvalue())


if __name__ == "__main__":
    unittest.main()
