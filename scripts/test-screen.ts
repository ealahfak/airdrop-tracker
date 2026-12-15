// Unit test heuristik v2 — jalur screen.ts murni (nol DB)
import { screenMessage, lastGate, looksLikeDigest, isJunkName, extractLinks, primaryFirst, nameTokens, sameProjectName, sameProject, socialIdentity, guessQuestType, projectHost, buzzTier, nameFromQuestPlatform, ecoNameFromUrl, refCodesOf, OPPO_GATE, looksLikeChat, type BuzzInput, GENERIC_WORDS, isInfraUrl, isMarketLink, nameFromTelegramApp } from "../src/lib/screen";

const arch = (texts: string[]) => texts.map((t) => ({ text: t, chat: "c1", reactions: 0, replies: 0 }));
let pass = 0, fail = 0;
const ok = (cond: boolean, name: string) => { if (cond) { pass++; } else { fail++; console.log("FAIL:", name); } };
const bad = (name: string, detail: string) => { fail++; console.log("FAIL:", name, "—", detail); };

// 1. kartu testnet normal, nama dari token kapital
const v1 = screenMessage("[New Testnet] TZERO Season 0 is live!\nBridge Sepolia > Base Sepolia : https://sepolia-bridge.base.org/deposit\nQuest: https://app.tzero.example/points", arch(["tzero testnet live"]));
ok(v1?.name === "TZERO", `nama TZERO (dapat: ${v1?.name})`);
ok(v1?.link === "https://app.tzero.example/points", `link non-infra (dapat: ${v1?.link})`);

// 2. bukan peluang: tanpa keyword
ok(screenMessage("gm semua https://example.com", arch([])) === null, "tanpa keyword = null");

// 3. link sosial doang = null
ok(screenMessage("airdrop baru! follow https://x.com/proyek", arch([])) === null, "link sosial doang = null");

// 4. jargon nggak jadi token buzz (pelajaran Spherz GTD)
ok(JSON.stringify(nameTokens("Spherz GTD")) === '["spherz"]', `tokens Spherz GTD = ${JSON.stringify(nameTokens("Spherz GTD"))}`);

// 5. dedup containment
ok(sameProjectName("Glyph FCFS", "Glyph Early Access") === true, "containment Glyph");
ok(sameProjectName("Zerion", "Zerion Testnet") === true, "containment Zerion");

// 6. buzz naikin tier: banyak reply di 1 grup = A
const hot = arch(Array(20).fill("glyph is live")).map((r) => ({ ...r, replies: 100 }));
ok(buzzTier("Glyph", hot) === "A", `buzz hot = ${buzzTier("Glyph", hot)}`);
const v6 = screenMessage("Glyph testnet quest https://site-05.example", hot.map((r, i) => i === 0 ? { ...r, replies: 1200 } : r));
ok(v6?.tier === "A", `tier naik ke ${v6?.tier}`);

// 7. buzz C nggak menaikkan B
const tiny = arch(["glyph mentioned once"]);
const v7 = screenMessage("Glyph testnet quest https://site-05.example", tiny);
ok(v7?.tier === "B", `buzz kecil tetap B (dapat ${v7?.tier})`);

// 8. ticker alias dari kurung
ok(nameTokens("DA Chain (DAC)").includes("dac"), "alias kurung = token");

// 9. link pertama sosial, link proyek di belakang → kartu TETAP lahir (dulu hilang)
const v9 = screenMessage("New airdrop! Join https://t.me/fooairdrop and register at https://realproject.xyz/quest", arch([]));
ok(v9?.link === "https://realproject.xyz/quest", `link sosial dilewati, pakai link proyek (dapat: ${v9?.link})`);
ok(v9?.name === "Realproject", `nama dari link proyek (dapat: ${v9?.name})`);

// 10. link pertama x.com, link proyek kedua
const v10 = screenMessage("Whitelist open https://x.com/proj/status/1 more info https://anotherproj.io/wl", arch([]));
ok(v10?.link === "https://anotherproj.io/wl", `x.com dilewati (dapat: ${v10?.link})`);

// 11. root domain dua-bagian (co.uk) tidak boleh jadi nama ngawur
const v11 = screenMessage("Airdrop for https://myproject.co.uk/quest", arch([]));
ok(v11?.name === "Myproject", `co.uk → nama benar (dapat: ${v11?.name})`);

// 11b. REGRESI 1 Des: link MARKET (DEX/chart) bukan halaman proyek. Pesan
// "$LABR ... Register: t.me/LabradorHashBot/app?..." menyertakan baris
// "📌 Market : https://app.ston.fi/swap?..." — dulu link itu dipakai sebagai
// halaman proyek dan kartunya lahir bernama "Ston" (nama DEX, bukan proyek).
{
  const labr = screenMessage(
    "New Airdrops : $LABR \n🏷 Reward : $LABR For All Users\n\n🪂 Register : https://t.me/LabradorHashBot/app?startapp=515933843\n\n➖ Connect TON Wallet\n\n📌 Market :\nhttps://app.ston.fi/swap?chartVisible=false&ft=EQD&tt=GRAM",
    arch([]),
  );
  ok(labr !== null, "kartu $LABR tetap lahir walau link market ada");
  ok(labr?.link === "https://t.me/LabradorHashBot/app?startapp=515933843", `link market dilewati (dapat: ${labr?.link})`);
  ok(labr?.name === "Labrador Hash", `nama dari handle mini-app (dapat: ${labr?.name})`);
  ok(isMarketLink("https://app.ston.fi/swap?chartVisible=false") === true, "ston.fi/swap = link market");
  ok(isMarketLink("https://ston.fi/") === false, "halaman utama bursa bukan link market");
  ok(nameFromTelegramApp("https://t.me/onlytg") === "", "kanal t.me bukan mini-app");
}

// 12. benar-benar cuma kanal sosial → tetap null (jangan longgar)
ok(screenMessage("airdrop baru! join https://t.me/onlytg", arch([])) === null, "cuma t.me = null");

/* ===== AUDIT F1 (30 Nov) — regresi ditemukan lewat perbandingan V1 ===== */

// 13. TLD tidak boleh jadi nama proyek. "survey.zohopublic.com.cn" dulu → "Com".
const f13 = screenMessage("Bitget Exchange survey \n\n➡️Link : https://survey.zohopublic.com.cn/zs/75C1lG?lang=en\n\nSource : https://x.com/bitget/status/2125804887229247790\n\nbitget", arch([]));
ok(f13?.name !== "Com", `TLD bukan nama proyek (dapat: ${f13?.name})`);
ok(!!f13?.name, "pesan dengan proyek nyata tetap jadi kartu");

// 14. App store = platform, bukan proyek. "play.google.com" dulu → "Google".
const f14 = screenMessage("Claude Duet Check Email Whitelist\n\nSilahkan Tester Buat Agent Agent an, Harusanya Canggih ini\n\nhttps://play.google.com/store/apps/details?id=com.anthropic", arch([]));
ok(f14?.name !== "Google", `app store bukan nama proyek (dapat: ${f14?.name})`);

// 15. buzzTier TIDAK boleh naik dari token TLD. Yang benar-benar berbahaya =
//     TLD 4+ huruf ("online", "site", "info") karena LOLOS filter length>=4;
//     TLD 3 huruf ("com") sudah tertahan filter panjang sejak awal.
//     Arsip WAJIB berisi domain TLD itu — arsip kosong bikin uji vakum
//     (terbukti: versi pertama uji ini lolos walau fix dimatikan).
const tldArch = arch([
  "visit https://alpha.info now",
  "https://beta.online is live",
  "check https://gamma.site",
  "https://delta.tech here",
  "https://eps.link",
  "Zephyr Zephyr is trending",
  "everyone talking about ZEPHYR today",
]);
for (const tld of ["Info", "Online", "Site", "Tech", "Link"]) {
  ok(buzzTier(tld, tldArch) === null, `buzzTier("${tld}") = null (dapat: ${buzzTier(tld, tldArch)})`);
}
// kontrol positif: proyek nyata di arsip yang SAMA tetap dapat buzz
ok(buzzTier("Zephyr", tldArch) !== null, `kontrol positif: proyek nyata tetap dapat buzz (dapat: ${buzzTier("Zephyr", tldArch)})`);

// 16. dedup lewat HOST, bukan cuma nama: dua kartu beda nama satu situs.
ok(sameProject({ name: "ATLAS", links: ["https://site-15.example/x"] }, { name: "Site 14", links: ["https://site-15.example/y"] }),
  "dedup: satu host = satu proyek");
ok(sameProject({ name: "TRAC", links: ["https://faucet.trac.network"] }, { name: "TNK", links: ["https://trac.network"] }),
  "dedup: subdomain fungsi (faucet.) bukan proyek beda");
ok(!sameProject({ name: "Alpha", links: ["https://alpha.xyz"] }, { name: "Beta", links: ["https://beta.xyz"] }),
  "dedup tidak over-merge proyek berbeda");

// 17. nama tidak boleh membawa newline dari teks grup
const f17 = screenMessage("Update Rome\n\nOstia is live on Canton Tesnet \n\nAdd RPC URL: https://site-24.example", arch([]));
ok(!/\n/.test(f17?.name ?? ""), `nama tanpa newline (dapat: ${JSON.stringify(f17?.name)})`);

// 18. PORT V1: link quest platform membawa HANDLE proyek, bukan nama platform.
//     Dulu semua link galxe/zealy dibuang → peluang hilang atau jadi "Galxe".
ok(nameFromQuestPlatform("https://galxe.com/vantisxyz/campaign/abc") === "Vantisxyz",
  `galxe handle (dapat: ${nameFromQuestPlatform("https://galxe.com/vantisxyz/campaign/abc")})`);
ok(nameFromQuestPlatform("https://zealy.io/c/corvexio/questboard") === "Corvexio", "zealy handle");
// Zealy bentuk KEDUA: /cw/<komunitas>. Tautan nyata memakai ini
// (zealy.io/cw/mexc/questboard); pola /c/ saja membuat kartu jatuh ke null.
ok(nameFromQuestPlatform("https://zealy.io/cw/mexc/questboard") === "Mexc", "zealy handle /cw/");
ok(screenMessage("New Airdrop Zealy x MEXC Prize Pool : 500 Usdt for 100 Random Winners 📌Join : https://zealy.io/cw/mexc/questboard", arch([]))?.name === "Mexc",
  "kartu dari zealy /cw/");
ok(nameFromQuestPlatform("https://example.xyz/quest") === "", "bukan platform → kosong");
const f18 = screenMessage("New quest live now\n\nhttps://galxe.com/vantisxyz/campaign/abc", arch([]));
ok(f18 === null, `galxe diblokir total isDeniedHost (dapat: ${f18 ? f18.name : "null"})`);

// 19. PORT V1: ecoNameFromUrl sadar nama induk & label aksi.
//     "site-32.example" harus "Site 10", bukan "Swap".
ok(ecoNameFromUrl("https://site-32.example") === "Site 32",
  `label aksi di-skip (dapat: ${ecoNameFromUrl("https://site-32.example")})`);
ok(ecoNameFromUrl("https://faucet.trac.network") === "Trac", "subdomain fungsi di-skip");
ok(ecoNameFromUrl("https://site-12.example", "Site 99") !== "Site 99",
  `label dobel nama induk di-skip (dapat: ${ecoNameFromUrl("https://site-12.example", "Site 99")})`);

// 20. Ref/affiliate code di query param BUKAN nama proyek.
//     "site-25.example/earn?ref=AA6F0B3E" dulu jadi kartu "AA6F0B3E".
const refBody = "SITE-B GIVA\n\nhttps://site-25.example/earn?ref=AA6F0B3E\n\nIni testnet trading";
const f20 = screenMessage(refBody, arch([]));
ok(f20?.name !== "AA6F0B3E", `ref code tidak jadi nama (dapat: ${f20?.name})`);
ok(!!f20?.name, `kartu tetap dibuat dengan nama lain (dapat: ${f20?.name})`);
ok(refCodesOf(refBody).has("aa6f0b3e"), "refCodesOf menangkap ref param");

// 21. Pola "New Airdrops : NAMA" — nama proyek SETELAH titik dua.
//     Dulu label generiknya yang jadi nama kartu ("Airdrops").
const f21a = screenMessage("New Airdrops : PEX Coin\n🏷 Reward : PEX\n🪂 Register : https://site-00.example/pex", arch([]));
ok(f21a?.name === "PEX Coin", `titik dua → nama proyek utuh (dapat: ${f21a?.name})`);
const f21b = screenMessage("New Airdrops:; SITE 24\n🏷 Reward : FCFS\n\n🪂 Register : https://site-26.example", arch([]));
ok(f21b?.name === "Site 26", `titik dua + titik koma (dapat: ${f21b?.name})`);
ok(screenMessage("New Waitlist: Dead Letter Club\n\nhttps://deadletter.club", arch([]))?.name === "Dead Letter Club",
  "frasa 3 kata utuh dari titik dua");

// 22. Nama yang SEMUA katanya generik bukan kartu.
ok(screenMessage("New Airdrops : PEX Coin\n\nhttps://site-00.example/pex", arch([]))?.name !== "Airdrops",
  "label 'Airdrops' tidak pernah jadi nama kartu");

// 23. Baris pertama saja — jangan sambung dua potongan judul.
//     "Update Vantis\n\nFlash Quest Live on Krain" dulu jadi "Vantis Flash".
const f23 = screenMessage("Update Vantis\n\nFlash Quest Live on Vantis Tesnet Phase 1\n\n🚰Claim Faucet : https://site-34.example/", arch([]));
ok(f23?.name === "Vantis", `nama tidak menyeberang baris (dapat: ${f23?.name})`);

// 24. Kata perintah pembuka bukan bagian nama.
const f24 = screenMessage("Register Corvex Waitlist\n\nLink: https://site-19.example/\n- Submit email", arch([]));
ok(f24?.name === "Corvex", `'Register' dibuang dari nama (dapat: ${f24?.name})`);

// 25. Obrolan grup bukan peluang — wajib ada penanda pengumuman.
//     "Kalian masih pada garap Zulti gak bro" punya URL + lolos OPPO_GATE,
//     lalu jadi kartu bernama "Kalian". Tanpa penanda = bukan kartu.
//     Fixture WAJIB lolos OPPO_GATE — kalau tidak, uji vakum: yang menolak
//     gate pertama, bukan gate yang diuji. Tambahkan kata kunci ("airdrop",
//     "quest") supaya benar-benar sampai ke looksLikeChat.
// Teks ASLI dari DB (id 126/127), bukan karangan. Versi karangan sebelumnya
// menipu: tanpa baris link t.me, gate lolos karena alasan yang salah.
const chatA = "Kalian masih pada garap Zulti gak bro Sebetulnya zulti masih Membayar sih untuk saat ini mainkan aja bro Spin ticket Untuk dapetin $ nya bro terakhir Penarikan Saya tanggal 19 November bro\nhttps://t.me/AggAirdrop2/62339";
const chatB = "Untuk kalian yg garap kukdooo Jangan lupa selalu updrade Level perjam nya Biar Setiap jam Point kalian tambah\nhttps://t.me/AggAirdrop2/63277?single";
const chatC = "Masih jauh bang token $BASE Jesse belom puas Farming katanya https://x.com/mksvi/status/1";
ok(OPPO_GATE.test(chatA) && OPPO_GATE.test(chatB), "fixture obrolan lolos OPPO_GATE (uji tidak vakum)");
ok(looksLikeChat(chatA), "obrolan A terdeteksi sebagai obrolan");
ok(looksLikeChat(chatB), "obrolan B terdeteksi sebagai obrolan");
ok(screenMessage(chatA, arch([])) === null, "obrolan grup → null");
ok(screenMessage(chatB, arch([])) === null, "obrolan grup (kata sambung) → null");
ok(!looksLikeChat("TOON Airdrop is live\n\nhttps://toon.xyz/claim"), "pengumuman 3 baris bukan obrolan");
ok(screenMessage(chatC, arch([])) === null, "obrolan diawali kata ganti (\"Masih jauh bang\") → null");
ok(looksLikeChat(chatA), "obrolan asli A (2 baris, link t.me) tetap terdeteksi obrolan");
// 29. Pesan 2 BARIS bukan berarti berbullet. Bug lama: `hasBullet` menyertakan
//     `lines.length >= 2`, jadi setiap pesan 2 baris dianggap terstruktur dan
//     gate obrolan praktis mati (hanya menolak 2 dari 511 pesan).
//     Fixture ini: 2 baris, prosa panjang, ada kata ganti, link BUKAN sosial,
//     tidak diawali kata ganti -> satu-satunya yang bisa menolak adalah
//     hasBullet yang benar.
//     Fixture harus HANYA bisa ditolak oleh hasBullet: tanpa kata ganti di awal,
//     link bukan sosial, dan ada CHAT_MARKER di tengah supaya jalur
//     `longest>120 && hasMarker` aktif — di situ hasBullet menentukan.
//     REVISI 30 Nov: fixture ini DULU diharapkan null. Itu salah — isinya
//     "Site 9 testnet claim NFT ... https://site-10.example/claim", yaitu
//     pengumuman testnet dengan link claim proyek. Menolaknya = membuang
//     peluang nyata hanya karena penulisnya menulis santai. Aturan baru:
//     prosa + CHAT_MARKER tanpa bullet tetap obrolan HANYA kalau tidak ada
//     link proyek. Fixture dipecah dua supaya keduanya terkunci.
const chatD = "Site 9 testnet claim NFT sudah dibuka nih teman teman semuanya airdrop reward besar banget buat kalian yang sabar nunggu proses claim kelar semua ya\nhttps://site-10.example/claim";
const chatDNoLink = "Site 9 testnet claim NFT sudah dibuka nih teman teman semuanya airdrop reward besar banget buat kalian yang sabar nunggu proses claim kelar semua ya";
ok(!/^\s*(masih|untuk|kalian|kita|saya|aku|gue|gw|lu|lo|kamu|yg|yang|jadi|terus|trus|nah|oh|eh|wah|loh|kok|kan|tapi|soalnya|makanya|padahal|kayaknya|kayanya|menurut|btw|bener|benar)\b/i.test(chatD), "fixture chatD TIDAK diawali kata ganti (LEAD_PRONOUN tidak ikut menolak)");
// Tanpa link proyek: prosa + marker tetap obrolan (perilaku asli dipertahankan).
ok(looksLikeChat(chatDNoLink), "prosa + marker TANPA link proyek = obrolan");
ok(screenMessage(chatDNoLink, arch([])) === null, "prosa tanpa link proyek -> null");
// Dengan link proyek: peluang nyata, harus jadi kartu.
ok(!looksLikeChat(chatD), "prosa + marker DENGAN link proyek = bukan obrolan");
const chatDRes = screenMessage(chatD, arch([]));
ok(chatDRes !== null && chatDRes.name === "Site 10", "prosa + link proyek -> kartu Site 9");
// Tapi link tool/infra TIDAK menyelamatkan obrolan (lihat uji sol-incinerator).
ok(looksLikeChat("Check Emlig bang\n\nhttps://sol-incinerator.com/airdrop-checker"), "sapaan + link TOOL tetap obrolan");

// 28. Handle platform quest — 5 platform, bukan cuma galxe/zealy.
ok(nameFromQuestPlatform("https://galxe.com/vantisxyz/campaign/abc") === "Vantisxyz", "galxe handle");
ok(nameFromQuestPlatform("https://zealy.io/c/site-10/questboard") === "Site 10", "zealy handle");
ok(nameFromQuestPlatform("https://app.galxe.com/quest/SomeProject/GCabc") === "SomeProject", "app.galxe /quest/ segmen");
ok(nameFromQuestPlatform("https://layer3.xyz/quests/site-10-quest") === "Site 10 Quest", "layer3 lewati /quests/");
ok(nameFromQuestPlatform("https://questn.com/q/vantisxyz") === "Vantisxyz", "questn lewati /q/");
ok(nameFromQuestPlatform("https://taskonx.example/quest/734227935") === "", "taskonx ID numerik bukan nama");

// 26. Pengumuman nyata TETAP lolos gate (kontrol positif untuk uji 25).
ok(screenMessage("TOON Airdrop is live\n\nhttps://toon.xyz/claim", arch([]))?.name === "TOON",
  "pengumuman dengan kata 'airdrop' tetap jadi kartu");
ok(screenMessage("New Waitlist: Ankou\n\nhttps://ankou.xyz/", arch([]))?.name === "Ankou",
  "pengumuman dengan kata 'waitlist' tetap jadi kartu");

// 27. Kata ganti Indonesia bukan nama kartu.
for (const w of ["Kalian", "Untuk", "Yang", "Jangan", "Semua"]) {
  ok(screenMessage(`${w} airdrop testnet live\n\nhttps://example-${w.toLowerCase()}.xyz/`, arch([]))?.name !== w,
    `kata "${w}" tidak jadi nama kartu`);
}

// 30. BUZZ: kata umum Indonesia tidak boleh jadi token buzz.
//     Terukur sebelum fix: "kalian", "untuk", "masih", "belum", "bisa",
//     "jangan", "lagi", "semua" SEMUA dapat tier A — dan tier A memicu notif.
const buzzArch = arch([
  { text: "kalian untuk masih belum bisa jangan lagi semua buat cara gratis", chat: "a", reactions: 0, replies: 0 },
  { text: "kalian untuk masih belum bisa jangan lagi semua buat cara gratis", chat: "b", reactions: 0, replies: 0 },
  { text: "kalian untuk masih belum bisa jangan lagi semua buat cara gratis", chat: "c", reactions: 0, replies: 0 },
]);
// AUDIT F1c: baris-1 yang MENYAPA ORANG di akhir = obrolan, bukan judul.
ok(looksLikeChat("Check Emlig bang\n\nhttps://sol-incinerator.com/airdrop-checker") === true, "sapaan di akhir baris-1 = obrolan");
ok(looksLikeChat("Cek WL UNSEN") === false, "judul pendek tanpa sapaan tetap kartu");
ok(looksLikeChat("SITE-B GIVA\n\nhttps://site-25.example/earn?ref=AA6F0B3E") === false, "pengumuman + link proyek tetap kartu");
// Host tool generik bukan identitas proyek.
// Dua jalur berbeda harus diuji terpisah: (a) root persis, (b) regex host
// (subdomain seperti "checker.foo.com"). Menguji hanya (a) membuat NC-4 PASS palsu.
ok(isInfraUrl("https://sol-incinerator.com/airdrop-checker") === true, "tool checker = infra (root)");
ok(isInfraUrl("https://checker.someproject.io") === true, "subdomain checker = infra (regex host)");
ok(isInfraUrl("https://app.checker.xyz/claim") === true, "label checker di tengah = infra");
ok(isInfraUrl("https://revoke.cash") === true, "revoke.cash = infra");
ok(isInfraUrl("https://make.fun/coin") === false, "make.fun BUKAN infra");
ok(isInfraUrl("https://site-25.example/earn") === false, "site-25.example BUKAN infra");
ok(screenMessage("Check Emlig bang\n\nhttps://sol-incinerator.com/airdrop-checker", []) === null, "obrolan + link tool = null");

// AUDIT F1b: kata kerja/sapaan obrolan Indonesia yang dulu jadi NAMA KARTU.
// "Garap ini Rame + Gratis ga usah Verify Wallet" -> kartu "Garap" tier A.
for (const w of ["garap","gasiin","gas","coba","ikut","buruan","modal","rame","bang","mas","nih","sih","aja"]) {
  ok(nameTokens(w).length === 0, `nameTokens("${w}") kosong (kata obrolan ID)`);
}
// Kontrol positif: kata kerja Inggris TIDAK boleh masuk daftar — "make" adalah
// bagian domain nyata make.fun. Regresi ini pernah terjadi dan membunuh
// ecoNameFromUrl("make.fun").
ok(GENERIC_WORDS.has("make") === false, "make TIDAK di GENERIC_WORDS (regresi F1b)");
ok(ecoNameFromUrl("https://make.fun/coin") === "Make", `make.fun -> ${ecoNameFromUrl("https://make.fun/coin")}`);
ok(ecoNameFromUrl("https://x.com/foo") === "X", "x.com -> X (dibuang pipeline, bukan di sini)");

for (const w of ["kalian","untuk","masih","belum","bisa","jangan","lagi","semua","buat","cara","gratis"]) {
  // Uji LAPIS 1 secara langsung. `buzzTier(w) === null` saja VAKUM: null bisa
  // datang dari guard df / tidak-ada-di-arsip, bukan dari GENERIC_WORDS.
  ok(nameTokens(w).length === 0, `nameTokens("${w}") kosong (kata umum)`);
  ok(buzzTier(w, buzzArch) === null, `kata umum "${w}" bukan token buzz`);
}

// 31. BUZZ: nama proyek PENDEK tetap dapat tier. Filter `length >= 4` dulu
//     membuang KAI/PEX/MMIX/Law/IPX sehingga 12 kartu kehilangan tier.
//     Fixture WAJIB memuat token yang diuji — buzzArch di atas cuma berisi kata
//     umum, jadi PEX/KAI otomatis null dan ujinya vakum.
//     CATATAN: helper `arch()` memberi chat "c1" ke SEMUA pesan, jadi
//     `chats.size` selalu 1. Fixture yang butuh >1 chat wajib dibuat manual.
const projShortArch: BuzzInput[] = [
  { text: "PEX Exchange airdrop FCFS", chat: "a", reactions: 10, replies: 20 },
  { text: "KAI Kaisar Season 0 live", chat: "b", reactions: 5, replies: 10 },
];
//     Yang diuji: token pendek TIDAK dibuang filter panjang. Sebelum fix,
//     `length >= 4` membuat PEX/KAI -> null total. Sekarang dapat tier (C).
ok(buzzTier("PEX", projShortArch) !== null, `proyek pendek PEX dapat tier (dapat: ${buzzTier("PEX", projShortArch)})`);
ok(buzzTier("KAI", projShortArch) !== null, `proyek pendek KAI dapat tier (dapat: ${buzzTier("KAI", projShortArch)})`);

// 32. BUZZ: nama proyek yang disebut banyak chat dapat tier tinggi.
const projArch: BuzzInput[] = [
  { text: "Aurex testnet live", chat: "a", reactions: 100, replies: 500 },
  { text: "Aurex airdrop", chat: "b", reactions: 80, replies: 400 },
  { text: "Aurex quest", chat: "c", reactions: 60, replies: 300 },
];
// Syarat A: (chats>=3 && replies>=300) || replies>=1000. Fixture: 3 chat, 1200 reply.
ok(buzzTier("Aurex", projArch) === "A", `proyek nyata 3 chat + replies -> ${buzzTier("Aurex", projArch)}`);

// 33. BUZZ: token yang muncul di hampir SEMUA pesan bukan identitas proyek.
const spamArch = arch(Array.from({length: 50}, (_, i) => ({
  text: `promo besar hari ini ${i}`, chat: `c${i}`, reactions: 0, replies: 0,
})));
ok(buzzTier("promo", spamArch) === null, "kata di hampir semua pesan bukan token buzz");


// ============ AUDIT F1d (30 Nov) ============
// Token pembentuk-acara tidak boleh membuktikan dua kartu satu proyek.
{
  const pairs: Array<[string,string,boolean]> = [
    ["Brellan Checker","Site 18 Checker",false],
    ["Vicehood Checker","CyberThrone Checker",false],
    ["Bitget Survey","BINANCE SURVEY",false],
    ["VOICE Clusters","Voice Vote",false],
    // token KHAS tetap harus dedup
    ["Aurex Labs","Peringatan Aurex",true],
    ["Aurex Still","Aurex Raffle",true],
    ["Spherz Applications","Peluncuran Spherz",true],
    ["Site 27 Genesis","Site 27 Stages",true],
    // containment tetap jalan
    ["Site 11","Site 11",true],
    ["RGB Stone","RGBSTONE",true],
  ];
  for (const [a,b,want] of pairs) {
    ok(sameProjectName(a,b) === want, `dedup "${a}" vs "${b}" -> ${want}`);
  }
}
// Kartu yang semua link-nya platform/sosial TIDAK lagi dikunci tier B.
// Fixture: 3 chat berbeda membahas Aurex, reply banyak -> buzz A.
{
  const hot = [
    ...Array(4).fill(0).map(() => ({ text: "aurex testnet seru", chat: "c1", reactions: 0, replies: 500 })),
    ...Array(4).fill(0).map(() => ({ text: "aurex claim", chat: "c2", reactions: 0, replies: 500 })),
    ...Array(4).fill(0).map(() => ({ text: "aurex live", chat: "c3", reactions: 0, replies: 500 })),
  ];
  ok(buzzTier("Aurex", hot) === "A", `fixture buzz Aurex = ${buzzTier("Aurex", hot)}`);
  const v = screenMessage("Aurex testnet live\nJoin: https://t.me/siteofficial", hot);
  ok(v !== null, "kartu link-sosial-saja tetap dibuat");
  ok(v?.tier === "A", `tier ikut buzz, bukan dikunci B (dapat: ${v?.tier})`);
}
// Kontrol negatif: tanpa buzz, cabang platform tetap B.
{
  const cold = arch(["obrolan lain sama sekali"]);
  const v = screenMessage("Nodiens testnet\nhttps://t.me/nodiens", cold);
  ok(v !== null && v?.tier === "B", `tanpa buzz tetap B (dapat: ${v?.tier})`);
}

// AUDIT F1d: faucet/bridge jaringan publik BUKAN identitas proyek.
{
  ok(projectHost("https://faucet.giva.example") === "", "faucet.giva.example bukan identitas");
  ok(projectHost("https://faucet.trac.network") === "", "faucet.trac.network bukan identitas");
  ok(projectHost("https://bridge.base.org") === "", "bridge.base.org bukan identitas");
  ok(projectHost("https://testnet.aurex.example") === "aurex.example", "testnet. tetap identitas proyek");
  ok(projectHost("https://site-07.example") === "site-07.example", "app. tetap identitas proyek");
  // dua proyek berbeda yang memakai faucet jaringan sama TIDAK boleh dedup
  const a = { name: "Aurex", links: ["https://p202f09.example/", "https://faucet.giva.example/#/"] };
  const b = { name: "Corvex", links: ["https://site-25.example/earn", "https://faucet.giva.example"] };
  ok(sameProject(a, b) === false, "Aurex vs Corvex (faucet giva sama) bukan proyek sama");
  // kontrol positif: host proyek sama tetap dedup
  const c = { name: "ATLAS", links: ["https://site-16.example/?ref=A"] };
  const d = { name: "GlobeMarket", links: ["https://site-16.example/?ref=B"] };
  ok(sameProject(c, d) === true, "host proyek sama tetap dedup");
}

// ── F1e: nama kartu harus identitas proyek, bukan kata pembuka pesan ────────
// Ditemukan saat MENAMPILKAN funnel: dua nama ini lolos screening di populasi
// nyata. "Kode" = kata Indonesia yang sudah ada padanan Inggrisnya ("code") di
// daftar; "HYPE" = potongan nama proyek "OpenHype" setelah "OPEN" (kata
// perintah, ada di NAME_DENY) dibuang.
{
  const arsip: any[] = [];
  const a = screenMessage("Kode viral terbaru😂 https://site-01.example/r/KJX27KQ SPOTMARK #UPDATE VANTIS", arsip);
  ok(a?.name !== "Kode", `"Kode viral" bukan nama kartu (dapat ${JSON.stringify(a?.name)})`);
  ok(a?.name === "Site 01" || a?.name === undefined, `"Kode viral" jatuh ke host → Vantis (dapat ${JSON.stringify(a?.name)})`);

  const b = screenMessage("OPEN HYPE https://site-23.example/?referral_code=d0403094508e - konak new/airdrop wallet dan email", arsip);
  ok(b?.name !== "HYPE", `"OPEN HYPE" bukan nama kartu (dapat ${JSON.stringify(b?.name)})`);
  ok(b?.name === "Site 23", `"OPEN HYPE" jatuh ke host → Site 21 (dapat ${JSON.stringify(b?.name)})`);

  // Kontrol: nama proyek yang MENGANDUNG kata itu tetap hidup.
  const c = screenMessage("Site 18 airdrop live https://site-18.example/claim", arsip);
  ok(c?.name === "Site 18", `nama dari teks tidak ikut terbunuh (dapat ${JSON.stringify(c?.name)})`);
}

// ── F1g: nama CHAIN bukan nama proyek + bukan sumber buzz ──────────────────
// Terukur di DB produksi: kartu #146 "BASE" (isi "Finally akhirnya $BASE TGE")
// dan #170 "TON" (isi "TON FISH Airdrop"). Nama chain muncul di hampir semua
// pesan airdrop → buzz palsu (BASE dapat tier A dari 14 pesan chain).
{
  const arsip: any[] = [];
  const a = screenMessage("Finally akhirnya $BASE TGE 2666\nSC : https://x.com/mksvibe/status/2124507603686306244", arsip);
  ok(a?.name !== "BASE", `"$BASE" bukan nama kartu (dapat ${JSON.stringify(a?.name)})`);

  const b = screenMessage("TON FISH Airdrop\nReward Pools $260,000\nRegister : https://t.me/SampleBot?startapp=r_XQBjXrVNahms", arsip);
  ok(b?.name !== "TON", `"TON FISH" bukan kartu bernama TON (dapat ${JSON.stringify(b?.name)})`);

  // Buzz: nama chain tidak boleh memberi tier. Arsip 3 chat penuh kata BASE.
  const buzzArsip = Array.from({ length: 6 }, (_, i) => ({
    text: `BASE chain update ${i}`, chat: `c${i % 3}`, reactions: 5, replies: 2,
  }));
  ok(buzzTier("BASE", buzzArsip) === null, `buzzTier("BASE") = null (dapat ${buzzTier("BASE", buzzArsip)})`);
  // Kontrol positif: proyek nyata di atas chain itu tetap dapat buzz.
  const real = Array.from({ length: 6 }, (_, i) => ({
    text: `Finally airdrop ready ${i}`, chat: `c${i % 3}`, reactions: 5, replies: 2,
  }));
  ok(buzzTier("Finally", real) === "B", `buzzTier("Finally") tetap B (dapat ${buzzTier("Finally", real)})`);
}

// ── guessQuestType: bentuk jamak (30 Nov) ─────────────────────────────────
// `\bquest\b` TIDAK cocok dengan "quests": huruf `s` = word char, jadi tak ada
// word boundary di antara keduanya. Akibat terukur: kartu yang teksnya
// "site-08.example/quests" dan "Complete All Quests" jatuh ke `other`.
// Perbaikan sengaja SEMPIT — hanya bentuk jamak dari kata yang sudah ada.
// Bare "task" dan frasa "complete all task" DITOLAK: diukur menelan 22 kartu
// waitlist/NFT jadi quest (mayoritas salah), karena template "New Waitlist: X
// ➖ Complete All Task ➖ Submit EVM Address" memakai kata itu juga.
{
  const cases: Array<[string, string, string]> = [
    ["ZENTRA https://site-08.example/quests?ref=ZNT-DBA86E konak email", "quest", "path /quests"],
    ["Update Ryfinite ➡️ Complete All Quests ➖ Collect", "quest", "frasa Quests jamak"],
    ["Do 3 missions this week", "quest", "missions jamak"],
    ["New quest live now https://galxe.com/x/campaign/1", "quest", "quest tunggal tetap"],
    // kontrol negatif: template waitlist TIDAK boleh jadi quest
    ["New Waitlist: ZOLK 🪂 Register : https://site-38.example/ ➖ Complete All Task ➖ Submit EVM Address", "waitlist", "template waitlist tetap waitlist"],
    ["New Whitelist: SITE 20 ➡️ Register: https://site-22.example ➖ Complete All Tasks", "nft", "whitelist tetap nft"],
    ["Join https://t.me/foo_bot and follow us", "social", "sosial tetap sosial"],
    // label pembuka menang atas metadata acara (template agregator)
    ["New Waitlist: MMIX Districts ➖ Complete All Task ➖ Submit EVM Address ➖ Supply : 3,000 ➖ Mint Price : Free", "waitlist", "label Waitlist pembuka (bukan nft)"],
    // bug bounty — platform/frasa spesifik
    ["[P1] Immunefi: Acme Bridge $100k bounty — audit report to immunefi.com", "bounty", "immunefi platform"],
    ["Sherlock contest live: vault accounting — sherlock.xyz/audits", "bounty", "sherlock platform"],
    ["New Bug Bounty on Cantina: swap router — cantina.xyz", "bounty", "frasa bug bounty"],
    // kontrol negatif: kata bounty di tengah teks non-bounty tidak boleh menelan
    ["New Waitlist: BOUNTY Hunt ➖ Register https://site-09.example", "waitlist", "nama mengandung bounty ≠ jenis bounty"],
    ["New Whitelist: SITE 20 ➡️ Register: https://site-22.example ➖ Complete All Task", "nft", "label Whitelist pembuka tetap nft"],
    ["New Whitelist: Brellan ➡️ Register: https://site-28.example ➖ Scroll down & click on waitlist", "nft", "waitlist di tengah = langkah, bukan label"],
    ["Pixelateids Checker Updated • 86 moved up from the waitlist • One of ones revealed", "nft", "kabar waitlist: 'waitlist' di tengah tak boleh jadi label"],
    // `campaign` = wadah quest (URL /campaigns/ di Site-a, Rally, Jumper)
    ["[Update] VANTIS Kode: STAKINGREWARD https://site-01.example/campaigns/find-the-secret-code-4", "quest", "URL /campaigns/ = quest"],
    ["Update Rally 4 New RLP Campaigns Are Live ➡️ Completed Here : https://site-06.example/campaigns", "quest", "frasa Campaigns = quest"],
    // kontrol negatif: 'campaign' pada teks non-quest tidak boleh menelan
    ["Safepal FCFS Airdrop tomorrow https://x.com/safepal/status/2125499942718542224", "other", "airdrop tanpa sinyal garapan tetap other"],
  ];
  for (const [text, want, label] of cases) {
    const got = guessQuestType(text);
    if (got === want) ok(true, `questType ${label} (${got})`);
    else bad(`questType ${label}`, `harap ${want}, dapat ${got}`);
  }
}

// ── dedup identitas sosial + token-prefix ketat (30 Nov) ──────────────────
// Dua bug nyata yang tertangkap saat apply merge ke DB hidup:
//  (a) `projectHost("x.com/<handle>")` = "" by design → dua kartu yang hanya
//      menautkan post X/mini-app yang SAMA tidak pernah terlihat duplikat
//      (4 pasang hidup: voicecc, SampleBot, saturn_credit, polyx_market).
//  (b) token-prefix versi longgar menempelkan "Zero Guy" (pe31d81.example) ke
//      "Zeroni" (zeroni.art) hanya karena "zero" ⊂ "zeroni".
{
  const cases: Array<[string, string[], string, string[], boolean, string]> = [
    // (a) identitas sosial
    ["VOICE Clusters", ["http://voice.cc/socialcamp", "https://x.com/voicecc/status/1"], "Voice Vote", ["https://x.com/voicecc/status/2"], true, "handle X sama = satu proyek"],
    ["Tonfish FEED", ["https://t.imem.me/tonfish_en/25/1", "https://t.me/SampleBot?startapp=r_X"], "TOON", ["https://t.me/SampleBot?startapp=r_fZ"], true, "mini-app t.me sama = satu proyek"],
    ["STRN", ["https://x.com/saturn_credit/status/2127"], "Saturn", ["https://x.com/saturn_credit/status/2125"], true, "post X beda, handle sama"],
    // agregator: satu handle memuat banyak proyek → BUKAN identitas
    ["Site 11", ["https://launch.site-13.example/x"], "MBTC", ["https://x.com/AggAirdrop1/status/1"], false, "handle agregator bukan identitas"],
    ["Alpha", ["https://x.com/i/status/1"], "Beta", ["https://x.com/i/status/2"], false, "x.com/i/ bukan handle"],
    ["Alpha", ["https://t.me/aggairdrop5/129998"], "Beta", ["https://t.me/aggairdrop5/130001"], false, "post kanal t.me bukan identitas"],
    // (b) token-prefix ketat
    ["Zero Guy", ["http://pe31d81.example/mint"], "Zeroni", ["https://x.com/zeroniNFT/status/1"], false, "zero⊄zeroni: beda proyek"],
    ["Site 11", ["https://launch.site-13.example/firing"], "Site 11 First", ["https://x.com/SITE11_Giva/status/1"], true, "token prefix: site-11 ⊂ site-11x"],
    ["Tap Tap", ["https://t.me/AgeOfGramApp/ageofgram?startapp=x"], "Site 31", ["https://site-33.example/"], false, "3 huruf tidak menempel"],
    ["Aurex", ["https://p202f09.example/"], "Corvex", ["https://site-25.example/earn"], false, "nol token sama"],
    ["Aurex Still", ["https://t.me/aggairdrop5/129998"], "Aurex", ["https://site-35.example/"], true, "nama containment tetap jalan"],
    // (c) REGRESI 1 Des: containment normName tanpa syarat panjang menyatukan
    // proyek BERBEDA. Terukur di data nyata: "Base" ⊂ "BasePaint" (bridge.base.org
    // vs basepaint.xyz) dan "FISH" ⊂ "Tonfish FEED" (dua situs beda, tanpa
    // identitas sosial bersama) — kartu kedua dibuang tanpa jejak.
    ["Base", ["https://bridge.base.org/deposit"], "BasePaint", ["https://basepaint.xyz/"], false, "base⊄basepaint: beda proyek"],
    ["Tonfish FEED", ["https://tonfish.example/"], "FISH", ["https://fish.example/"], false, "fish⊄tonfish: beda proyek"],
    // tapi containment pendek TETAP sah kalau ada bukti struktural
    ["Tonfish FEED", ["https://t.me/SampleBot?startapp=r_X"], "FISH", ["https://t.me/SampleBot?startapp=r_X"], true, "sosial sama menutup containment pendek"],
    ["Corvex", ["https://site-25.example/"], "SITE-B GIVA", ["https://site-25.example/x"], true, "host sama menutup containment pendek"],
    ["PEXEL", ["https://site-27.example"], "PEX", ["https://site-27.example/register"], true, "host sama: PEXEL vs PEX"],
    // (d) DEDUP_STOP harus berlaku juga di sameProject, bukan cuma di
    // sameProjectName. Tanpa filter itu, kata pembentuk-acara ("checker",
    // "survey") jadi bukti dedup dan kartu kedua dibuang tanpa jejak — pola
    // yang dulu menghilangkan Checker x3 & Survey x2.
    ["Brellan Checker", ["https://site-29.example/"], "Site 18 Checker", ["https://site-20.example/"], false, "checker bukan bukti dedup"],
    ["Bitget Survey", ["https://bitget.com/survey"], "Binance Survey", ["https://binance.com/survey"], false, "survey bukan bukti dedup"],
    // (e) identitas sosial = bukti dedup walau nama TIDAK berhubungan sama
    // sekali (tidak ada containment, tidak ada token bersama).
    ["Nova", ["https://t.me/SameBot?startapp=x"], "Zeta", ["https://t.me/SameBot?startapp=y"], true, "bot Telegram sama = satu proyek"],
    ["Nova", ["https://x.com/samehandle/status/1"], "Zeta", ["https://x.com/samehandle/status/2"], true, "handle X sama = satu proyek"],
    // (f) kata BENDA umum kripto bukan bukti dedup: "wallet" termuat di
    // "site-f" dulu menyatukan dua proyek berbeda.
    ["LF Wallet", ["https://t.me/LFWallet_AirdropBot?start=ref1"], "Corvex Wallet", ["https://site-37.example/"], false, "wallet bukan bukti dedup"],
    ["Trustwallet Gacha", ["https://trustwallet.com/x"], "Corvex Wallet", ["https://site-37.example/"], false, "wallet bukan bukti dedup (2)"],
  ];
  for (const [an, al, bn, bl, want, label] of cases) {
    const got = sameProject({ name: an, links: al }, { name: bn, links: bl });
    if (got === want) ok(true, `dedup ${label}`);
    else bad(`dedup ${label}`, `harap ${want}, dapat ${got}`);
  }
  ok(socialIdentity("https://x.com/VoiceCC/status/1") === "x:voicecc", "socialIdentity lowercase handle");
  ok(socialIdentity("https://x.com/AggAirdrop1/status/1") === "", "socialIdentity buang agregator");
  ok(socialIdentity("https://t.me/SampleBot") === "", "t.me tanpa startapp bukan identitas");
  ok(socialIdentity("https://t.me/SampleBot?startapp=r_X") === "tg:samplebot", "t.me startapp = identitas");
  ok(socialIdentity("bukan url") === "", "URL rusak = kosong");
}
// REGRESI 1 Des: nama yang SEMUA katanya generik dulu dibuang tanpa syarat, jadi
// "DROP KITTY" (dropkitty.xyz) hilang total — "code" dan "kitty" dua-duanya ada
// di GENERIC_WORDS. Sekarang host halaman proyek jadi bukti.
{
  const kitty = screenMessage("New Waitlist: DROP KITTY  🪂 Register : https://dropkitty.xyz/?apply=1", []);
  ok(kitty !== null, "DROP KITTY tidak lagi dibuang guard semua-generik");
  ok(kitty?.name === "DROP KITTY", `nama DROP KITTY utuh (dapat: ${kitty?.name})`);
  // kontrol negatif: nama generik TANPA bukti host tetap ditolak. (Nama harus
  // benar-benar semua-generik — "New Airdrops" saja tidak cukup karena host
  // example.com lalu jadi nama "Example" lewat ecoNameFromUrl.)
  const bogus = screenMessage("New Waitlist: DROP KITTY  🪂 Register : https://someothersite.xyz/x", []);
  ok(bogus === null, "nama generik tanpa bukti host tetap ditolak");
}

// REGRESI 3 Des: URL menempel emoji hilang dari extractLinks → kartu Litva
// cuma menyimpan link docs, bukan testnet.litva.example yang disebut lebih dulu.
{
  const teks = "Reminder bang, tinggal lempar ke agentmu aja\n\n➡️https://testnet.litva.example\n\n📖Detail: https://docs.litva.example/overview/usdlitva-and-usdzkltc";
  const links = extractLinks(teks);
  ok(links.includes("https://testnet.litva.example"), `URL beremoji ikut (dapat: ${links.join(" | ")})`);
  ok(links.includes("https://docs.litva.example/overview/usdlitva-and-usdzkltc"), "link docs tetap ikut");
  ok(links[0] === "https://testnet.litva.example", `urutan alami: testnet dulu (dapat: ${links[0]})`);
  const v = screenMessage(teks, []);
  ok(v !== null, "pesan Litva jadi kartu");
  ok(v?.link === "https://testnet.litva.example", `link pilihan = testnet (dapat: ${v?.link})`);
  const saved = primaryFirst(v!.link, v!.links);
  ok(saved[0] === "https://testnet.litva.example", `links tersimpan: primary di depan (dapat: ${saved[0]})`);
  ok(saved.filter((u) => u === "https://testnet.litva.example").length === 1, "primary tidak terduplikasi");
  // kontrol negatif: URL yang sama dua kali tetap satu
  ok(primaryFirst("https://a.example/x", ["https://a.example/x", "https://a.example/x", "https://b.example/y"]).length === 2,
     "primaryFirst dedupe");
  // Audit 3 Des: duplikat di EKOR (bukan vs primary) dulu lolos → backfill #191 dapat docs 2x.
  ok(primaryFirst("https://a.example/x", ["https://b.example/y", "https://b.example/y", "https://a.example/x"]).length === 2,
     "primaryFirst dedupe ekor");
}

// ---- P0/P0b/P1 screener (9 Des) ----
{
  // P0: URL "buat tautan" cuma hidup di entities, tidak di teks.
  const body = "[New Airdrop] BeeGifts — klaim hadiah lewat bot";
  ok(screenMessage(body, []) === null && lastGate() === "nohttp", "P0 kontrol: tanpa link = gugur nohttp");
  const v = screenMessage(body, [], ["https://t.me/BeeGft_bot?startapp=abc"]);
  ok(v !== null, "P0: link tersembunyi menyelamatkan pesan");
  ok(v?.links.includes("https://t.me/BeeGft_bot?startapp=abc"), `P0: link tersembunyi tersimpan (dapat: ${v?.links.join(" | ")})`);
  // sampah non-http dari entities tidak boleh jadi link
  ok(screenMessage(body, [], ["javascript:alert(1)", "BeeGft_bot"]) === null, "P0: entity non-http diabaikan");
}
{
  // P0b: digest/recap = banyak proyek dalam satu pesan → bukan kartu.
  const recap = "Daily Recap ASC — 9 Des\n1. Zulti spin\n2. Kukdo upgrade\nhttps://t.me/airdropasc/95201";
  ok(screenMessage(recap, []) === null && lastGate() === "digest", "P0b: Daily Recap gugur[digest]");
  ok(screenMessage("AIRDROP TODAY vs YESTERDAY\nhttps://t.me/airdropasc/95000", []) === null, "P0b: AIRDROP TODAY gugur");
  ok(!looksLikeDigest("New Testnet: Lumen season 2 live\nhttps://app.lumen.xyz/quest"), "P0b kontrol: kartu normal bukan digest");
  ok(screenMessage("New Testnet: Lumen season 2 live\nhttps://app.lumen.xyz/quest", []) !== null, "P0b kontrol: kartu normal tetap lolos");
}
{
  // P1: kata ganti / kata umum tidak boleh jadi nama kartu.
  const refs = refCodesOf("kode viral https://site-01.example/?ref=KJX27KQ");
  for (const w of ["Kalian", "Untuk", "Garap", "Land", "BSC", "Yang", "Masih"]) ok(isJunkName(w, refs), `P1: "${w}" = nama sampah`);
  ok(!isJunkName("DROP KITTY", refs), "P1 kontrol: DROP KITTY tetap nama sah");
  ok(!isJunkName("Zulti", refs), "P1 kontrol: Zulti tetap nama sah");
  ok(isJunkName("KJX27KQ", refs), "P1: ref code tetap ditolak");
  // kartu sampah live: body asli dari DB
  ok(screenMessage("Land lagi bang, yang belum claim segera claim.\n\nMasih bisa garap yaaa\nKonteks garapan: https://t.me/aggairdrop4/56848", []) === null, "P1 live #134 Land gugur");
  ok(screenMessage("📣 $LWT nya juga jangan lupa amanin, token udah di deploy di BSC Network, tinggal nunggu TGE aja soon 😉\n\n➡️ https://t.me/AggAirdrop2/61406", []) === null, "P1 live #142 BSC gugur");
  // P0 lanjutan: link komentar & artikel berita bukan peluang (kartu live #289/#290)
  ok(isJunkName("End", refs) && isJunkName("Transfer", refs), "P1: End/Transfer nama sampah");
  // link komentar tidak pernah jadi kartu (gugur di gate chat/nama, bukan aturan khusus)
  ok(screenMessage("Airdrop makin rame nih\nhttps://t.me/SampleChannel7/95872?comment=4624687", []) === null, "P0: link komentar tidak jadi kartu");
  ok(screenMessage("Dua tekanan regulasi menghantam KU Coin di Eropa\nhttps://channel-aer.example/id/blogs/dua-tekanan-regulasi", []) === null
     && lastGate() === "news", "P0: artikel blog gugur[news]");
  // blog KAMPANYE bukan berita (false positive #74 Trustwallet Gacha)
  ok(looksLikeDigest("Trustwallet Gacha Gr") === false, "kontrol: nama kampanye bukan digest");
  const tw = screenMessage("Free Pokemon card campaign\nhttps://trustwallet.com/id/blog/campaigns/free-pokemon-card", []);
  ok(tw !== null, `P0 kontrol: blog kampanye tetap lolos (dapat: ${tw ? tw.name : "gugur:" + lastGate()})`);
  ok(screenMessage("New Testnet: Ostia live\nhttps://site-24.example", []) !== null, "P0 kontrol: kartu testnet tetap lolos");
}

console.log(`\n${pass} PASS / ${fail} FAIL`);
process.exit(fail ? 1 : 0);
