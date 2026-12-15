// Uji /garapan (bot) + strip "task nunggu" (UI) memakai SATU rumus yang sama:
// taskDone(freq, last_done_date) ATAU auto_today (⚡ dari runner).
//
// Bug yang dijaga: sebelum 30 Nov, bot.ts dan strip di page.tsx menghitung pending
// sendiri-sendiri dan mengabaikan task_logs.auto → 10 task yang cron-nya sudah sukses
// hari itu tetap tampil "nunggu" (strip 27 vs baris task 17).
//
// Jalankan: node --experimental-strip-types scripts/test-pending-formula.ts
import { taskDone, todayWIB } from "../src/lib/day";

let pass = 0, fail = 0;
const ok = (c: boolean, n: string, x = "") => { if (c) pass++; else { fail++; console.log("FAIL:", n, x); } };

const today = todayWIB();

// satu fungsi = satu sumber kebenaran (dipakai bot.ts + page.tsx)
const isPending = (t: { freq: string; last_done_date: string | null; auto_today?: number | null }) =>
  !(taskDone(t.freq, t.last_done_date, today) || Boolean(t.auto_today));

// --- kasus inti
ok(isPending({ freq: "daily", last_done_date: null, auto_today: 1 }) === false,
  "daily + ⚡ auto_today=1 → TIDAK pending (bug lama: pending)");
ok(isPending({ freq: "daily", last_done_date: today, auto_today: null }) === false,
  "daily + last_done_date hari ini → TIDAK pending");
ok(isPending({ freq: "daily", last_done_date: null, auto_today: null }) === true,
  "daily tanpa bukti apa pun → pending");
ok(isPending({ freq: "daily", last_done_date: "2026-01-01", auto_today: null }) === true,
  "daily dengan tanggal lama → pending");
ok(isPending({ freq: "once", last_done_date: "2026-01-01" }) === false,
  "once yang sudah dikerjakan → TIDAK pending");
ok(isPending({ freq: "once", last_done_date: null }) === true,
  "once yang belum → pending");
ok(isPending({ freq: "weekly", last_done_date: today }) === false,
  "weekly dikerjakan minggu ini → TIDAK pending");

// --- auto_today=0 harus diperlakukan sama dengan null (bukan "sudah")
ok(isPending({ freq: "daily", last_done_date: null, auto_today: 0 }) === true,
  "auto_today=0 → tetap pending");

// --- regresi angka: campuran 10 auto + 7 manual dari DB nyata 30 Nov
const sample = [
  ...Array.from({ length: 10 }, () => ({ freq: "daily", last_done_date: null, auto_today: 1 })),
  ...Array.from({ length: 7 }, () => ({ freq: "daily", last_done_date: null, auto_today: null })),
];
const pending = sample.filter(isPending).length;
ok(pending === 7, "sampel 10⚡+7kosong → 7 pending", `dapat ${pending}`);
// rumus lama (yang dibuang) harus memberi 17 pada sampel yang sama → membuktikan uji ini menangkap bug
const oldFormula = sample.filter((t) => (t.freq === "once" ? !t.last_done_date : t.last_done_date !== today)).length;
ok(oldFormula === 17, "rumus lama memberi 17 (bukti uji ini menggigit)", `dapat ${oldFormula}`);


// --- uji ujung-ke-ujung: /garapan membaca DB live (read-only) dan tidak boleh
//     melaporkan task yang sudah ⚡ hari ini sebagai "nunggu".
const { garapanText } = require("../src/lib/bot") as typeof import("../src/lib/bot");
const txt = garapanText();
ok(typeof txt === "string" && txt.length > 0, "/garapan menghasilkan teks", txt.slice(0, 80));
// hitung ulang dari DB: jumlah task pending menurut rumus baru
const db = require("../src/lib/db").default as typeof import("../src/lib/db").default;
const rows = db.prepare(
  `SELECT t.freq, t.last_done_date, (SELECT tl.auto FROM task_logs tl WHERE tl.task_id=t.id AND tl.day=? LIMIT 1) auto_today
   FROM tasks t JOIN projects p ON p.id=t.project_id WHERE p.status='active'`,
).all(today) as Array<{ freq: string; last_done_date: string | null; auto_today: number | null }>;
const dbPending = rows.filter(isPending).length;
const claimed = (txt.match(/\((\d+) nunggu\)/g) ?? []).reduce((n, m) => n + Number(m.replace(/\D/g, "")), 0);
ok(claimed === dbPending, `/garapan total nunggu == DB (${claimed} vs ${dbPending})`, txt.slice(0, 300));
console.log(`   /garapan: ${dbPending} task nunggu dari ${rows.length} task aktif`);
console.log(`\n${pass}/${pass + fail} lolos`);
process.exit(fail ? 1 : 0);
