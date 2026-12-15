import db from "../src/lib/db";
import { screenMessage, looksLikeChat, sameProject, type BuzzInput } from "../src/lib/screen";
const archive = db.prepare("SELECT text, chat, reactions, replies FROM messages WHERE date > ?").all(new Date(Date.now()-7*86400000).toISOString()) as BuzzInput[];
console.log("archive:", archive.length);
// 1) obrolan yang dulu lolos
for (const id of [126,127,35,23]) {
  const r = db.prepare("SELECT body FROM opportunities WHERE id=?").get(id) as any;
  console.log(`id=${id} looksLikeChat=${looksLikeChat(r.body)} screen=${screenMessage(r.body, archive) ? "KARTU" : "null"}`);
}
// 2) dedup host: site-a 4 kartu
const ely = db.prepare("SELECT id,name,links_json FROM opportunities WHERE id IN (5,61,80,107)").all() as any[];
for (let i=0;i<ely.length;i++) for (let j=i+1;j<ely.length;j++) {
  const a=ely[i],b=ely[j];
  console.log(`site-a ${a.id} vs ${b.id}: sameProject=${sameProject({name:a.name,links:JSON.parse(a.links_json)}, {name:b.name,links:JSON.parse(b.links_json)})}`);
}
