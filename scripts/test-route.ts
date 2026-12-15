import { routeUpdate } from "../src/lib/bot";
let pass = 0, fail = 0;
const ok = (c: boolean, n: string, x = "") => { if (c) pass++; else { fail++; console.log("FAIL:", n, x); } };
const GROUP = -1000000000000, OWNER = 100000000, STRANGER = 999;

const m = (text: string, chat: number, from: number) => ({ text, chat: { id: chat }, from: { id: from } });

// 1. owner di grup, command tulis → diterima + write
ok(routeUpdate(m("approve 12 ABC123", GROUP, OWNER), GROUP, OWNER).accept, "owner di grup: approve diterima");
ok(routeUpdate(m("approve 12 ABC123", GROUP, OWNER), GROUP, OWNER).write, "approve ditandai write");
ok(routeUpdate(m("/stop", GROUP, OWNER), GROUP, OWNER).accept, "/stop diterima");

// 2. ORANG LAIN di grup, command tulis → DITOLAK (ini celah yang ditutup)
for (const c of ["approve 12 ABC123", "reject 12", "stop", "go", "/approve 12 ABC123"]) {
  const v = routeUpdate(m(c, GROUP, STRANGER), GROUP, OWNER);
  ok(!v.accept, `asing di grup DITOLAK: ${c}`);
  ok(v.write, `asing tetap dikenali sebagai write: ${c}`);
}

// 3. orang lain, command baca → diterima (tidak berbahaya)
ok(routeUpdate(m("/garapan", GROUP, STRANGER), GROUP, OWNER).accept, "asing /garapan diterima");
ok(!routeUpdate(m("/garapan", GROUP, STRANGER), GROUP, OWNER).write, "/garapan bukan write");

// 4. owner di DM → diterima
ok(routeUpdate(m("approve 12 ABC123", OWNER, OWNER), GROUP, OWNER).accept, "owner DM: approve diterima");

// 5. chat asing (bukan grup, bukan DM owner) → ditolak
ok(!routeUpdate(m("/garapan", -100999, STRANGER), GROUP, OWNER).accept, "chat asing ditolak");

// 6. owner id kosong → nol command tulis diterima (fail-closed)
ok(!routeUpdate(m("approve 12 ABC123", GROUP, OWNER), GROUP, 0).accept, "ownerId=0 → approve ditolak (fail-closed)");
ok(routeUpdate(m("/garapan", GROUP, OWNER), GROUP, 0).accept, "ownerId=0 → baca tetap boleh");

// 7. tanpa teks / undefined
ok(!routeUpdate(undefined, GROUP, OWNER).accept, "undefined ditolak");
ok(!routeUpdate(m("", GROUP, OWNER), GROUP, OWNER).accept, "teks kosong ditolak");

console.log(`\n${pass}/${pass + fail} lolos`);
process.exit(fail === 0 ? 0 : 1);
