// tes jalur notif — 1 pesan uji ke chat operator
// Env WAJIB dimuat sendiri: `npx tsx` tidak membaca .env.local seperti Next.js,
// dan tanpa ini tes mencetak "NOTIF GAGAL" padahal jalur notifnya sehat —
// sinyal palsu yang bikin orang mengejar bug yang tidak ada. Parser manual
// (bukan dotenv) supaya tes tidak butuh dependency tambahan.
import { readFileSync } from "node:fs";
try {
  const raw = readFileSync(new URL("../.env.local", import.meta.url), "utf8");
  for (const line of raw.split("\n")) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
    if (!m) continue;
    const val = m[2].trim().replace(/^["']|["']$/g, "");
    if (process.env[m[1]] === undefined) process.env[m[1]] = val;
  }
} catch {
  /* tanpa .env.local tes tetap jalan: sendTelegram balas false apa adanya */
}
import { sendTelegram, cardMessage } from "../src/lib/notify";
const msg = cardMessage({
  name: "TEST-NOTIF (hapus baris ini)",
  tier: "A",
  quest_type: "test",
  link: "https://example.com",
  links: ["https://example.com"],
  body: "Tes jalur notifikasi F1 — kalau kamu lihat ini, kartu tier S/A bakal otomatis nongol di chat ini.",
  chat: "hermes-v2-test",
});
sendTelegram(msg).then((ok) => {
console.log(ok ? "NOTIF TERKIRIM" : "NOTIF GAGAL"); process.exit(ok ? 0 : 1); });
