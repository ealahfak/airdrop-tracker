# Hermes Airdrop Tracker

Tracker airdrop berbasis Next.js + SQLite: screening peluang otomatis, papan kartu kerja,
eksekusi quest lewat agent, notifikasi Telegram.

## Instalasi

Panduan lengkap: **[INSTALL.md](INSTALL.md)**

Ringkas:

```bash
npm ci
cp .env.example .env.local     # isi APP_PIN + CRON_TOKEN
npm run build
npm start -- -p 3112
```

Buka `http://127.0.0.1:3112`, login dengan `APP_PIN`.

## Isi repo

| Path | Isi |
|---|---|
| `src/` | aplikasi Next.js (UI + API routes + lib) |
| `config/quests/` | template quest (YAML) |
| `scripts/` | cron, poll, executor, builder template, alat operasional |
| `public/` | aset statis |

## Endpoint penting

| Endpoint | Auth |
|---|---|
| `GET /api/health` | publik |
| `GET /api/opportunities`, `/api/cards` | cookie `at_auth` |
| `/api/cron/*` | `Authorization: Bearer $CRON_TOKEN` |
| `/api/exec/*` | Bearer `CRON_TOKEN` atau cookie `at_auth` |

## Lisensi

MIT
