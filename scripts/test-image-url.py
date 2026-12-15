#!/usr/bin/python3
"""Uji image_data_url(): screenshot → data URL JPEG kecil; non-gambar → tetap ada output.

Bukti penting: payload 495 KB tidak boleh dikirim mentah (gateway menolak base64 besar).
"""
import base64
import importlib.util
import struct
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILDER = ROOT / "scripts" / "hat-build-template.py"


def png(w: int, h: int, rgb: tuple) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def load():
    spec = importlib.util.spec_from_file_location("hb", BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    hb = load()
    tmp = Path(tempfile.mkdtemp(prefix="imgurl-"))
    src = tmp / "shot.png"
    # Noise (bukan warna solid): meniru screenshot ~500 KB; JPEG harus jauh lebih kecil.
    import random
    rnd = random.Random(7)
    raw = b"".join(b"\x00" + bytes(rnd.randrange(256) for _ in range(1400 * 3)) for _ in range(900))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    big = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1400, 900, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    src.write_bytes(big)

    url = hb.image_data_url(str(src))
    ok_prefix = url.startswith("data:image/jpeg;base64,")
    size = len(url)
    ok_small = size < len(base64.b64encode(big))  # lebih kecil dari PNG mentah
    raw = base64.b64decode(url.split(",", 1)[1])
    ok_jpeg = raw[:2] == b"\xff\xd8"
    good = ok_prefix and ok_small and ok_jpeg
    print(f"{'PASS' if good else 'FAIL'} kompresi: prefix_jpeg={ok_prefix} lebih_kecil={ok_small} "
          f"({len(big)}B → {size}B) jpeg_magic={ok_jpeg}")

    bad = tmp / "bukan.png"
    bad.write_bytes(b"bukan gambar")
    fallback = hb.image_data_url(str(bad))
    good2 = fallback.startswith("data:image/png;base64,")
    print(f"{'PASS' if good2 else 'FAIL'} fallback non-gambar → prefix png: {fallback[:30]}")

    print("HASIL:", "LOLOS (2 kasus)" if (good and good2) else "GAGAL")
    return 0 if (good and good2) else 1


if __name__ == "__main__":
    sys.exit(main())
