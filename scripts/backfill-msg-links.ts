// Backfill messages.links dari Telegram: URL "buat tautan" (MessageEntityTextUrl)
// hidup di entities, tidak pernah masuk kolom text. Satu request per chat.
//
// Pakai: tsx scripts/backfill-msg-links.ts            (dry-run)
//        tsx scripts/backfill-msg-links.ts --apply    (tulis)
import db from "../src/lib/db";
import { makeClient, getMonitoredChats, urlsOfMessage } from "../src/lib/tgUser";

const APPLY = process.argv.includes("--apply");

async function main() {
  const made = await makeClient();
  if (!made || !made.hadSession) {
    console.error("userbot tidak siap:", made ? "sesi mati" : "env belum dikonfig");
    process.exit(2);
  }
  const { client } = made;
  const monitored = getMonitoredChats();
  const upd = db.prepare("UPDATE messages SET links=? WHERE chat=? AND msg_id=?");
  let seen = 0, filled = 0, withUrl = 0;
  try {
    for (const d of await client.getDialogs({ limit: 1000 })) {
      const entity = d.entity as { username?: string; id?: number };
      const chatKey = entity?.username ? entity.username.toLowerCase() : entity?.id != null ? String(entity.id) : null;
      if (!chatKey || !monitored.has(chatKey)) continue;
      let msgs: Awaited<ReturnType<typeof client.getMessages>>;
      try {
        msgs = await client.getMessages(d.entity, { limit: 500 });
      } catch (e) {
        // Telegram kadang balas RPC_CALL_FAIL; chat lain tetap lanjut, rerun menambal.
        console.log(`skip ${chatKey}: ${String(e).slice(0, 80)}`);
        continue;
      }
      for (const m of msgs) {
        const urls = urlsOfMessage(m);
        if (!urls.length) continue;
        withUrl++;
        const row = db.prepare("SELECT links FROM messages WHERE chat=? AND msg_id=?").get(chatKey, m.id) as
          | { links: string | null }
          | undefined;
        if (!row) continue; // pesan di luar retensi / belum diarsip
        seen++;
        const next = JSON.stringify(urls);
        if (row.links === next) continue;
        filled++;
        if (APPLY) upd.run(next, chatKey, m.id);
      }
      console.log(`${APPLY ? "apply" : "dry"} ${chatKey}: ${msgs.length} pesan`);
    }
    console.log(JSON.stringify({ APPLY, archived_rows_with_urls: seen, changed: filled, fetched_with_urls: withUrl }));
  } finally {
    await client.destroy();
  }
}
main().catch((e) => { console.error(String(e).slice(0, 300)); process.exit(1); });
