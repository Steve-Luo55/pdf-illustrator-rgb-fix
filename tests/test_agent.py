"""Exercise the installed interface from an unrelated directory, using synthetic files."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from agent import process_one
from install_skill import install
from test_repair import fixture
from test_text_repair import line, packed


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.skill = install(self.root/"local skills")
        self.src = self.root/"A new 图.pdf"
        fixture(self.src)
        self.dest = self.root/"out"

    def cli(self, *args, code=0):
        command = [self.skill/"pdf-illustrator"] if os.name=="posix" else [sys.executable, self.skill/"agent.py"]
        run = subprocess.run([*command, *args], capture_output=True, text=True, cwd=self.root,
                             env=dict(os.environ, PDF_REPAIR_PYTHON=sys.executable))
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        result = json.loads(run.stdout)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["ok"], code==0)
        return result

    def test_doctor_usage_and_missing_file(self):
        self.assertTrue(self.cli("doctor")["rgb_ready"])
        self.assertEqual(self.cli("repair", code=2)["error"]["code"], "invalid_arguments")
        result = self.cli("inspect", "absent.pdf", code=1)
        self.assertEqual(result["results"][0]["error"]["code"], "not_found")

    def test_dry_run_is_read_only(self):
        before = self.src.read_bytes()
        plan = self.cli("repair", "--output-dir", self.dest, "--dry-run", self.src.name)
        self.assertEqual(plan["results"][0]["steps"], ["rgb"])
        self.assertEqual(plan["results"][0]["outputs"], {})
        self.assertFalse(self.dest.exists())
        self.assertEqual(before, self.src.read_bytes())

    def test_mixed_batch_and_repeat(self):
        special, ok = self.root/"unsupported.pdf", self.root/"ok.pdf"
        fixture(special, special=True)
        fixture(ok, bits=8)
        before = self.src.read_bytes()
        for op in ("inspect", "repair"):
            extra = [] if op=="inspect" else ["--output-dir", self.dest]
            result = self.cli(op, "--mode", "rgb", *extra, special, ok, self.src, code=1)
            self.assertEqual(result["results"][0]["error"]["code"], "unsupported_palette")
            self.assertEqual(result["results"][0]["inspection"]["palette_issues"][0]["fields"], ["/Decode"])
        _, skipped, success = result["results"]
        self.assertEqual(skipped["status"], "unchanged")
        self.assertEqual(skipped["inspection"]["indexed_images"], 1)
        self.assertEqual(skipped["inspection"]["rgb_candidates"], 0)
        self.assertEqual(skipped["inspection"]["indexed_by_bits"], {"8": 1})
        self.assertIn("eight_bit_indexed_preserved", skipped["warnings"])
        self.assertEqual(success["checks"], ["rgb_roundtrip"])
        saved = Path(success["outputs"]["rgb_pdf"])
        self.assertEqual(saved.parent, self.dest)
        self.assertTrue(saved.is_file())
        next_file = self.cli("repair", self.src, "--output-dir", self.dest)["results"][0]
        self.assertNotEqual(next_file["outputs"]["rgb_pdf"], str(saved))
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(self.cli("repair", saved)["results"][0]["status"], "unchanged")

    def test_rgb_is_retained_on_text_failure(self):
        with patch("agent.sys.platform", "darwin"), patch("text_repair.illustrator", side_effect=PermissionError):
            result = process_one(self.src, mode="both", output_dir=self.dest)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["error"]["code"], "permission_denied")
        self.assertEqual(result["converted_images"], 1)
        self.assertTrue(Path(result["outputs"]["rgb_pdf"]).exists())

    def test_no_illustrator_in_ordinary_inspect(self):
        pdf = PdfWriter()
        page = pdf.add_blank_page(width=100, height=100)
        paint = DecodedStreamObject()
        paint.set_data(b"0 0 m 1 2 3 4 5 6 c 5 1 m 4 2 l f")
        page[NameObject("/Contents")] = pdf._add_object(paint)
        pdf.write(self.src)
        with patch("text_repair.illustrator") as ai:
            result = process_one(self.src, preview=True)
            ai.assert_not_called()
        self.assertEqual(result["steps"], ["text"])
        self.assertEqual(result["inspection"]["outline_hints"], 1)

    def test_deep_preview_on_temporary_rgb(self):
        paths = packed([line((0,0), (1,5), (2,2))])
        def scan(folder, cfg):
            pdf = PdfReader(folder/cfg["input"])
            image = pdf.pages[0]["/Resources"]["/XObject"]["/Map"]
            self.assertEqual(image["/ColorSpace"], "/DeviceRGB")
            return [["Info","1","1","0"], ["O","C0","1","1",paths]]
        before = self.src.read_bytes()
        with patch("agent.sys.platform", "darwin"), patch("text_repair.illustrator", side_effect=scan), \
                patch("text_repair.tempfile.TemporaryDirectory", return_value=TemporaryDirectory()):
            result = process_one(self.src, preview=True, scan_text=True, output_dir=self.dest)
        self.assertEqual(result["status"], "inspected", result)
        self.assertEqual(result["text"]["matches"]["unmatched"], 1)
        self.assertEqual(result["outputs"], {})
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.src.read_bytes(), before)

    def test_reference_never_shared_between_inputs(self):
        self.cli("repair", self.src, self.src, "--reference", self.src, code=2)

    def test_install_is_idempotent_and_preserves_changes(self):
        self.assertEqual(install(self.skill.parent), self.skill)
        (self.skill/"SKILL.md").write_text("local changes")
        with self.assertRaises(FileExistsError):
            install(self.skill.parent)
        self.assertEqual((self.skill/"SKILL.md").read_text(), "local changes")
