// Uji gerbang approval di bot tracker: routing owner, perintah tulis, verdict aa.
import { gateCommand, handle } from "../src/lib/bot";

async function main() {
let pass = 0, fail = 0;
const ok = (c: boolean, n: string, x = "") => { if (c) pass++; else { fail++; console.log("FAIL:", n, x); } };

// gateCommand memanggil aa nyata (bin aa) — aman: gate yang tak ada = error, bukan aksi.
const r1 = await gateCommand("approve 999999 ZZZZZZ");
ok(!!r1 && r1.includes("999999"), "approve → balasan menyebut id", String(r1));
ok(!!r1 && (r1.includes("❌") || r1.includes("✅")), "approve → verdict jelas", String(r1));

const r2 = await gateCommand("reject 999999");
ok(!!r2 && r2.includes("999999"), "reject → balasan menyebut id", String(r2));

// bukan command gate → null (fallback ke /garapan dsb)
for (const t of ["halo", "/garapan", "approve", "approve abc DEF", "approve 12", "go now please"]) {
  ok((await gateCommand(t)) === null, `bukan gate: ${t}`);
}
// Prefix toleran: operator mengetik `aa gate approve` / `gate approve` — harus diproses.
const r3 = await gateCommand("aa gate approve 999999 ABCDEF");
ok(!!r3 && r3.includes("999999"), "prefix 'aa gate approve' diproses", String(r3));
const r4 = await gateCommand("gate approve 999999 ABCDEF");
ok(!!r4 && r4.includes("999999"), "prefix 'gate approve' diproses", String(r4));

// kill switch: stop → file ada, go → hilang
const fs = await import("fs");
const KILL = "./data/aa-home/KILL";
const rStop = await gateCommand("stop");
ok(!!rStop && rStop.includes("KILL ON"), "stop → KILL ON", String(rStop));
ok(fs.existsSync(KILL), "stop menulis file KILL");
const rGo = await gateCommand("go");
ok(!!rGo && rGo.includes("KILL OFF"), "go → KILL OFF", String(rGo));
ok(!fs.existsSync(KILL), "go menghapus file KILL");
// JANGAN restore KILL: file ini = kill switch aktif yang membekukan SEMUA quest
// aa (RC 99). Test yang menyisakan KILL membuat operator mendadak "semua berhenti"
// tanpa tahu sebab. KILL bukan data — tidak perlu dikembalikan. (10 Des bug nyata)

// /help memuat command executor
const h = await handle("/help");
ok(!!h && h.includes("approve"), "HELP memuat approve", String(h).slice(0, 80));

console.log(`\n${pass}/${pass + fail} lolos`);
process.exit(fail === 0 ? 0 : 1);

}
main();