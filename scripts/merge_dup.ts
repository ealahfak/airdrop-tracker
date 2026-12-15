import db from "../src/lib/db";
import { sameProject, nameTokens } from "../src/lib/screen";
// Gabungkan kartu duplikat memakai sameProject() LIVE (nama / host / identitas sosial).
// Jalankan: npx tsx scripts/merge_dup.ts --dry   (lalu tanpa --dry untuk apply)
//
// ATURAN PEMENANG (diperbaiki 30 Nov 2026):
//  1. status — kartu `new`/`acc`/`garap` TIDAK BOLEH ditelan kartu `skip`/`done`.
//     Versi lama mengabaikan status: #41 "Site 33" (skip, B) menang atas
//     #165 "Site-k Still" (new, A) hanya karena namanya cocok host → satu
//     peluang tier A hilang dari antrean.
//  2. kecocokan nama dengan host proyek (nama benar, bukan nama yang lebih dulu masuk)
//  3. tier, 4. id terkecil
// Nama pemenang hanya DIGANTI kalau pemenang tidak terkait host DAN nama
// pengganti tidak berbagi satu token pun dengan nama pemenang.
const DRY = process.argv.includes("--dry");
type Row = { id: number; name: string; tier: string; links_json: string | null; status: string };
const rows = db
  .prepare("SELECT id,name,tier,links_json,status FROM opportunities WHERE status<>'dup' ORDER BY id")
  .all() as Row[];

const linksOf = (r: Row): string[] => {
  try { return JSON.parse(r.links_json || "[]"); } catch { return []; }
};

// union-find
const parent = new Map<number, number>(rows.map((r) => [r.id, r.id]));
const find = (x: number): number => { while (parent.get(x) !== x) x = parent.get(x)!; return x; };
const uni = (a: number, b: number) => {
  const ra = find(a), rb = find(b);
  if (ra !== rb) parent.set(Math.max(ra, rb), Math.min(ra, rb));
};
for (let i = 0; i < rows.length; i++)
  for (let j = i + 1; j < rows.length; j++)
    if (sameProject({ name: rows[i].name, links: linksOf(rows[i]) }, { name: rows[j].name, links: linksOf(rows[j]) }))
      uni(rows[i].id, rows[j].id);

const groups = new Map<number, Row[]>();
for (const r of rows) {
  const k = find(r.id);
  if (!groups.has(k)) groups.set(k, []);
  groups.get(k)!.push(r);
}

const tierRank: Record<string, number> = { S: 4, A: 3, B: 2, C: 1 };
const statusRank: Record<string, number> = { new: 4, acc: 3, garap: 3, done: 1, skip: 0 };

const hostMatch = (r: Row): number => {
  const nm = (r.name || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  if (nm.length < 3) return 0;
  // token nama juga diuji: "Site-k Still" harus dikenali cocok dengan host
  // site-35.example lewat token "site-k" — bukan lewat string gabungan
  // "aurexstill" yang tidak pernah termuat di host mana pun.
  const toks = nameTokens(r.name).filter((t) => t.length >= 4);
  for (const u of linksOf(r)) {
    try {
      // buang subdomain FUNGSI dulu (airdrop./app./testnet./faucet.),
      // baru ambil label pertama dari sisa host
      const parts = new URL(u).hostname.toLowerCase().replace(/^www\./, "").split(".");
      while (parts.length > 2 && /^(airdrop|app|testnet|mainnet|faucet|bridge|quest|task|earn|portal|www|docs|blog|launch)$/.test(parts[0]))
        parts.shift();
      const h = (parts[0] || "").replace(/[^a-z0-9]/g, "");
      if (h.length < 3) continue;
      // cocok penuh, atau awalan 5 char dua arah (globemarket~globemarkets,
      // tracsystems~trac, sitea~sitea). 5 = cukup khas, tidak menabrak kata umum.
      if (nm.includes(h) || h.includes(nm) || nm.slice(0, 5) === h.slice(0, 5)) return 1;
      if (toks.some((t) => h.includes(t) || t.includes(h))) return 1;
    } catch { /* URL rusak */ }
  }
  return 0;
};

let merged = 0;
for (const [, g] of groups) {
  if (g.length < 2) continue;
  // Pemenang: status dulu (kartu kerja tidak boleh ditelan kartu skip), lalu
  // kecocokan nama-host, lalu tier, lalu id terkecil.
  const sorted = [...g].sort(
    (a, b) =>
      statusRank[b.status] - statusRank[a.status] ||
      hostMatch(b) - hostMatch(a) ||
      (tierRank[b.tier] ?? 0) - (tierRank[a.tier] ?? 0) ||
      a.id - b.id,
  );
  const win = sorted[0];
  const losers = sorted.slice(1);

  // Adopsi nama: hanya kalau nama pemenang TIDAK cocok host-nya DAN ada nama
  // lain yang cocok host tanpa berbagi token dengan nama pemenang.
  // "berbagi" = sama ATAU saling termuat: "site-k" ⊂ "site-k" berarti kedua
  // nama sudah menunjuk proyek yang sama, jadi TIDAK perlu diganti (kalau
  // diganti, kartu "Site-k Still" berubah jadi "Site 33" padahal situsnya
  // berjudul "Site-k"). Penggantian hanya untuk nama yang benar-benar asing
  // seperti "ATLAS" vs "GlobeMarket".
  const wTokens = new Set(nameTokens(win.name));
  const sharesToken = (name: string) =>
    nameTokens(name).some((t) =>
      [...wTokens].some((w) => t === w || (t.length >= 4 && w.length >= 4 && (t.includes(w) || w.includes(t)))),
    );
  const candidate = losers
    .filter((r) => hostMatch(r) === 1)
    .filter((r) => !sharesToken(r.name))
    .sort((a, b) => (tierRank[b.tier] ?? 0) - (tierRank[a.tier] ?? 0) || a.id - b.id)[0];
  const finalName = hostMatch(win) === 0 && candidate ? candidate.name : win.name;

  console.log(
    `KEEP id=${win.id} "${finalName}"${finalName !== win.name ? ` (ganti dari "${win.name}")` : ""} [${win.status}/${win.tier}]` +
      `  <- ${losers.map((l) => `id=${l.id} "${l.name}" [${l.status}/${l.tier}]`).join(", ")}`,
  );
  if (DRY) continue;

  // gabung link unik ke pemenang supaya dedup masa depan tetap kuat
  const links = new Set<string>(linksOf(win));
  for (const l of losers) for (const u of linksOf(l)) links.add(u);
  db.prepare("UPDATE opportunities SET links_json=?, name=?, updated_at=datetime('now') WHERE id=?").run(
    JSON.stringify([...links]),
    finalName,
    win.id,
  );
  for (const l of losers) db.prepare("UPDATE opportunities SET status='dup', updated_at=datetime('now') WHERE id=?").run(l.id);
  merged += losers.length;
}

console.log(`\n${DRY ? "DRY" : "DITERAPKAN"}: ${merged} kartu ditandai dup`);
if (!DRY) {
  const c = db.prepare("SELECT COUNT(*) n FROM opportunities WHERE status<>'dup'").get() as { n: number };
  const t = db.prepare("SELECT tier,COUNT(*) n FROM opportunities WHERE status<>'dup' GROUP BY tier").all() as Array<{ tier: string; n: number }>;
  const s = db.prepare("SELECT status,COUNT(*) n FROM opportunities WHERE status<>'dup' GROUP BY status").all() as Array<{ status: string; n: number }>;
  console.log(
    `kartu aktif: ${c.n} | tier ${JSON.stringify(Object.fromEntries(t.map((x) => [x.tier, x.n])))}` +
      ` | status ${JSON.stringify(Object.fromEntries(s.map((x) => [x.status, x.n])))}`,
  );
}
