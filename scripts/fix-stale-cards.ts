// F1g — kartu LAMA yang lahir dari screener sebelum fix F1d/F1e/f6fd9e9.
// Nama, tier, dan quest_type tersimpan di DB = hasil pipeline LAMA. Kartu baru
// benar; kartu lama tidak pernah dihitung ulang, jadi cacat yang sudah ditutup
// di kode masih HIDUP di data (contoh terukur: kartu tier A bernama "UTC").
//
// Aturan (sengaja sempit — kartu yang sudah disentuh manusia TIDAK diubah):
//   * hanya status='new' (skip/dup/done/acc = catatan historis, jangan diutak-atik)
//   * NAMA: hanya kalau nama tersimpan TERBUKTI cacat (kata generik, atau
//     ticker `$XXX` milik proyek lain) DAN nama pipeline bukan kata generik
//   * QUEST_TYPE: hanya arah 'social' → tipe spesifik (port V1 memperbaiki
//     persis cacat ini: "Join telegram" dulu jadi social)
//   * TIER: kartu yang namanya diperbaiki dihitung ulang penuh (tier lama
//     dihitung dari nama yang salah); kartu lain hanya boleh NAIK
//
// Pemakaian: npx tsx scripts/fix-stale-cards.ts            (dry-run)
//            npx tsx scripts/fix-stale-cards.ts --apply    (tulis DB)
import db from "../src/lib/db";
import { screenMessage, GENERIC_WORDS, type BuzzInput } from "../src/lib/screen";

const APPLY = process.argv.includes("--apply");
const archive = db
  .prepare("SELECT text, chat, reactions, replies FROM messages WHERE datetime(date) > datetime('now','-7 days')")
  .all() as BuzzInput[];

type Row = { id: number; name: string; tier: string; quest_type: string | null; body: string | null; status: string };
const cards = db
  .prepare("SELECT id, name, tier, quest_type, body, status FROM opportunities WHERE status='new' ORDER BY id")
  .all() as Row[];

const RANK: Record<string, number> = { S: 3, A: 2, B: 1, C: 0 };
const isGeneric = (s: string) => GENERIC_WORDS.has(s.trim().toLowerCase());
const isTickerOfBody = (name: string, body: string) => new RegExp(`\\$${name}\\b`, "i").test(body);

const nameFixes: string[] = [], questFixes: string[] = [], tierFixes: string[] = [];
const updates: Array<{ id: number; name?: string; quest_type?: string; tier?: string }> = [];

for (const c of cards) {
  const body = c.body || "";
  const p = screenMessage(body, archive);
  if (!p) continue;
  const patch: { id: number; name?: string; quest_type?: string; tier?: string } = { id: c.id };
  let renamed = false;

  // --- NAMA
  const storedBad = isGeneric(c.name) || isTickerOfBody(c.name, body);
  const pipeOk = p.name && p.name !== c.name && !isGeneric(p.name);
  if (storedBad && pipeOk) {
    patch.name = p.name;
    renamed = true;
    nameFixes.push(`  #${c.id} "${c.name}" → "${p.name}"`);
  }

  // --- QUEST_TYPE
  // Aturan: hanya NAIK ke tipe yang lebih spesifik. `other` = "tak terklasifikasi",
  // jadi pipeline yang jatuh ke `other` TIDAK PERNAH menimpa nilai tersimpan —
  // terukur 7 kartu 'new' akan kehilangan kategori kalau ini dilonggarkan
  // (#26 Vantis, #47 IPX, #53 Oren, #63 LONGYU, #72 CHAINGPT, #76 Tonfish,
  // #83 RLP: semuanya teks "task/campaign" yang sengaja tidak dicocokkan karena
  // bare "task" dulu merusak 42% klasifikasi).
  const SPEC: Record<string, number> = { other: 0, social: 1, waitlist: 2, quest: 3, bot: 3, nft: 4, node: 4, testnet: 5, mainnet: 5 };
  const qOld = c.quest_type ?? "other";
  const qNew = p.quest_type ?? "other";
  // Label pembuka = otoritatif, boleh turun spesifisitas. Template agregator
  // menaruh label di awal ("New Waitlist:" / "New Whitelist:"); kalau teksnya
  // berlabel Waitlist, nilainya `waitlist` apa pun isi ekornya. Tanpa ini #151
  // NIBLEKINS tetap `nft` padahal teksnya IDENTIK dengan 12 kartu bersaudara
  // yang `waitlist` — aturan "hanya naik" mengunci inkonsistensi.
  const lead = (c.body ?? "").toLowerCase().replace(/^[\s\[(]*/, "").replace(/^(new|update|hot|breaking)[\s:!-]+/, "");
  const labelled = /^waitlist\b/.test(lead) || /^whitelist\b/.test(lead);
  if (qNew !== qOld && qNew !== "other") {
    const up = (SPEC[qNew] ?? 0) > (SPEC[qOld] ?? 0);
    // mainnet ↔ testnet = sumbu kebenaran, bukan spesifisitas: teks yang menyebut
    // testnet/devnet/faucet memang testnet walau kartu lama bilang mainnet
    // (#62 Loaf Markets: "Testnet Phase 2 is here" tersimpan mainnet).
    const axis = (qOld === "mainnet" && qNew === "testnet") || (qOld === "testnet" && qNew === "mainnet");
    if (up || axis || labelled) {
      patch.quest_type = qNew;
      questFixes.push(`  #${c.id} ${c.name}: ${qOld} → ${qNew}${axis ? " (koreksi sumbu)" : labelled ? " (label pembuka)" : ""}`);
    }
  }

  // --- TIER
  const oldRank = RANK[c.tier] ?? 0;
  const newRank = RANK[p.tier] ?? 0;
  if (renamed && newRank !== oldRank) {
    patch.tier = p.tier;
    tierFixes.push(`  #${c.id} ${patch.name ?? c.name}: ${c.tier} → ${p.tier} (nama berubah, tier dihitung ulang)`);
  } else if (!renamed && newRank > oldRank) {
    patch.tier = p.tier;
    tierFixes.push(`  #${c.id} ${c.name}: ${c.tier} → ${p.tier} (naik)`);
  }

  if (patch.name || patch.quest_type || patch.tier) updates.push(patch);
}

const show = (t: string, arr: string[]) => {
  if (!arr.length) return;
  console.log(`\n${t} (${arr.length}):`);
  arr.forEach((l) => console.log(l));
};
console.log(`kartu status='new': ${cards.length} · akan berubah: ${updates.length}`);
show("NAMA", nameFixes);
show("QUEST_TYPE", questFixes);
show("TIER", tierFixes);

if (!APPLY) {
  console.log("\nDRY-RUN — nol tulisan. Tambah --apply untuk menerapkan.");
  process.exit(0);
}

const tx = db.transaction((rows: typeof updates) => {
  for (const u of rows) {
    const sets: string[] = [];
    const vals: unknown[] = [];
    if (u.name) { sets.push("name=?"); vals.push(u.name); }
    if (u.quest_type) { sets.push("quest_type=?"); vals.push(u.quest_type); }
    if (u.tier) { sets.push("tier=?"); vals.push(u.tier); }
    sets.push("updated_at=datetime('now')");
    vals.push(u.id);
    db.prepare(`UPDATE opportunities SET ${sets.join(", ")} WHERE id=? AND status='new'`).run(...vals);
  }
});
tx(updates);
console.log(`\nDITERAPKAN: ${updates.length} kartu diubah.`);
