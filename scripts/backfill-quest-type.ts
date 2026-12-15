#!/usr/bin/env node
/**
 * Backfill quest_type untuk kartu LAMA setelah perbaikan guessQuestType.
 *
 * Kenapa perlu: `quest_type` dihitung SEKALI saat kartu dibuat. Perbaikan
 * screener tidak menyentuh 170 kartu yang sudah ada — tanpa backfill, 75 kartu
 * tetap salah kategori selamanya.
 *
 * Aturan aman:
 *   - HANYA kartu yang BELUM dievaluasi LLM (`llm_evaluated` NULL/'reanalyze').
 *     Kartu 'voted'/'rejected' sudah punya penilaian manusia/LLM — jangan
 *     ditimpa heuristik.
 *   - HANYA kolom quest_type. Nama/link/status tidak disentuh.
 *   - Dry-run default. `--apply` untuk menulis. Backup DB otomatis sebelum tulis.
 *
 * Pakai:  npx tsx scripts/backfill-quest-type.ts [--apply] [--json]
 */
import { execFileSync } from "node:child_process";
import { copyFileSync, statSync } from "node:fs";
import db from "../src/lib/db";
import { guessQuestType } from "../src/lib/screen";

const APPLY = process.argv.includes("--apply");
const JSON_OUT = process.argv.includes("--json");

interface Row {
  id: number;
  name: string;
  quest_type: string;
  body: string | null;
  status: string;
  llm_evaluated: string | null;
}

const rows = db
  .prepare(
    `SELECT id, name, quest_type, body, status, llm_evaluated
       FROM opportunities
      WHERE llm_evaluated IS NULL OR llm_evaluated = 'reanalyze'`,
  )
  .all() as Row[];

const changes: Array<{ id: number; name: string; from: string; to: string }> = [];
for (const r of rows) {
  const next = guessQuestType(r.body ?? "");
  if (next !== r.quest_type) {
    changes.push({ id: r.id, name: r.name, from: r.quest_type, to: next });
  }
}

const dist: Record<string, number> = {};
for (const c of changes) dist[`${c.from} → ${c.to}`] = (dist[`${c.from} → ${c.to}`] ?? 0) + 1;

if (JSON_OUT) {
  console.log(JSON.stringify({ scanned: rows.length, changes: changes.length, dist, sample: changes.slice(0, 20) }, null, 2));
} else {
  console.log(`kartu dipindai (belum LLM): ${rows.length}`);
  console.log(`akan berubah             : ${changes.length}\n`);
  for (const [k, v] of Object.entries(dist).sort((a, b) => b[1] - a[1])) {
    console.log(`  ${String(v).padStart(3)}x  ${k}`);
  }
  console.log("\ncontoh:");
  for (const c of changes.slice(0, 10)) console.log(`  id${c.id} ${c.name} : ${c.from} → ${c.to}`);
}

if (!APPLY) {
  console.log(`\nDRY-RUN — tidak ada yang ditulis. Jalankan dengan --apply untuk menerapkan.`);
  process.exit(0);
}

if (!changes.length) {
  console.log("\nTidak ada perubahan.");
  process.exit(0);
}

// Backup dulu — DB ini menyimpan sesi Telegram plaintext, jadi backup ikut 600.
const dbPath = process.env.HAT_DB ?? "./data/airdrop.db";
const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const backup = `${dbPath}.bak-questtype-${stamp}`;
copyFileSync(dbPath, backup);
console.log(`\nbackup: ${backup} (${statSync(backup).size} B)`);

const upd = db.prepare("UPDATE opportunities SET quest_type = ?, updated_at = datetime('now') WHERE id = ?");
const tx = db.transaction((items: typeof changes) => {
  for (const c of items) upd.run(c.to, c.id);
});
tx(changes);

// Verifikasi baca-balik, bukan percaya jumlah yang dilaporkan.
const after = db
  .prepare(
    `SELECT COUNT(*) AS n FROM opportunities
      WHERE (llm_evaluated IS NULL OR llm_evaluated = 'reanalyze')
        AND quest_type IS NULL`,
  )
  .get() as { n: number };
const verify = db.prepare("SELECT id, quest_type FROM opportunities WHERE id = ?");
let mismatch = 0;
for (const c of changes) {
  const got = verify.get(c.id) as { id: number; quest_type: string };
  if (got.quest_type !== c.to) mismatch++;
}
console.log(`diterapkan: ${changes.length - mismatch}/${changes.length} cocok saat dibaca balik`);
if (mismatch > 0 || after.n > 0) {
  console.error(`GAGAL — ${mismatch} baris tidak cocok, ${after.n} quest_type NULL`);
  process.exit(1);
}
console.log("OK — semua baris terverifikasi.");
