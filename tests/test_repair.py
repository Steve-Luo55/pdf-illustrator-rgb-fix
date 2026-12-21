"""Create all fixtures locally. No source figure or external file is needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zlib
from zipfile import ZipFile

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, ByteStringObject, DecodedStreamObject, DictionaryObject,
    EncodedStreamObject, NameObject as Name, NumberObject as Num,
)

from repair import process

WIDTH, HEIGHT = 9, 7
MASK = bytes((i * 17) % 256 for i in range(WIDTH * HEIGHT))
DRAW = b"q 90 0 0 70 5 5 cm /Map Do Q\n0 0 m 100 80 l S\n"


def attributes(**kwargs):
    return DictionaryObject({Name("/" + k): v for k, v in kwargs.items()})


def fixture(path, bits=4, special=False):
    """Use odd-width rows, PNG Sub filters and a separate 8-bit soft mask."""
    writer = PdfWriter()
    writer.pdf_header = "%PDF-1.4"
    page = writer.add_blank_page(width=100, height=80)
    size = min(5, 2**bits)
    palette = bytes([255, 255, 255, 12, 151, 130, 195, 79, 65, 40, 82, 120, 50, 10, 25][:3*size])
    raw = bytearray()
    expected = bytearray()
    for y in range(HEIGHT):
        row = bytearray((WIDTH * bits + 7) // 8)
        for x in range(WIDTH):
            i = (x + 2*y) % size
            row[x*bits//8] |= i << (8 - bits - (x*bits % 8))
            expected.extend(palette[3*i:3*i+3])
        raw.append(1)
        raw.extend((v - (row[j-1] if j else 0)) % 256 for j, v in enumerate(row))
    dims = attributes(Type=Name("/XObject"), Subtype=Name("/Image"), Width=Num(WIDTH), Height=Num(HEIGHT))
    mask = DecodedStreamObject()
    mask.update(dims)
    mask.update(attributes(ColorSpace=Name("/DeviceGray"), BitsPerComponent=Num(8)))
    mask.set_data(MASK)
    image = EncodedStreamObject()
    image.update(dims)
    image.update(attributes(
        ColorSpace=ArrayObject([Name("/Indexed"), Name("/DeviceRGB"), Num(size-1), ByteStringObject(palette)]),
        BitsPerComponent=Num(bits), SMask=writer._add_object(mask), Filter=Name("/FlateDecode"),
        DecodeParms=attributes(Predictor=Num(10), Columns=Num(WIDTH), Colors=Num(1), BitsPerComponent=Num(bits)),
    ))
    image._data = zlib.compress(raw)
    if special:
        image[Name("/Decode")] = ArrayObject([Num(0), Num(1)])
    page[Name("/Resources")] = attributes(XObject=attributes(Map=writer._add_object(image)))
    drawing = DecodedStreamObject()
    drawing.set_data(DRAW)
    page[Name("/Contents")] = writer._add_object(drawing)
    writer.write(path)
    return bytes(expected)


class TestRepair(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "示例 1.pdf"
        self.dest = self.src.with_name("示例 1_AI_RGB.pdf")

    def test_palette_and_mask(self):
        for bits in (1, 2, 4):
            with self.subTest(bits=bits):
                expected = fixture(self.src, bits)
                before = self.src.read_bytes()
                process(self.src)
                page = PdfReader(self.dest).pages[0]
                image = page["/Resources"]["/XObject"]["/Map"]
                self.assertEqual(image["/ColorSpace"], "/DeviceRGB")
                self.assertEqual(image["/BitsPerComponent"], 8)
                self.assertEqual(image.get_data(), expected)
                self.assertEqual(image["/SMask"].get_data(), MASK)
                self.assertEqual(page.get_contents().get_data(), DRAW)
                self.assertEqual(before, self.src.read_bytes())
                self.dest.unlink()

    def test_no_overwrite_or_repeat(self):
        fixture(self.src)
        self.dest.write_bytes(b"existing")
        process(self.src)
        self.assertEqual(self.dest.read_bytes(), b"existing")
        second = self.src.with_name("示例 1_AI_RGB_2.pdf")
        self.assertTrue(second.exists())
        process(second)
        self.assertEqual(len(list(self.src.parent.iterdir())), 3)

    def test_eight_bit_untouched(self):
        fixture(self.src, 8)
        process(self.src)
        self.assertFalse(self.dest.exists())

    def test_special_decode_rejected(self):
        fixture(self.src, special=True)
        with self.assertRaises(ValueError):
            process(self.src)
        self.assertFalse(self.dest.exists())

    def test_mac_zip_contains_same_engine(self):
        root = Path(__file__).resolve().parents[1]
        with ZipFile(root / "macos/PDF-Illustrator-RGB-Fix.zip") as archive:
            self.assertIsNone(archive.testzip())
            for file in ("repair.py", "text_repair.py", "illustrator.jsx"):
                self.assertEqual(archive.read("PDF 图文修复.app/Contents/Resources/" + file),
                                 (root / file).read_bytes())


if __name__ == "__main__":
    unittest.main()
