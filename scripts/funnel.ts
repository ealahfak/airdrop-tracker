// Funnel screener — hitung berapa pesan arsip yang benar-benar jadi kartu,
// dan di gate mana sisanya jatuh. Jalankan: npx tsx scripts/funnel.ts
import { screenMessage, looksLikeChat, firstUrl, OPPO_GATE, sameProject } from "../src/lib/screen";
import Database from "better-sqlite3";
const db = new Database("data/airdrop.db", { readonly: true });
const rows = db.prepare("SELECT id,text,chat,reactions,replies,date FROM messages ORDER BY date ASC").all() as any[];
const archive = rows;
let gate=0, chat=0, nolink=0, kartu=0, dupMsg=0, dupProj=0, lolos=0;
const acc: Array<{name:string;links:string[]}> = [];
const seenMsg = new Set<number>();
const tiers: Record<string,number> = {}; const types: Record<string,number> = {};
for (const r of rows) {
  if (!OPPO_GATE.test(r.text)) continue; gate++;
  if (looksLikeChat(r.text)) continue; chat++;
  if (!firstUrl(r.text)) continue; nolink++;
  const v = screenMessage(r.text, archive);
  if (!v) continue; kartu++;
  if (seenMsg.has(r.id)) { dupMsg++; continue; }
  if (acc.some(o => sameProject(o, {name:v.name, links:v.links}))) { dupProj++; continue; }
  seenMsg.add(r.id); acc.push({name:v.name, links:v.links}); lolos++;
  tiers[v.tier]=(tiers[v.tier]??0)+1; types[v.quest_type]=(types[v.quest_type]??0)+1;
}
console.log(`total pesan        ${rows.length}`);
console.log(`lolos OPPO_GATE    ${gate}  (${(gate/rows.length*100).toFixed(1)}%)`);
console.log(`bukan obrolan      ${chat}  (${(chat/rows.length*100).toFixed(1)}%)`);
console.log(`punya link         ${nolink}  (${(nolink/rows.length*100).toFixed(1)}%)`);
console.log(`lolos screening    ${kartu}  (${(kartu/rows.length*100).toFixed(1)}%)`);
console.log(`  - duplikat proyek ${dupProj}`);
console.log(`KARTU BARU         ${lolos}  (${(lolos/rows.length*100).toFixed(1)}%)`);
console.log(`tier               ${JSON.stringify(tiers)}`);
console.log(`quest_type         ${JSON.stringify(types)}`);
console.log(`rentang arsip      ${rows[0]?.date} .. ${rows[rows.length-1]?.date}`);
