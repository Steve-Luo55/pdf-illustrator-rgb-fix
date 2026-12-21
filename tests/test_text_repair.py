"""Synthetic curves only. No Illustrator installation or research data needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfWriter

from text_repair import (Glyph, align, parse, plan, prepare, recognize, same_shape,
                         save_results, verify)


def line(*xy):
    return tuple((x, y)*3 for x, y in xy)


def shift(path, x, y=0):
    return tuple(tuple(v+(x if n%2 == 0 else y) for n, v in enumerate(pt)) for pt in path)


def packed(paths):
    return ";".join(",".join(str(v) for pt in path for v in pt) for path in paths)


class TextTests(unittest.TestCase):
    def setUp(self):
        self.left = line((100,200), (124,238), (135,200))
        self.right = line((100,200), (130,200), (130,241), (100,241))
        self.font = {
            "A": Glyph("A", 40, (self.left,)),
            "B": Glyph("B", 32, (self.right,)),
            " ": Glyph(" ", 16, ()),
        }
        self.paths = (shift(self.right,56), self.left)
        self.raw = packed(self.paths)
        self.target = ["O", "C0", "20", "80", self.raw]

    def test_spacing_and_size(self):
        self.assertEqual(recognize(self.paths, self.font), [("A B", 64)])
        small = tuple(tuple(tuple(x/8 for x in pt) for pt in path) for path in self.paths)
        self.assertEqual(recognize(small, self.font), [("A B", 8)])
        self.assertEqual(recognize((shift(self.right, 45), self.left), self.font), [])

    def test_geometry_checks_handles_and_direction(self):
        first = self.left[0]
        modified = (first[:4]+(110,210), *self.left[1:])
        self.assertFalse(same_shape((self.left,), (modified,)))
        self.assertFalse(same_shape((self.left,), (self.left[::-1],)))
        self.assertTrue(same_shape((self.left,), (self.left[1:]+self.left[:1],)))
        self.assertEqual(parse(packed([self.left+(first,)])), (self.left,))
        self.assertTrue(align((self.left,), (shift(self.left, 18, -7),), False))

    def test_conflicting_reference_text_skipped(self):
        refs = [dict(text=s, font="Test", size=64) for s in ("µm", "μm")]
        sample = lambda i: ["R", "0", str(i), "0", self.raw]
        jobs, notes, _ = plan([self.target, sample(0), sample(1)], {"refs":refs})
        self.assertFalse(jobs)
        self.assertIn("多种", notes[0])
        jobs, _, _ = plan([self.target, sample(1)], {"refs":refs})
        self.assertEqual(jobs[0]["text"], "μm")

    def test_irrelevant_drawing_skipped(self):
        jobs, notes, _ = plan([self.target], {})
        self.assertFalse(jobs)
        self.assertIn("保留", notes[0])

    def test_both_reopened_files_required(self):
        before = ["Info","2","1","0"]
        after = ["Info","3","1","0"]
        data = [before,after,after]+[[k,"C0",self.raw] for k in ("Before","AI","PDF")]
        args = ([before], [dict(key="C0")], {"C0":(20,80,self.paths)})
        verify(data, *args)
        with self.assertRaises(ValueError):
            verify(data[:-1], *args)
        data[-1][-1] = packed([shift(p,1) for p in self.paths])
        with self.assertRaises(ValueError):
            verify(data, *args)

    def test_output_directory_never_overwritten(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            target = root/"Drawing 1.pdf"
            target.write_bytes(b"source")
            (root/"Drawing 1_editable").mkdir()
            save_results(target, root, [], [])
            self.assertEqual(target.read_bytes(), b"source")
            self.assertEqual([p.name for p in (root/"Drawing 1_editable_2").iterdir()], ["review.txt"])

    def test_refuse_multipage(self):
        with TemporaryDirectory() as name:
            path = Path(name)/"two.pdf"
            w = PdfWriter()
            for _ in range(2):
                w.add_blank_page(width=200, height=200)
            w.write(path)
            with self.assertRaisesRegex(ValueError, "单页"):
                prepare(path)
