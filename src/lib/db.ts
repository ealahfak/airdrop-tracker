import Database from "better-sqlite3";
import path from "path";
import fs from "fs";

const dir = path.join(process.cwd(), "data");
fs.mkdirSync(dir, { recursive: true });

const db = new Database(path.join(dir, "airdrop.db"));
db.pragma("journal_mode = WAL");
db.pragma("busy_timeout = 5000");

// Skema ini = MIRROR dari DB live (hasil migrasi F2-F5a). CREATE IF NOT EXISTS
// nol-op di DB existing — migrasi additive manual tetap WAJIB (ALTER eksplisit).
db.exec(`
CREATE TABLE IF NOT EXISTS opportunities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tg_msg_id INTEGER, chat TEXT NOT NULL, name TEXT NOT NULL,
  tier TEXT CHECK (tier IN ('S','A','B','C')),
  links_json TEXT, body TEXT,
  status TEXT DEFAULT 'new' CHECK (status IN ('new','garap','done','skip','acc','dup')),
  outcome TEXT, reward TEXT, created_at TEXT, updated_at TEXT,
  quest_type TEXT, proof_json TEXT, enrichment TEXT,
  queue TEXT DEFAULT 'card'
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  chat TEXT NOT NULL,
  msg_id INTEGER NOT NULL,
  text TEXT,
  date TEXT,
  reactions INTEGER DEFAULT 0, replies INTEGER DEFAULT 0,
  UNIQUE(chat, msg_id)
);
-- P3 screener (9 Des): jejak reject yang bisa diaudit. rescued=1 kalau lapisan
-- LLM penyelamat mengubahnya jadi kartu.
CREATE TABLE IF NOT EXISTS screen_rejects (
  chat TEXT NOT NULL,
  msg_id INTEGER NOT NULL,
  gate TEXT NOT NULL,
  text TEXT,
  rescued INTEGER NOT NULL DEFAULT 0,
  at TEXT NOT NULL,
  PRIMARY KEY (chat, msg_id)
);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  level TEXT NOT NULL CHECK (level IN ('info','warn','crit')),
  message TEXT NOT NULL,
  acked INTEGER DEFAULT 0,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS usage_daily (
  day TEXT PRIMARY KEY,
  calls INTEGER DEFAULT 0,
  ok INTEGER DEFAULT 0,
  fail INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY,
  opp_id INTEGER,
  name TEXT NOT NULL,
  url TEXT,
  category TEXT DEFAULT 'other',
  status TEXT DEFAULT 'active' CHECK (status IN ('active','done','arsip')),
  reff TEXT, notes TEXT,
  created_at TEXT, updated_at TEXT,
  workspace TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id),
  title TEXT NOT NULL,
  freq TEXT DEFAULT 'daily' CHECK (freq IN ('once','daily','weekly')),
  link TEXT, chain TEXT,
  last_done_date TEXT,
  created_at TEXT,
  kind TEXT NOT NULL DEFAULT 'manual' -- manual | cron (F5b lane cron)
);
CREATE TABLE IF NOT EXISTS exec_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('start','step','done','fail','gate','park','kill','notice')),
  card TEXT,
  detail TEXT
);
CREATE TABLE IF NOT EXISTS task_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  auto INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(task_id, day)
);
CREATE TABLE IF NOT EXISTS daily_quest_sets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  quests_json TEXT NOT NULL,
  source TEXT,
  fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(project_id, day)
);
CREATE TABLE IF NOT EXISTS cron_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  cron_name TEXT NOT NULL,
  day TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ok','fail')),
  detail TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_cron_events_proj ON cron_events(project_id, created_at);

-- F2 (7 Des): jembatan kartu tracker ↔ quest aa (auto pilot). Tabel BARU bukan
-- kolom (pola F0/F1: ALTER kolom panas = duplikat kolom & template SQL harus
-- dihitung ulang). UNIQUE(aa_quest_id) mencegah re-run sinkron menduplikasi.
CREATE TABLE IF NOT EXISTS aa_sync (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  aa_quest_id TEXT NOT NULL UNIQUE,
  opp_id INTEGER,
  source TEXT DEFAULT 'radar',
  status TEXT DEFAULT 'mapped',
  updated_at TEXT NOT NULL
);

-- Opsi D poin 2: enrichment project (riset LLM ala kartu Peluang — additive).
-- Kolom di-migrate MANUAL ke DB live (ALTER eksplisit); blok ini untuk DB BARU.
-- SQLite nggak punya ADD COLUMN IF NOT EXISTS — guard manual via pragma di JS.
`);

// kolom enrichment projects (opsi D) — additive, guard manual (SQLite nol IF NOT EXISTS buat kolom)
const projCols = (db.prepare("PRAGMA table_info(projects)").all() as Array<{ name: string }>).map((r) => r.name);
if (!projCols.includes("enrichment")) db.exec("ALTER TABLE projects ADD COLUMN enrichment TEXT");

// P0 screener (9 Des): URL "buat tautan" hidup di entities, bukan di teks.
// Antrean dua lane (13 Des): 'daily' = rutin berulang (tanpa kuota), 'card' =
// kartu baru (dibatasi exec_daily_max). ALTER eksplisit — CREATE IF NOT EXISTS
// nol-op untuk DB yang sudah ada.
const oppCols = (db.prepare("PRAGMA table_info(opportunities)").all() as Array<{ name: string }>).map((r) => r.name);
if (!oppCols.includes("queue")) db.exec("ALTER TABLE opportunities ADD COLUMN queue TEXT DEFAULT 'card'");
const msgCols = (db.prepare("PRAGMA table_info(messages)").all() as Array<{ name: string }>).map((r) => r.name);
if (!msgCols.includes("links")) db.exec("ALTER TABLE messages ADD COLUMN links TEXT");

export default db;
