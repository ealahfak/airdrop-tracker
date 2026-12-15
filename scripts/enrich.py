#!/usr/bin/python3
"""SHIM — file ini BUKAN implementasi lagi (30 Nov 2026).

Dulu ada dua salinan: `scripts/enrich.py` (repo, 158 baris, punya blok project
opsi D) dan `~/.hermes/scripts/hat-enrich.py` (live, dipakai cron hat-enrich,
punya mark job_ok + model default yang hidup). Cron SELALU menjalankan yang di
~/.hermes/scripts, jadi fitur opsi D di repo tidak pernah jalan — dua kebenaran
yang saling meniadakan.

Sekarang keduanya sudah DIGABUNG ke ./scripts/hat-enrich.py
(mark job_ok + blok project + breaker), dan file ini cuma meneruskan ke sana.

Kalau perlu ubah enrichment: edit ./scripts/hat-enrich.py.
"""
import os
import runpy
import sys

LIVE = "./scripts/hat-enrich.py"
if not os.path.exists(LIVE):
    sys.exit(f"🚨 shim: {LIVE} tidak ada — enrichment live hilang")
runpy.run_path(LIVE, run_name="__main__")
