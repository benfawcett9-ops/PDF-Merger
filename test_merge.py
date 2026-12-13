"""Offline smoke tests for the Windows build. Uses generated inputs only."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter

from merge_core import (
    inspect_document, merge_documents, page_labels, parse_pages, source_bookmarks,
)
from save_folder import SaveFolder


class MergeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "Report.pdf"
        writer = PdfWriter()
        for width in (100, 200, 300):
            writer.add_blank_page(width, 400)
        writer.write(self.source)
        writer.close()
        self.doc = inspect_document(self.source)
        self.out = self.folder / "Result.pdf"

    def test_mixed_merge(self):
        picture = self.folder / "Photo.png"
        Image.new("RGB", (120, 60), "navy").save(picture)
        docs = [replace(self.doc, selected=parse_pages("3, 1", 3)),
                inspect_document(picture)]
        merge_documents(docs, self.out, bookmarks=source_bookmarks(page_labels(docs)))
        reader = PdfReader(self.out)
        self.assertEqual(len(reader.pages), 3)
        self.assertEqual([p.mediabox.width for p in reader.pages[:2]], [300, 100])
        self.assertEqual([reader.get_destination_page_number(b) for b in reader.outline], [0, 2])
        self.assertEqual(len(PdfReader(self.source).pages), 3)

    def test_rotation_and_no_overwrite(self):
        merge_documents([self.doc], self.out, page_order=[1], rotations=[90])
        self.assertEqual(PdfReader(self.out).pages[0].rotation, 90)
        before = self.out.read_bytes()
        with self.assertRaises(FileExistsError):
            merge_documents([self.doc], self.out)
        self.assertEqual(before, self.out.read_bytes())

    def test_invalid_ranges(self):
        for text in ("0", "4", "2,2", "1-3,2"):
            with self.assertRaises(ValueError):
                parse_pages(text, 3)
        with self.assertRaisesRegex(ValueError, "Page 1 is included more than once"):
            parse_pages("1, 1", 3)
        with self.assertRaisesRegex(ValueError, "Page 2 is included more than once"):
            parse_pages("2, 2", 3)

    def test_jpeg_stays_compact_and_respects_exif(self):
        photo = self.folder / "Phone.jpg"
        # Gradient/patterned RGB image so raw Flate would be much larger than JPEG.
        img = Image.effect_noise((900, 600), 60).convert("RGB")
        img.save(photo, format="JPEG", quality=85)
        jpg_size = photo.stat().st_size

        out_normal = self.folder / "NormalPhoto.pdf"
        merge_documents([inspect_document(photo)], out_normal)
        self.assertLess(out_normal.stat().st_size, jpg_size * 1.5 + 4096)
        page = PdfReader(out_normal).pages[0]
        self.assertGreater(float(page.mediabox.width), float(page.mediabox.height))

        # EXIF Orientation=6 (90° CW): landscape pixels should become portrait page.
        rotated = self.folder / "PhoneRotated.jpg"
        exif = img.getexif()
        exif[274] = 6
        img.save(rotated, format="JPEG", quality=85, exif=exif)
        out_rot = self.folder / "RotatedPhoto.pdf"
        merge_documents([inspect_document(rotated)], out_rot)
        self.assertLess(out_rot.stat().st_size, rotated.stat().st_size * 2.5 + 4096)
        rpage = PdfReader(out_rot).pages[0]
        self.assertGreater(float(rpage.mediabox.height), float(rpage.mediabox.width))

        # Motion-photo style trailing video bytes should be stripped from PDF output.
        motion = self.folder / "Motion.jpg"
        motion.write_bytes(photo.read_bytes() + b"\x00\x00\x00\x18ftypmp42" + (b"V" * 400_000))
        out_motion = self.folder / "MotionPhoto.pdf"
        merge_documents([inspect_document(motion)], out_motion)
        self.assertLess(out_motion.stat().st_size, jpg_size * 2.5 + 8192)

    def test_folder_survives_restart(self):
        settings = self.folder / "settings.txt"
        directory = self.folder / "Exports"
        directory.mkdir()
        self.assertTrue(SaveFolder(settings).remember(directory / "test.pdf"))
        self.assertEqual(SaveFolder(settings).initial([self.doc]), directory)
