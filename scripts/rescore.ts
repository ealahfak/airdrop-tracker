// Rescore tier kartu lama pakai arsip penuh — jalankan sekali via tsx.
// Tier lama dibuang, buzz dihitung ulang dari messages 7 hari (3.439 pesan).
import db from "../src/lib/db";
import { buzzTier, screenMessage, type BuzzInput } from "../src/lib/screen";

const archive = db
  .prepare("SELECT text, chat, reactions, replies FROM messages WHERE datetime(date) > datetime('now','-7 days')")
  .all() as BuzzInput[];
console.log(`arsip: ${archive.length} pesan`);

const cards = db.prepare("SELECT id, name, tier, body, links_json FROM opportunities").all() as Array<{ id: number; name: string; tier: string; body: string; links_json: string }>;
let up = 0, down = 0, same = 0;
const RANK: Record<string, number> = { S: 3, A: 2, B: 1, C: 0 };
for (const c of cards) {
  const buzz = buzzTier(c.name, archive);
  // AUDIT F1d (30 Nov): dulu `buzz ?? "C"` — kartu TANPA sinyal buzz diturunkan
  // ke C. Itu salah: screenMessage selalu memberi minimal B ke kartu yang sah,
  // jadi C hanya boleh datang dari keputusan manusia, bukan dari skrip yang
  // tidak menemukan buzz. Terukur: "MMIX" (waitlist nyata) jadi C dan hilang
  // dari pandangan.
  // Sekarang tier diambil dari PIPELINE PENUH (screenMessage: buzz + aturan
  // link platform), dan hanya boleh MENAIKKAN — tidak pernah menurunkan.
  const pipe = screenMessage(c.body || "", archive)?.tier ?? null;
  const cand = pipe ?? buzz;
  const newTier = cand && RANK[cand] > RANK[c.tier] ? cand : c.tier;
  if (RANK[newTier] > RANK[c.tier]) { up++; console.log(`  ▲ ${c.name}: ${c.tier} → ${newTier}`); }
  else if (RANK[newTier] < RANK[c.tier]) { down++; console.log(`  ▼ ${c.name}: ${c.tier} → ${newTier}`); }
  else same++;
  db.prepare("UPDATE opportunities SET tier=?, updated_at=datetime('now') WHERE id=?").run(newTier, c.id);
}
console.log(`\nrescore ${cards.length} kartu: naik ${up}, turun ${down}, tetap ${same}`);
