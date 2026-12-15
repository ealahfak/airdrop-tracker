#!/usr/bin/python3
"""SHIM — file ini BUKAN implementasi lagi (30 Nov 2026).

Dulu ada dua salinan: `scripts/digest.py` (versi F2 lama, 41 baris) dan
`~/.hermes/scripts/hat-digest.py` (versi live yang dipakai cron hat-digest).
Yang dijalankan cron SELALU yang di ~/.hermes/scripts — salinan di repo jadi
basi tanpa ada yang sadar. Sekarang file ini cuma meneruskan ke versi live,
supaya tidak ada dua kebenaran.

Kalau perlu ubah digest: edit ./scripts/hat-digest.py.
"""
import os
import runpy
import sys

LIVE = "./scripts/hat-digest.py"
if not os.path.exists(LIVE):
    sys.exit(f"🚨 shim: {LIVE} tidak ada — digest live hilang")
runpy.run_path(LIVE, run_name="__main__")
