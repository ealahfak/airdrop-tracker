// Backfill links_json: hitung ulang dari messages.text dengan screener versi BARU
// (extractLinks regex + primaryFirst). Hanya kolom links_json yang disentuh —
// nama, tier, status, body, created_at TIDAK berubah.
//
// Pakai: tsx scripts/backfill-links.ts            (dry-run, cetak rencana)
//        tsx scripts/backfill-links.ts --apply    (tulis perubahan)
import db from "../src/lib/db";
import { screenMessage, primaryFirst } from "../src/lib/screen";

const APPLY = process.argv.includes("--apply");

type Row = { id: number; name: string; links_json: string; body: string };
const rows = db.prepare(
  "SELECT o.id, o.name, o.links_json, m.text AS body FROM opportunities o " +
  "JOIN messages m ON m.chat=o.chat AND m.msg_id=o.tg_msg_id ORDER BY o.id"
).all() as Row[];

let changed = 0, skipped = 0;
const upd = db.prepare("UPDATE opportunities SET links_json=?, updated_at=? WHERE id=?");
const now = new Date().toISOString();
for (const r of rows) {
  let cur: string[] = [];
  try { cur = JSON.parse(r.links_json || "[]"); } catch { cur = []; }
  const v = screenMessage(r.body, []);
  if (!v || !v.link) { skipped++; continue; }
  // Primary berubah → union aditif (link lama tidak dibuang).
  // Primary sudah benar → cukup rapikan duplikat yang mungkin tersisa.
  const next = v.link !== (cur[0] ?? "")
    ? primaryFirst(v.link, [...v.links, ...cur])
    : Array.from(new Set(cur.filter(Boolean)));
  if (JSON.stringify(cur) === JSON.stringify(next)) continue;
  changed++;
  console.log(`#${r.id} ${r.name}`);
  console.log(`  sebelum: ${cur[0] ?? "(kosong)"}`);
  console.log(`  sesudah: ${next[0]} (+${Math.max(0, next.length - 1)} link lain)`);
  if (APPLY) upd.run(JSON.stringify(next), now, r.id);
}
console.log(`\n${APPLY ? "DITERAPKAN" : "DRY-RUN"}: ${changed} kartu berubah, ${skipped} dilewati (teks tak lolos gate), ${rows.length} baris ber-sumber`);
