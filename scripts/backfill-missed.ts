#!/usr/bin/env npx tsx
/**
 * Backfill kartu yang DULU hilang karena bug screening.
 *
 * Kenapa perlu: poll dedup per `tg_msg_id` (satu pesan Telegram = satu kartu).
 * Pesan yang sudah pernah ditolak TIDAK di-screening ulang, jadi perbaikan
 * screen.ts hanya berlaku untuk pesan BARU. Kartu yang hilang karena bug lama
 * tetap hilang sampai ada yang memutar ulang arsip.
 *
 * Sifat: ADDITIVE saja. Tidak pernah mengubah/menghapus kartu yang ada.
 * Aman dijalankan berulang (idempoten lewat tg_msg_id + sameProject).
 *
 * Pakai:
 *   npx tsx scripts/backfill-missed.ts            # dry-run (default)
 *   npx tsx scripts/backfill-missed.ts --apply    # tulis ke DB
 */
import Database from "better-sqlite3";
import { resolve } from "node:path";
import { screenMessage, sameProject, type BuzzInput } from "../src/lib/screen";

const ROOT = resolve(__dirname, "..");
const DB = process.env.HAT_DB ?? resolve(ROOT, "data/airdrop.db");
const APPLY = process.argv.includes("--apply");

type Row = { msg_id: number; chat: string; text: string; date: string };
type Opp = { id: number; name: string; links_json: string | null; tg_msg_id: number | null };

const db = new Database(DB, { readonly: !APPLY });
db.pragma("busy_timeout = 5000");

const msgs = db.prepare("SELECT msg_id, chat, text, date FROM messages ORDER BY date").all() as Row[];
const opps = db.prepare("SELECT id, name, links_json, tg_msg_id FROM opportunities").all() as Opp[];

const archive: BuzzInput[] = msgs.map((m) => ({ name: "", text: m.text, date: m.date, chat: m.chat }));
const seenMsg = new Set(opps.map((o) => o.tg_msg_id).filter((x): x is number => typeof x === "number"));
const cards = opps.map((o) => ({
  id: o.id,
  name: o.name,
  links: (() => {
    try {
      return JSON.parse(o.links_json ?? "[]") as string[];
    } catch {
      return [];
    }
  })(),
}));

const kandidat: Array<{ msg: Row; name: string; tier: string; link: string; links: string[]; quest: string; sebab: string }> = [];

for (const m of msgs) {
  if (seenMsg.has(m.msg_id)) continue; // sudah punya kartu — bukan urusan backfill
  const v = screenMessage(m.text ?? "", archive);
  if (!v) continue;
  const cand = { name: v.name, links: v.links };
  const dupe = cards.find((c) => sameProject({ name: c.name, links: c.links }, cand));
  if (dupe) continue; // proyeknya sudah terwakili kartu lain
  if (kandidat.some((k) => sameProject({ name: k.name, links: k.links }, cand))) continue; // dobel di batch ini
  kandidat.push({ msg: m, name: v.name, tier: v.tier, link: v.link, links: v.links, quest: v.quest_type, sebab: "tidak ada kartu untuk tg_msg_id ini" });
}

console.log(`DB: ${DB}${APPLY ? "" : "  (DRY-RUN)"}`);
console.log(`arsip ${msgs.length} pesan · kartu ${opps.length} · kandidat baru ${kandidat.length}\n`);
for (const k of kandidat) {
  console.log(`  + [${k.tier}/${k.quest}] ${k.name}`);
  console.log(`    ${k.link}`);
  console.log(`    msg ${k.msg.msg_id} @ ${k.msg.chat} · ${k.msg.date} · ${k.sebab}`);
  console.log(`    "${(k.msg.text ?? "").replace(/\s+/g, " ").slice(0, 110)}"`);
}

if (!kandidat.length) {
  console.log("tidak ada yang perlu ditambahkan.");
  process.exit(0);
}
if (!APPLY) {
  console.log(`\nDRY-RUN — tidak ada yang ditulis. Jalankan dengan --apply untuk menambahkan ${kandidat.length} kartu.`);
  process.exit(0);
}

const ins = db.prepare(
  "INSERT INTO opportunities (tg_msg_id, chat, name, tier, links_json, body, quest_type, status, created_at, updated_at) " +
    "VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)",
);
const now = new Date().toISOString();
const tx = db.transaction(() => {
  for (const k of kandidat) {
    ins.run(k.msg.msg_id, k.msg.chat, k.name, k.tier, JSON.stringify(k.links), k.msg.text, k.quest, now, now);
  }
});
tx();
const total = (db.prepare("SELECT COUNT(*) AS n FROM opportunities").get() as { n: number }).n;
console.log(`\nDITULIS: ${kandidat.length} kartu · total opportunities sekarang ${total}`);
db.close();
