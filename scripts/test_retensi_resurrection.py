#!/usr/bin/python3
"""Gate F0-A: retensi harus KONVERGEN terhadap poll.

Bug asli (terbukti live 30 Nov): retensi menghapus pesan >7 hari, lalu poll
(limit 20) menarik SELURUH riwayat chat kecil dan INSERT ... ON CONFLICT DO
UPDATE menulis ulang `date` lama → baris hidup lagi 5 menit kemudian.

Gate ini menguji DUA hal sekaligus:
  A. perilaku  — simulasi poll BARU (dengan guard window) tidak menanam ulang
  B. sumber    — tgUser.ts benar-benar memuat guard + tidak meng-update `date`

Kalau salah satu gagal → exit 1.

Jalankan: /usr/bin/python3 scripts/test_retensi_resurrection.py
"""
import datetime
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(".")
DB = ROOT / "data/airdrop.db"
TGUSER = ROOT / "src/lib/tgUser.ts"
RETENSI = ROOT / "src/lib/retensi.ts"
RETENSI_HARI = 7
POLL_LIMIT = 20  # tgUser.pollChats(limitPerChat = 20)


def iso(days_ago: float) -> str:
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def check_source() -> list:
    """B. Verifikasi guard ada di sumber — bukan cuma di test."""
    errs = []
    if not TGUSER.exists():
        return [f"tgUser.ts tidak ada di {TGUSER}"]
    src = TGUSER.read_text()

    if "RETENSI_MS" not in src:
        errs.append("tgUser.ts: import RETENSI_MS tidak ada")
    if not re.search(r"if \(date\.getTime\(\) < Date\.now\(\) - RETENSI_MS\) continue;", src):
        errs.append("tgUser.ts: guard window `date.getTime() < Date.now() - RETENSI_MS` tidak ada")

    m = re.search(r"ON CONFLICT\(chat, msg_id\) DO UPDATE SET ([^\"\n]+)", src)
    if not m:
        errs.append("tgUser.ts: klausa ON CONFLICT DO UPDATE tidak ditemukan")
    elif re.search(r"\bdate\s*=", m.group(1)):
        errs.append(f"tgUser.ts: DO UPDATE masih menulis `date` → {m.group(1).strip()}")

    if not RETENSI.exists():
        errs.append(f"lib/retensi.ts tidak ada di {RETENSI}")
    else:
        r = RETENSI.read_text()
        if "RETENSI_HARI = 7" not in r:
            errs.append("lib/retensi.ts: RETENSI_HARI bukan 7")
    return errs


def check_behaviour() -> list:
    """A. Simulasi: retensi → poll BARU → tidak ada baris di luar window."""
    errs = []
    if not DB.exists():
        return [f"SKIP: DB tidak ada di {DB}"]

    tmp = Path(tempfile.mkdtemp(prefix="retensi-")) / "t.db"
    try:
        src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp)
        src.backup(dst)
        src.close()
        cur = dst.cursor()
        cutoff = iso(RETENSI_HARI)

        # langkah 1 — retensi
        cur.execute("DELETE FROM messages WHERE date < ?", (cutoff,))
        dihapus = cur.rowcount
        sisa = cur.execute("SELECT COUNT(*) FROM messages WHERE date < ?", (cutoff,)).fetchone()[0]
        print(f"1. retensi: cutoff={cutoff} terhapus={dihapus} sisa_di_luar_window={sisa}")
        if sisa:
            errs.append(f"retensi menyisakan {sisa} baris di luar window")

        # langkah 2 — poll BARU: hanya menulis pesan dalam window (guard tgUser.ts)
        asli = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        chats = [r[0] for r in asli.execute("SELECT DISTINCT chat FROM messages")]
        ditulis = dilewati = 0
        for chat in chats:
            rows = asli.execute(
                "SELECT msg_id, text, date, reactions, replies FROM messages "
                "WHERE chat=? ORDER BY date DESC LIMIT ?", (chat, POLL_LIMIT)).fetchall()
            for msg_id, text, date, rea, rep in rows:
                # cermin guard: `if (date.getTime() < Date.now() - RETENSI_MS) continue;`
                if date < cutoff:
                    dilewati += 1
                    continue
                cur.execute(
                    "INSERT INTO messages (chat, msg_id, text, date, reactions, replies) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(chat, msg_id) DO UPDATE SET "
                    "reactions=excluded.reactions, replies=excluded.replies",
                    (chat, msg_id, text, date, rea, rep))
                ditulis += 1
        asli.close()
        dst.commit()

        bocor = cur.execute(
            "SELECT chat, COUNT(*), MIN(date) FROM messages WHERE date < ? GROUP BY chat",
            (cutoff,)).fetchall()
        total = sum(r[1] for r in bocor)
        print(f"2. poll: {ditulis} ditulis, {dilewati} dilewati guard ({len(chats)} chat x limit {POLL_LIMIT})")
        print(f"3. baris > {RETENSI_HARI} hari yang HIDUP LAGI: {total}")
        for chat, n, mn in bocor:
            print(f"   - {chat}: {n} baris, tertua {mn}")
        if total:
            errs.append(f"{total} baris menyeberang kebijakan retensi")
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)
    return errs


def main() -> int:
    print("=== A. PERILAKU ===")
    errs = check_behaviour()
    print("\n=== B. SUMBER ===")
    src_errs = check_source()
    for e in src_errs:
        print(f"  ✗ {e}")
    if not src_errs:
        print("  ✓ guard window + DO UPDATE tanpa `date` + satu sumber RETENSI_HARI")

    errs += src_errs
    print()
    if errs:
        print("VERDICT: GAGAL")
        for e in errs:
            print(f"  - {e}")
        return 1
    print("VERDICT: LULUS — retensi konvergen, guard terpasang di sumber.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
