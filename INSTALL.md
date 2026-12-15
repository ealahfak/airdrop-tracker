# Hermes Airdrop Tracker — Instalasi

Tracker airdrop: screening heuristik peluang, kartu kerja, eksekusi quest lewat agent,
notifikasi Telegram. Next.js + SQLite. Nol layanan eksternal wajib.

## 1. Prasyarat

| Komponen | Versi | Wajib |
|---|---|---|
| Node.js | >= 20 (diuji 24.x) | ya |
| npm | >= 10 | ya |
| Python | >= 3.11 | untuk script `scripts/*.py` (opsional) |
| systemd | — | hanya kalau mau jalan sebagai service |

`better-sqlite3` kompilasi native; butuh `build-essential` + `python3` saat `npm ci`:

```bash
sudo apt install -y build-essential python3
```

## 2. Ambil kode

```bash
git clone https://github.com/ealahfak/airdrop-tracker.git
cd airdrop-tracker
```

## 3. Dependency

```bash
npm ci
```

## 4. Konfigurasi

```bash
cp .env.example .env.local
```

Isi minimal di `.env.local`:

```bash
APP_PIN=123456                      # PIN login web (wajib, ganti)
CRON_TOKEN=ganti-token-acak-32char   # Bearer untuk /api/cron/*
TELEGRAM_BOT_TOKEN=                 # opsional: notifikasi + perintah bot
TELEGRAM_ALLOWED_ID=                # opsional: user id Telegram yang boleh perintah bot
```

Variabel lain (opsional):

- `TELEGRAM_CHAT_ID`, `TELEGRAM_THREAD_ID` — tujuan notifikasi (grup/topik).
- `TG_API_ID`, `TG_API_HASH` — kredensial aplikasi Telegram untuk userbot pembaca channel.
- `HAT_DB` — path DB lain (default `data/airdrop.db`).
- `HAT_REPO_DIR` — root project bila dijalankan dari luar folder.

Database dibuat otomatis saat start (`CREATE TABLE IF NOT EXISTS`), tidak ada langkah migrasi.

## 5. Build & jalankan

```bash
npm run build
npm start -- -p 3112
```

Buka `http://127.0.0.1:3112`, login dengan `APP_PIN`.

Cek kesehatan tanpa login:

```bash
curl -s http://127.0.0.1:3112/api/health
```

## 6. Jalankan permanen (systemd user unit)

`~/.config/systemd/user/airdrop-tracker.service`:

```ini
[Unit]
Description=Airdrop Tracker
After=network.target

[Service]
WorkingDirectory=/path/ke/airdrop-tracker
Environment=NODE_ENV=production
Environment=TZ=Asia/Jakarta
ExecStart=/usr/bin/node node_modules/next/dist/bin/next start --port 3112 -H 127.0.0.1
Restart=always

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now airdrop-tracker.service
```

## 7. Cron opsional

Semua script cron memakai `CRON_TOKEN` sebagai Bearer ke endpoint `/api/cron/*`.

```bash
# poll pesan Telegram tiap 5 menit
*/5 * * * * curl -s -H "Authorization: Bearer $CRON_TOKEN" http://127.0.0.1:3112/api/cron/poll
```

Script Python (`scripts/hat-poll.sh`, `scripts/hat-exec-gated.sh`, `scripts/hat-enrich.py`, dst.)
dijalankan dengan penerjemah Python sistem; lihat header tiap file untuk argumennya.

## 8. Verifikasi instalasi

```bash
curl -s http://127.0.0.1:3112/api/health          # {"ok":true,...}
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3112/    # 200
```

## 9. Uninstall

```bash
systemctl --user disable --now airdrop-tracker.service
rm -rf /path/ke/airdrop-tracker
```

Data ada di `data/airdrop.db` (ikut terhapus bila folder dihapus).

## Catatan keamanan

- `.env.local` tidak pernah masuk git; jangan commit.
- `data/` berisi DB, log, dan backup — sudah di-ignore.
- PIN hanya cookie `at_auth` (hash SHA-256), tidak ada akun/password terpisah.

## Komponen opsional (tidak disertakan)

Beberapa fitur lanjutan memanggil perkakas di luar repo. Tanpa komponen ini aplikasi
inti tetap jalan; fitur terkait akan no-op atau gagal dengan pesan jelas.

- **AA CLI** (`aa`) — executor quest. Pasang sendiri lalu set `AA_BIN` (default `aa` di PATH)
  dan `AA_CWD` (default `./vendor/airdrop-agent`).
- **Wallet wrapper** — hanya untuk jalur signing. Set `HAT_WM_BIN` ke path binary-nya.
- **Home AA** — default `./data/aa-home` (bisa dioverride `AA_HOME`).

Semua path default di repo bersifat relatif terhadap root repo; override lewat env
`HAT_REPO_DIR`, `HAT_DB`, `HAT_SCRIPTS`, `HAT_AIRDROP_ROOT`, `HAT_AA_BIN`, `HAT_AA_PY`.
