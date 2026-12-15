#!/usr/bin/env npx tsx
/**
 * Suite mutasi untuk gate `scripts/test-screen.ts`.
 *
 * Kenapa ada: gate yang hijau dan gate yang tidak menguji apa pun terlihat
 * identik dari luar. Satu-satunya pembeda = suntik bug nyata, jalankan gate,
 * dan HARUSKAN gate GAGAL. Mutan yang lolos berarti gate hampa.
 *
 * Aturan yang dipegang (lihat skill gate-mutation-testing):
 *  - restore di try/finally, dan setelah SETIAP mutan (bukan di akhir)
 *  - anchor wajib unik; anchor gagal = TAK TERUJI (bukan lulus)
 *  - verdict LULUS hanya kalau SEMUA mutan tertangkap
 *
 * Pakai: npx tsx scripts/test-screen-mutation.ts [--restore]
 */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const ROOT = resolve(__dirname, "..");
const TARGET = resolve(ROOT, "src/lib/screen.ts");
const GATE = resolve(ROOT, "scripts/test-screen.ts");

const md5 = (p: string) => createHash("md5").update(readFileSync(p)).digest("hex");

// KUNCI: suite ini MENULIS ke source produksi. Dua run bersamaan (atau satu run
// yang tumpang-tindih dengan sesi lain yang mengedit screen.ts) membuat restore
// menimpa pekerjaan yang bukan miliknya. Kunci file menolak run kedua; cek
// "apakah isi masih mutan yang SAYA tulis" menolak restore yang buta.
const LOCK = resolve(ROOT, ".mutation.lock");

type Mutan = { nama: string; old: string; new: string; catatan: string };

const MUTAN: Mutan[] = [
  {
    nama: "D1: containment tanpa bukti struktural (regresi Base vs BasePaint)",
    old: "  if (containment && (shortName >= 6 || hostSame0)) return true;",
    new: "  if (containment) return true;",
    catatan: "gate harus menangkap 'Base' ⊂ 'BasePaint' dan 'FISH' ⊂ 'Tonfish FEED'",
  },
  {
    nama: "D2: containment pendek selalu sah (abaikan ambang 6 char)",
    old: "  if (containment && (shortName >= 6 || hostSame0)) return true;",
    new: "  if (containment && (hostSame0 || shortName >= 4)) return true;",
    catatan: "sisi pendek 4-5 char tanpa bukti harus ditolak",
  },
  {
    nama: "D3: guard semua-generik tanpa bukti host (regresi DROP KITTY)",
    old: "if (!host || !host.includes(flatName)) { LAST_GATE = \"name\"; return null; }",
    new: "return null;",
    catatan: "gate harus menangkap hilangnya DROP KITTY (site-11.example)",
  },
  {
    nama: "D4: guard semua-generik dimatikan total",
    old: "  if (nw.length && nw.every((w) => GENERIC_WORDS.has(w) || NAME_DENY.has(w.toUpperCase()) || TLD_DENY.has(w))) {",
    new: "  if (false && nw.length && nw.every((w) => GENERIC_WORDS.has(w) || NAME_DENY.has(w.toUpperCase()) || TLD_DENY.has(w))) {",
    catatan: "kontrol negatif: nama generik tanpa bukti host harus tetap ditolak",
  },
  {
    nama: "D5: DEDUP_STOP diabaikan (regresi Checker x3 / Survey x2)",
    old: "  const ta = nameTokens(a.name).filter((t) => !DEDUP_STOP.has(t) && t.length >= 4);\n  const tb = nameTokens(b.name).filter((t) => !DEDUP_STOP.has(t) && t.length >= 4);",
    new: "  const ta = nameTokens(a.name).filter((t) => t.length >= 4);\n  const tb = nameTokens(b.name).filter((t) => t.length >= 4);",
    catatan: "token pembentuk-acara tidak boleh jadi bukti dedup",
  },
  {
    nama: "D6: identitas sosial diabaikan (Tonfish/FISH jadi dua kartu)",
    old: "  for (const s of sa) if (sb.has(s)) return true;",
    new: "  for (const s of sa) if (false && sb.has(s)) return true;",
    catatan: "bot Telegram / handle X sama = satu proyek",
  },
  {
    nama: "D8: link market dianggap halaman proyek (kartu $LABR jadi 'Ston')",
    old: "  const unusable = (u: string) => SOCIAL.test(u) || PLATFORM.test(u) || isInfraUrl(u) || isMarketLink(u);",
    new: "  const unusable = (u: string) => SOCIAL.test(u) || PLATFORM.test(u) || isInfraUrl(u);",
    catatan: "link DEX/chart tidak boleh jadi halaman proyek",
  },
  {
    nama: "D9: nama dari handle mini-app Telegram dimatikan",
    old: "    const fromTgApp = links.map(nameFromTelegramApp).find(Boolean) ?? \"\";\n    const fromText = fromPlatform || fromTgApp || projectNameFromText(text) || nameFromTextFallback(text);",
    new: "    const fromText = fromPlatform || projectNameFromText(text) || nameFromTextFallback(text);",
    catatan: "t.me/<NamaBot>/app satu-satunya penanda proyek di pesan itu",
  },
  {
    nama: "D10: bentuk /cw/ zealy diabaikan",
    old: "\\/c(?:w)?\\/([A-Za-z0-9_-]+)/",
    new: "\\/c\\/([A-Za-z0-9_-]+)/",
    catatan: "tautan nyata zealy.io/cw/mexc — pola /c/ saja membuat kartu null",
  },
  {
    nama: "D7: host proyek diabaikan (PEXEL vs PEX jadi dua kartu)",
    old: "  for (const h of ha) if (hb.has(h)) return true;",
    new: "  for (const h of ha) if (false && hb.has(h)) return true;",
    catatan: "host proyek sama = satu proyek",
  },
];

function jalankanGate(): { lulus: boolean; ekor: string } {
  try {
    const out = execFileSync("npx", ["tsx", GATE], { cwd: ROOT, encoding: "utf8", stdio: "pipe" });
    return { lulus: true, ekor: out.trim().split("\n").slice(-1)[0] ?? "" };
  } catch (e: any) {
    const out = `${e.stdout ?? ""}${e.stderr ?? ""}`;
    const gagal = out.split("\n").filter((l) => l.startsWith("FAIL")).slice(0, 2).join(" | ");
    return { lulus: false, ekor: gagal || out.trim().split("\n").slice(-1)[0] || "(gagal tanpa output)" };
  }
}

function main(): number {
  const asli = readFileSync(TARGET, "utf8");
  const sumAsli = md5(TARGET);

  if (process.argv.includes("--restore")) {
    console.log(`md5 sekarang: ${md5(TARGET)} (acuan bersih: ${sumAsli})`);
    if (existsSync(LOCK)) unlinkSync(LOCK);
    return 0;
  }

  if (existsSync(LOCK)) {
    console.log(`DITOLAK — lock ada (${LOCK}).`);
    console.log("Run lain sedang memutasi screen.ts. Tunggu selesai, atau hapus lock kalau prosesnya mati.");
    return 5;
  }
  writeFileSync(LOCK, String(process.pid));
  // Lock WAJIB dilepas di semua jalur keluar (baseline gagal, restore gagal,
  // penulis lain, maupun sukses). Lock yang tertinggal memblokir semua run
  // berikutnya — kegagalan yang lebih mahal daripada yang ia cegah.
  try {
    return badan(asli, sumAsli);
  } finally {
    if (existsSync(LOCK)) unlinkSync(LOCK);
  }
}

function badan(asli: string, sumAsli: string): number {
  // baseline: gate harus HIJAU pada kode tak termutasi. Kalau tidak, suite ini
  // tidak mengukur apa pun — semua mutan akan "tertangkap" secara palsu.
  const base = jalankanGate();
  if (!base.lulus) {
    console.log(`BASELINE GAGAL — gate sudah merah sebelum mutasi: ${base.ekor}`);
    console.log("Suite mutasi tidak bisa menilai apa pun. Perbaiki gate dulu.");
    return 2;
  }
  console.log(`baseline: gate HIJAU (${base.ekor}) — mutasi bisa dimulai\n`);

  const hasil: Array<{ nama: string; status: string; ket: string }> = [];

  for (const m of MUTAN) {
    if (asli.split(m.old).length - 1 !== 1) {
      const n = asli.split(m.old).length - 1;
      hasil.push({ nama: m.nama, status: "TAK TERUJI", ket: `anchor count=${n}` });
      console.log(`  ? ${m.nama} — anchor tidak unik (count=${n})`);
      continue;
    }
    const mutated = asli.replace(m.old, m.new);
    try {
      writeFileSync(TARGET, mutated);
      const r = jalankanGate();
      if (r.lulus) {
        hasil.push({ nama: m.nama, status: "LOLOS", ket: "gate tetap hijau" });
        console.log(`  ✗ ${m.nama} — MUTAN LOLOS (gate hampa untuk kasus ini)`);
      } else {
        hasil.push({ nama: m.nama, status: "TERTANGKAP", ket: r.ekor.slice(0, 90) });
        console.log(`  ✓ ${m.nama} — tertangkap: ${r.ekor.slice(0, 80)}`);
      }
    } finally {
      // Jangan pernah menulis `asli` secara buta: kalau isi file BUKAN mutan
      // yang barusan saya tulis, ada penulis lain di antara write dan restore.
      // Menimpanya = menghapus edit orang. Simpan milik dia, batalkan restore.
      const sekarang = readFileSync(TARGET, "utf8");
      if (sekarang !== mutated) {
        const simpan = resolve(ROOT, `.screen.ts.asing-${Date.now()}`);
        writeFileSync(simpan, sekarang);
        writeFileSync(TARGET, asli);
        console.log(`    !! PENULIS LAIN terdeteksi saat mutan "${m.nama}" aktif.`);
        console.log(`       Isi asing disimpan: ${simpan}`);
        console.log(`       screen.ts dikembalikan ke versi awal run ini. GABUNGKAN manual.`);
        return 4;
      }
      writeFileSync(TARGET, asli);
      if (md5(TARGET) !== sumAsli) {
        console.log(`    !! RESTORE GAGAL — md5 berubah, hentikan`);
        return 3;
      }
    }
  }

  const tertangkap = hasil.filter((h) => h.status === "TERTANGKAP").length;
  const lolos = hasil.filter((h) => h.status === "LOLOS");
  const takUji = hasil.filter((h) => h.status === "TAK TERUJI");

  console.log(`\nmd5 akhir: ${md5(TARGET)} ${md5(TARGET) === sumAsli ? "(kembali bersih)" : "(BERUBAH!)"}`);
  console.log(`VERDICT: ${tertangkap}/${MUTAN.length} mutan tertangkap`);
  if (lolos.length) console.log(`  GATE HAMPA: ${lolos.map((h) => h.nama).join(" · ")}`);
  if (takUji.length) console.log(`  TAK TERUJI: ${takUji.map((h) => `${h.nama} (${h.ket})`).join(" · ")}`);
  return tertangkap === MUTAN.length ? 0 : 1;
}

process.exit(main());
