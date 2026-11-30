"""Small, independently authored MTEF v5 fixtures. No source documents are read.

Record layout: https://rtf2latex2e.sourceforge.net/MTEF5.html
OLE container: Microsoft [MS-CFB], https://learn.microsoft.com/openspecs/windows_protocols/ms-cfb/
"""
from pathlib import Path
from struct import pack, pack_into


END = b"\0"


def line(*items: bytes) -> bytes:
    return bytes((1, 0)) + b"".join(items) + END


def char(text: str, *, prime: bool = False) -> bytes:
    face = 3 if text.isalpha() else 8 if text.isdigit() else 6
    record = pack("<BBBH", 2, int(prime), 128 + face, ord(text))
    return record + bytes((6, 0, 5, 0)) if prime else record  # EMBELL: one prime, END


def template(selector: int, variation: int, *slots: bytes) -> bytes:
    return bytes((3, 0, selector, variation, 0)) + b"".join(slots) + END


def rgb_definition(red: int, green: int, blue: int) -> bytes:
    return pack("<BB3H", 16, 0, red, green, blue)


def two_row_matrix(top: bytes, bottom: bytes) -> bytes:
    # MATRIX, options, valign, h_just=0, v_just, rows, cols, row/col partition bits
    return bytes((5, 0, 1, 0, 1, 2, 1, 0, 0)) + top + bottom + END


def write_equation(path: Path, *items: bytes) -> Path:
    """Write one real OLE container around our own inline expression."""
    body = bytes((5, 1, 0, 5, 0)) + b"PaperMakerTest\0\1" + bytes((10,)) + line(*items) + END
    # EQNOLEFILEHDR: header length, version, clipboard format, object length, reserved.
    stream = pack("<HIHI16x", 28, 0x20000, 0, len(body)) + body

    # CFB v3: sectors 0..3 are the FAT, directory, root mini stream and MiniFAT.
    # The equation occupies consecutive 64-byte mini sectors in that single root sector.
    free, eoc, fatsect = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
    count = (len(stream) + 63) // 64
    assert count <= 8
    header = bytearray(512)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    pack_into("<5H", header, 24, 0x3E, 3, 0xFFFE, 9, 6)
    pack_into("<9I", header, 40, 0, 1, 1, 0, 4096, 3, 1, eoc, 0)
    pack_into("<109I", header, 76, 0, *([free] * 108))

    def entry(name: str, kind: int, child: int, start: int, size: int) -> bytes:
        encoded = (name + "\0").encode("utf-16-le")
        return pack("<64sHBBIII36xIQ", encoded, len(encoded), kind, 1,
                    free, free, child, start, size)

    root = entry("Root Entry", 5, 1, 2, count * 64)
    equation = entry("Equation Native", 2, free, 0, len(stream))
    directory = (root + equation).ljust(512, b"\0")
    fat = pack("<128I", fatsect, eoc, eoc, eoc, *([free] * 124))
    minifat = pack("<128I", *range(1, count), eoc, *([free] * (128 - count)))
    path.write_bytes(header + fat + directory + stream.ljust(512, b"\0") + minifat)
    return path
