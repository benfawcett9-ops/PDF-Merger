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

    def test_folder_survives_restart(self):
        settings = self.folder / "settings.txt"
        directory = self.folder / "Exports"
        directory.mkdir()
        self.assertTrue(SaveFolder(settings).remember(directory / "test.pdf"))
        self.assertEqual(SaveFolder(settings).initial([self.doc]), directory)
