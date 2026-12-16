"""Render paginated Unicode message exports and reserve a PDF signature field."""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import re
from struct import unpack_from
from textwrap import wrap
from zlib import compress

SIGNATURE_BYTES = 8192
BYTE_RANGE = b"/ByteRange [0          0          0          0]"
SIGNATURE_CONTENTS = b"<" + b"0" * (SIGNATURE_BYTES * 2) + b">"


def _uint16(data: bytes, offset: int) -> int:
    return unpack_from(">H", data, offset)[0]


@dataclass(frozen=True)
class ReportMessage:
    sender: str
    receiver: str
    sent_at: str
    algorithm: str
    plaintext: str
    ciphertext: str | None


class Font:
    """Read Unicode glyph indexes and metrics from a monospace TrueType font."""

    def __init__(self, path: Path):
        self.data = path.read_bytes()
        tables = {}
        for index in range(_uint16(self.data, 4)):
            name, _, offset, size = unpack_from(">4sIII", self.data, 12 + index * 16)
            tables[name] = self.data[offset:offset + size]
        head, hhea = tables[b"head"], tables[b"hhea"]
        units = _uint16(head, 18)
        self.bbox = tuple(round(v * 1000 / units) for v in unpack_from(">hhhh", head, 36))
        self.ascent, self.descent = (round(v * 1000 / units) for v in unpack_from(">hh", hhea, 4))
        self.glyph_width = round(_uint16(tables[b"hmtx"], 0) * 1000 / units)
        self.name = self.postscript_name(tables[b"name"])
        cmap = tables[b"cmap"]
        self.format4 = b""
        self.groups: tuple[tuple[int, int, int], ...] = ()
        for index in range(_uint16(cmap, 2)):
            platform, encoding, offset = unpack_from(">HHI", cmap, 4 + 8 * index)
            if platform != 0 and (platform, encoding) not in ((3, 1), (3, 10)):
                continue
            format_code = _uint16(cmap, offset)
            if format_code == 12:
                count = unpack_from(">I", cmap, offset + 12)[0]
                self.groups = tuple(unpack_from(">III", cmap, offset + 16 + i * 12) for i in range(count))
            if format_code == 4:
                self.format4 = cmap[offset:offset + _uint16(cmap, offset + 2)]
        if not self.format4 and not self.groups:
            raise ValueError("PDF font has no Unicode mapping")
        self.last_codepoints = tuple(group[1] for group in self.groups)
        self.segments = _uint16(self.format4, 6) // 2 if self.format4 else 0
        self.segment_ends = unpack_from(f">{self.segments}H", self.format4, 14) if self.segments else ()

    @staticmethod
    def postscript_name(data: bytes) -> str:
        count, start = unpack_from(">HH", data, 2)
        for index in range(count):
            platform, _, _, name_id, length, offset = unpack_from(">HHHHHH", data, 6 + 12 * index)
            if name_id == 6:
                name = data[start + offset:start + offset + length].decode(
                    "utf-16-be" if platform in (0, 3) else "mac_roman", errors="ignore",
                )
                clean = re.sub(r"[^a-zA-Z0-9-]", "", name)
                if clean:
                    return clean
        raise ValueError("PDF font has no PostScript name")

    @lru_cache(maxsize=8192)
    def glyph(self, character: str) -> int:
        code = ord(character)
        group_index = bisect_left(self.last_codepoints, code)
        if group_index < len(self.groups):
            first, _, glyph = self.groups[group_index]
            if first <= code:
                return glyph + code - first
        index = bisect_left(self.segment_ends, code)
        if index == self.segments:
            return 0
        start = _uint16(self.format4, 16 + 2 * self.segments + 2 * index)
        if code < start:
            return 0
        delta = _uint16(self.format4, 16 + 4 * self.segments + 2 * index)
        range_offset = 16 + 6 * self.segments + 2 * index
        relative = _uint16(self.format4, range_offset)
        if relative == 0:
            return (code + delta) & 0xFFFF
        glyph = _uint16(self.format4, range_offset + relative + 2 * (code - start))
        return (glyph + delta) & 0xFFFF if glyph else 0


@lru_cache(maxsize=4)
def _load_font(path: Path | None) -> Font:
    if path is not None:
        return Font(path)
    for candidate in (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        Path("/System/Library/Fonts/Supplemental/Courier New.ttf"),
    ):
        if candidate.is_file():
            return Font(candidate)
    raise FileNotFoundError("Set PDF_FONT_PATH to a monospace TrueType font")


class Pdf:
    def __init__(self):
        self.objects: list[bytes] = []

    def object(self, data: bytes = b"") -> int:
        self.objects.append(data)
        return len(self.objects)

    def replace(self, object_id: int, data: bytes) -> None:
        self.objects[object_id - 1] = data

    def stream(self, data: bytes, attributes: bytes = b"") -> int:
        encoded = compress(data)
        return self.object(b"<< /Filter /FlateDecode /Length " + str(len(encoded)).encode() +
                           b" " + attributes + b" >>\nstream\n" + encoded + b"\nendstream")

    def finish(self, catalog: int) -> bytes:
        result = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for object_id, payload in enumerate(self.objects, 1):
            offsets.append(len(result))
            result += f"{object_id} 0 obj\n".encode() + payload + b"\nendobj\n"
        xref = len(result)
        result += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
        for offset in offsets[1:]:
            result += f"{offset:010d} 00000 n \n".encode()
        result += f"trailer\n<< /Size {len(offsets)} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(result)


def _embed_font(pdf: Pdf, font: Font, characters: dict[str, int]) -> int:
    font_file = pdf.stream(font.data, f"/Length1 {len(font.data)}".encode())
    name = font.name
    box = " ".join(map(str, font.bbox))
    descriptor = pdf.object((
        f"<< /Type /FontDescriptor /FontName /{name} /Flags 33 /FontBBox [{box}] /ItalicAngle 0 "
        f"/Ascent {font.ascent} /Descent {font.descent} /CapHeight 700 /StemV 80 /FontFile2 {font_file} 0 R >>"
    ).encode())
    mapping = pdf.stream(b"\x00\x00" + b"".join(font.glyph(char).to_bytes(2, "big") for char in characters))
    cid_font = pdf.object((
        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} "
        f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        f"/FontDescriptor {descriptor} 0 R /DW {font.glyph_width} /CIDToGIDMap {mapping} 0 R >>"
    ).encode())
    values = list(characters.items())
    unicode_map = [
        "/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /HarpUnicode def", "/CMapType 2 def",
        "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange",
    ]
    for start in range(0, len(values), 100):
        batch = values[start:start + 100]
        unicode_map.append(f"{len(batch)} beginbfchar")
        unicode_map.extend(f"<{cid:04x}> <{char.encode('utf-16-be').hex()}>" for char, cid in batch)
        unicode_map.append("endbfchar")
    unicode_map.extend(("endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"))
    mapping_id = pdf.stream("\n".join(unicode_map).encode())
    return pdf.object((
        f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H "
        f"/DescendantFonts [{cid_font} 0 R] /ToUnicode {mapping_id} 0 R >>"
    ).encode())


def _report_lines(messages: list[ReportMessage]):
    if not messages:
        yield "У этого аккаунта пока нет сообщений."
    for number, item in enumerate(messages, 1):
        yield f"{number}. {item.sent_at}   |   {item.algorithm}"
        yield f"{item.sender} → {item.receiver}"
        yield "Расшифрованный текст"
        yield from item.plaintext.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        yield "Шифротекст (Base64)"
        yield item.ciphertext or "Шифротекст отсутствует, сообщение сохранено открытым."
        yield ""


def render_report(owner: str, report_id: str, time: datetime,
                  messages: list[ReportMessage], font_path: Path | None = None) -> bytes:
    font = _load_font(font_path)

    def visible(text: str) -> str:
        return "".join(char if font.glyph(char) else f"\\u{{{ord(char):X}}}" for char in text.expandtabs(4))

    lines = []
    for line in _report_lines(messages):
        lines.extend(wrap(visible(line), width=86, replace_whitespace=False, drop_whitespace=False) or [""])
    pages = [lines[offset:offset + 47] for offset in range(0, len(lines), 47)]
    title = visible("Harp / Экспорт сообщений")
    owner_line = visible(f"Аккаунт {owner}  |  {time:%Y-%m-%d %H:%M UTC}  |  Сообщений {len(messages)}")
    meta = visible(f"Документ {report_id}")
    footers = [visible(f"Подпись Harp Document Signing · Страница {number} / {len(pages)}")
               for number in range(1, len(pages) + 1)]
    alphabet = dict.fromkeys("".join([title, owner_line, meta, *footers, *lines]))
    characters = {char: index for index, char in enumerate(alphabet, 1)}

    def text(line: str, size: int, y: int) -> bytes:
        hex_string = "".join(f"{characters[char]:04X}" for char in line)
        return f"BT /F {size} Tf 1 0 0 1 45 {y} Tm <{hex_string}> Tj ET\n".encode()

    pdf = Pdf()
    catalog, page_tree, widget = pdf.object(), pdf.object(), pdf.object()
    signature = pdf.object(
        b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached "
        b"/Name (Harp Document Signing) " + time.strftime("/M (D:%Y%m%d%H%M%SZ) ").encode() +
        BYTE_RANGE + b" /Contents " + SIGNATURE_CONTENTS + b" >>",
    )
    font_id = _embed_font(pdf, font, characters)
    page_ids = []
    for index, page in enumerate(pages):
        content = bytearray(b"0.16 0.26 0.16 rg\n")
        content += text(title, 20, 790) + text(owner_line, 9, 766) + text(meta, 9, 751)
        content += b"0.70 0.81 0.64 RG 45 737 m 550 737 l S\n0.1 0.12 0.11 rg\n"
        for line_index, line in enumerate(page):
            content += text(line, 9, 718 - 14 * line_index)
        content += b"0.34 0.42 0.36 rg\n" + text(footers[index], 8, 39)
        stream = pdf.stream(bytes(content))
        annotations = f" /Annots [{widget} 0 R]" if index == 0 else ""
        page_ids.append(pdf.object((
            f"<< /Type /Page /Parent {page_tree} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F {font_id} 0 R >> >> /Contents {stream} 0 R{annotations} >>"
        ).encode()))
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    pdf.replace(page_tree, f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode())
    pdf.replace(widget, (f"<< /Type /Annot /Subtype /Widget /FT /Sig /T (HarpSignature) "
                         f"/Rect [0 0 0 0] /F 132 /V {signature} 0 R /P {page_ids[0]} 0 R >>").encode())
    pdf.replace(catalog, (f"<< /Type /Catalog /Pages {page_tree} 0 R "
                          f"/AcroForm << /SigFlags 3 /Fields [{widget} 0 R] >> >>").encode())
    return pdf.finish(catalog)
