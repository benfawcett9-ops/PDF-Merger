"""Read-only inputs; verified, non-overwriting Windows output."""

import hashlib
import io
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def open_picture(data):
    with Image.open(io.BytesIO(data)) as source:
        if source.format not in {"JPEG", "MPO", "PNG"}:
            raise ValueError("Use a JPG or PNG picture.")
        if source.format != "MPO" and getattr(source, "n_frames", 1) != 1:
            raise ValueError(
                "Animated pictures are not supported. Use a still JPG or PNG."
            )
        if source.format == "MPO":
            source.seek(0)
        source.load()
        oriented = ImageOps.exif_transpose(source)
        # A white background makes transparent screenshots predictable in a PDF.
        rgba = oriented.convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        return Image.alpha_composite(background, rgba).convert("RGB")


def _has_motion_tail(data):
    head = data[:65536]
    tail = data[-65536:] if len(data) > 65536 else data
    return (
        b"MotionPhoto" in head
        or b"MicroVideo" in head
        or b"ftyp" in tail
        or not data.rstrip(b"\x00").endswith(b"\xff\xd9")
    )


def _jpeg_payload(data):
    """Return (jpeg_bytes, width, height, color_space) for JPEG/MPO inputs, or None."""
    with Image.open(io.BytesIO(data)) as source:
        if source.format not in {"JPEG", "MPO"}:
            return None
        if source.format != "MPO" and getattr(source, "n_frames", 1) != 1:
            raise ValueError(
                "Animated pictures are not supported. Use a still JPG or PNG."
            )
        if source.format == "MPO":
            source.seek(0)
        source.load()
        orientation = source.getexif().get(274, 1)
        if (
            source.format == "JPEG"
            and orientation in (None, 1)
            and source.mode in ("RGB", "L")
            and not _has_motion_tail(data)
        ):
            width, height = source.size
            space = "/DeviceGray" if source.mode == "L" else "/DeviceRGB"
            return data, width, height, space
        oriented = ImageOps.exif_transpose(source)
        if oriented.mode not in ("RGB", "L"):
            oriented = oriented.convert("RGB")
        buf = io.BytesIO()
        oriented.save(buf, format="JPEG", quality=92, optimize=True)
        space = "/DeviceGray" if oriented.mode == "L" else "/DeviceRGB"
        return buf.getvalue(), oriented.width, oriented.height, space


def picture_pdf(picture, jpeg=None):
    """Keep every pixel; use a page with exactly the picture's aspect ratio."""
    if jpeg is not None:
        jpeg_bytes, width, height, color_space = jpeg
    else:
        width, height = picture.size
        color_space = "/DeviceRGB"
    scale = 842.0 / max(width, height)
    page_width, page_height = width * scale, height * scale
    writer = PdfWriter()
    page = writer.add_blank_page(width=page_width, height=page_height)
    pixels = DecodedStreamObject()
    if jpeg is not None:
        pixels.set_data(jpeg_bytes)
        pixels.update({NameObject("/Filter"): NameObject("/DCTDecode")})
    else:
        pixels.set_data(picture.tobytes())
        pixels = pixels.flate_encode()
    pixels.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(width),
            NameObject("/Height"): NumberObject(height),
            NameObject("/ColorSpace"): NameObject(color_space),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/XObject"): DictionaryObject(
                {NameObject("/Picture"): writer._add_object(pixels)}
            )
        }
    )
    content = DecodedStreamObject()
    content.set_data(
        f"q {page_width:.10f} 0 0 {page_height:.10f} 0 0 cm /Picture Do Q".encode(
            "ascii"
        )
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    stream = io.BytesIO()
    writer.write(stream)
    writer.close()
    stream.seek(0)
    return PdfReader(stream)


def _picture_pdf_from_bytes(data):
    jpeg = _jpeg_payload(data)
    if jpeg is not None:
        return picture_pdf(None, jpeg=jpeg)
    with open_picture(data) as picture:
        return picture_pdf(picture)


@dataclass(frozen=True)
class Document:
    path: str
    pages: int
    digest: str
    size: int = 0
    selected: tuple[int, ...] | None = None
    image_data: bytes | None = field(default=None, repr=False)

    @property
    def indices(self):
        return range(self.pages) if self.selected is None else self.selected


def parse_pages(text, total):
    """Convert user-facing 1-based ranges to unique zero-based page indices."""
    if text.strip().casefold() in ("", "all"):
        return None
    pages = []
    seen = set()
    for token in text.split(","):
        match = re.fullmatch(r"\s*([0-9]{1,9})\s*(?:[-–]\s*([0-9]{1,9})\s*)?", token)
        if not match:
            raise ValueError("Enter page numbers or ranges, for example 1-3, 5.")
        start = int(match[1])
        end = int(match[2] or match[1])
        if not (1 <= start <= total and 1 <= end <= total):
            raise ValueError(f"Use page numbers from 1 to {total:,}.")
        step = 1 if start <= end else -1
        for number in range(start - 1, end - 1 + step, step):
            if number in seen:
                raise ValueError(f"Page {number + 1} is included more than once.")
            pages.append(number)
            seen.add(number)
    return None if pages == list(range(total)) else tuple(pages)


def format_pages(selected):
    if selected is None:
        return ""
    pieces = []
    i = 0
    while i < len(selected):
        j = i
        if i + 1 < len(selected) and abs(selected[i + 1] - selected[i]) == 1:
            step = selected[i + 1] - selected[i]
            while j + 1 < len(selected) and selected[j + 1] - selected[j] == step:
                j += 1
        pieces.append(str(selected[i] + 1) + (f"-{selected[j] + 1}" if j > i else ""))
        i = j + 1
    return ", ".join(pieces)


def clipboard_document(image, number):
    output = io.BytesIO()
    image.convert("RGBA").save(output, format="PNG")
    data = output.getvalue()
    return Document(
        f"Pasted image {number}.png",
        1,
        hashlib.sha256(data).hexdigest(),
        len(data),
        image_data=data,
    )


def page_labels(docs):
    return [
        (Path(doc.path).name, p + 1, i)
        for i, doc in enumerate(docs)
        for p in doc.indices
    ]


def source_bookmarks(labels, order=None):
    """Point to the first surviving page of each source in final output order."""
    seen = set()
    items = []
    for offset, index in enumerate(range(len(labels)) if order is None else order):
        name, _, source = labels[index]
        if source not in seen:
            items.append((Path(name).stem, offset))
            seen.add(source)
    return items


def preview_bytes(document):
    data = (
        document.image_data
        if document.image_data is not None
        else Path(document.path).read_bytes()
    )
    if hashlib.sha256(data).hexdigest() != document.digest:
        raise ValueError("This file has changed. Remove it and add it again.")
    if Path(document.path).suffix.lower() in IMAGE_EXTENSIONS:
        return _picture_pdf_from_bytes(data).stream.getvalue()
    return data


def read_pdf(path):
    data = Path(path).read_bytes()
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("Password-protected PDF. Use an unlocked copy.")
    if not len(reader.pages):
        raise ValueError("This PDF has no pages.")
    return reader, hashlib.sha256(data).hexdigest()


def inspect_pdf(path):
    path = str(Path(path).resolve())
    if Path(path).suffix.lower() != ".pdf":
        raise ValueError("Only PDF files can be added.")
    reader, digest = read_pdf(path)
    return Document(path, len(reader.pages), digest, Path(path).stat().st_size)


def inspect_document(path):
    path = str(Path(path).resolve())
    if Path(path).suffix.lower() == ".pdf":
        return inspect_pdf(path)
    if Path(path).suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("Add a PDF, JPG or PNG file.")
    data = Path(path).read_bytes()
    with open_picture(data):
        pass
    return Document(path, 1, hashlib.sha256(data).hexdigest(), len(data))


def merge_documents(
    documents,
    destination,
    progress=lambda message: None,
    page_order=None,
    rotations=None,
    bookmarks=(),
):
    if not documents:
        raise ValueError("Add at least one PDF or picture.")
    if page_order is not None and (
        len(documents) != 1
        or not page_order
        or any(
            type(i) is not int or i < 0 or i >= documents[0].pages for i in page_order
        )
    ):
        raise ValueError("Invalid page arrangement.")
    expected = (
        len(page_order)
        if page_order is not None
        else sum(len(d.indices) for d in documents)
    )
    if rotations is not None and (
        len(rotations) != expected or any(r not in (0, 90, 180, 270) for r in rotations)
    ):
        raise ValueError("Invalid page rotation.")
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(
            "Choose a new filename. Existing files are never overwritten."
        )
    if any(
        os.path.normcase(d.path) == os.path.normcase(str(destination))
        for d in documents
    ):
        raise ValueError("The destination must be separate from every source PDF.")
    if os.name != "nt":
        raise RuntimeError("This build is for Windows.")
    writer = PdfWriter()
    temporary = None
    try:
        for index, document in enumerate(documents, 1):
            progress(f"Merging file {index} of {len(documents)}…")
            if Path(document.path).suffix.lower() in IMAGE_EXTENSIONS:
                data = (
                    document.image_data
                    if document.image_data is not None
                    else Path(document.path).read_bytes()
                )
                digest = hashlib.sha256(data).hexdigest()
                reader = _picture_pdf_from_bytes(data)
            else:
                reader, digest = read_pdf(document.path)
            if digest != document.digest:
                raise ValueError(
                    f"{Path(document.path).name} changed after it was added. Remove it and add it again."
                )
            # Prefix existing fields in memory. Adding an indirect form parent
            # to a lazy reader can reuse an as-yet-unread content stream ID.
            form = reader.root_object.get("/AcroForm")
            if (
                len(documents) > 1
                and form
                and isinstance(form.get_object(), DictionaryObject)
            ):
                fields = form.get_object().get("/Fields")
                for item in fields.get_object() if fields else ():
                    obj = item.get_object()
                    if isinstance(obj, DictionaryObject) and "/T" in obj:
                        obj[NameObject("/T")] = TextStringObject(
                            f"pdf{index}_{obj['/T']}"
                        )
            pages = page_order
            if pages is None and document.selected is not None:
                pages = list(document.selected)
            writer.append(reader, pages=pages)
        for title, page in bookmarks:
            writer.add_outline_item(title, page)
        if rotations:
            for page, degrees in zip(writer.pages, rotations):
                if degrees:
                    page.rotate(degrees)
        progress("Writing the new PDF…")
        fd, temporary = tempfile.mkstemp(
            prefix=".pdf-merger-", suffix=".tmp", dir=destination.parent
        )
        with os.fdopen(fd, "wb") as stream:
            writer.write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        progress("Checking the new PDF…")
        with open(temporary, "rb") as stream:
            if len(PdfReader(stream).pages) != expected:
                raise ValueError(
                    "Output verification failed. No merged file was saved."
                )
        # Windows rename fails if destination exists, including a competing new file.
        os.rename(temporary, destination)
        temporary = None
    finally:
        writer.close()
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return str(destination)
