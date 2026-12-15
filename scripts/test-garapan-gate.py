#!/usr/bin/env python3
"""Gate Garapan v1.1: bucket API cocok dengan klasifikasi SQL + kontrak lama hidup."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:3112"


def cookie() -> str:
    env = Path("./.env.local")
    pin = [re.match(r"\s*APP_PIN\s*=\s*(.+)", l).group(1).strip().strip('"').strip("'") for l in env.open() if re.match(r"\s*APP_PIN\s*=", l)][0]
    epoch = (ROOT / "data/auth-epoch").read_text().strip()
    return hashlib.sha256(f"at:{pin}:{epoch}".encode()).hexdigest()[:32]


def api(path: str, tok: str) -> dict:
    req = urllib.request.Request(BASE + path, headers={"Cookie": f"at_auth={tok}"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def expected() -> dict[str, int]:
    db = sqlite3.connect(ROOT / "data/airdrop.db")
    out: dict[str, int] = {}
    for status, mode, rec in db.execute(
        """SELECT p.status, p.mode,
                  EXISTS(SELECT 1 FROM tasks t WHERE t.project_id=p.id
                         AND (t.kind='cron' OR t.freq IN ('daily','weekly')))
           FROM projects p"""
    ):
        b = ("arsip" if status == "arsip" else "selesai" if status == "done"
             else "fase" if mode == "staged" else "harian" if (mode == "daily" or (not mode and rec)) else "sekali")
        out[b] = out.get(b, 0) + 1
    return out


def main() -> int:
    tok = cookie()
    exp = expected()
    got = api("/api/projects?bucket=harian", tok)["counts"]
    ok, bad = [], []

    def chk(name: str, cond: bool, detail: str = "") -> None:
        (ok if cond else bad).append(f"{name} {detail}")

    chk("counts==sql", {k: v for k, v in got.items() if v} == exp, str({k: v for k, v in got.items() if v}))

    for b in ("harian", "sekali", "fase", "selesai", "arsip"):
        d = api(f"/api/projects?bucket={b}", tok)["projects"]
        chk(f"bucket.{b}.only", all(p.get("bucket") == b for p in d), f"n={len(d)}")
        chk(f"bucket.{b}.count", len(d) == exp.get(b, 0), f"{len(d)} vs {exp.get(b, 0)}")

    old = api("/api/projects?status=active", tok)["projects"]
    chk("kontrak.status=active", len(old) == sum(v for k, v in exp.items() if k in ("harian", "sekali", "fase")), f"n={len(old)}")

    fase = api("/api/projects?bucket=fase", tok)["projects"]
    tz = next((p for p in fase if p["id"] == 12), None)
    chk("tzer0.fase", bool(tz) and bool(tz.get("phase")), str(tz and tz.get("phase")))

    # B2: project done/arsip tanpa task manual → all_done=true + done_ratio="selesai"
    done = api("/api/projects?bucket=selesai", tok)["projects"]
    no_task = [p for p in done if not p["tasks"]]
    chk("b2.selesai.notask.all_done", all(p.get("all_done") is True for p in no_task),
        f"n={len(no_task)} {[(p['id'], p.get('done_ratio'), p.get('all_done')) for p in no_task]}")
    chk("b2.selesai.notask.done_ratio", all(p.get("done_ratio") == "selesai" for p in no_task),
        f"n={len(no_task)}")

    print("== GARAPAN GATE ==")
    for x in bad:
        print(" ✗", x)
    print(f"{len(ok)} lulus / {len(bad)} gagal")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
