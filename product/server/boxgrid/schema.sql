PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT UNIQUE,
  created_at TEXT NOT NULL,
  email_verified_at TEXT,
  status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS connections (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  provider TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  token_dir TEXT,
  encrypted_token TEXT,
  garmin_is_cn INTEGER,
  last_sync_at TEXT,
  UNIQUE(user_id, provider)
);

CREATE TABLE IF NOT EXISTS activities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  started_at TEXT NOT NULL,
  sport TEXT NOT NULL,
  name TEXT,
  distance_m REAL,
  duration_s REAL,
  avg_pace_s_per_km REAL,
  avg_hr INTEGER,
  max_hr INTEGER,
  elevation_gain_m REAL,
  calories INTEGER,
  training_load REAL,
  aerobic_te REAL,
  anaerobic_te REAL,
  cadence INTEGER,
  raw_hash TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, source, external_id)
);

CREATE TABLE IF NOT EXISTS activity_splits (
  activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL,
  distance_m REAL,
  pace_s_per_km REAL,
  avg_hr INTEGER,
  PRIMARY KEY(activity_id, idx)
);

CREATE TABLE IF NOT EXISTS activity_gear (
  activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
  gear_external_id TEXT NOT NULL,
  is_primary INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(activity_id, gear_external_id)
);

CREATE TABLE IF NOT EXISTS gear_items (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  type TEXT,
  distance_km REAL,
  max_distance_km REAL,
  retired INTEGER NOT NULL DEFAULT 0,
  is_default INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, source, external_id)
);

CREATE TABLE IF NOT EXISTS user_shoes (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  gear_id TEXT REFERENCES gear_items(id),
  nickname TEXT NOT NULL,
  purchase_date TEXT,
  initial_km REAL NOT NULL DEFAULT 0,
  provider_km REAL,
  computed_km REAL NOT NULL DEFAULT 0,
  life_km REAL,
  status TEXT NOT NULL DEFAULT 'active',
  rating INTEGER NOT NULL DEFAULT 3,
  notes TEXT,
  nickname_manual INTEGER NOT NULL DEFAULT 0,
  life_km_manual INTEGER NOT NULL DEFAULT 0,
  status_manual INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shoe_assignments (
  activity_id INTEGER PRIMARY KEY REFERENCES activities(id) ON DELETE CASCADE,
  user_shoe_id TEXT NOT NULL REFERENCES user_shoes(id),
  method TEXT NOT NULL,
  confidence REAL NOT NULL DEFAULT 1.0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invites (
  code TEXT PRIMARY KEY,
  email TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);

CREATE TABLE IF NOT EXISTS auth_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  token_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  last_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS user_profiles (
  user_id TEXT PRIMARY KEY REFERENCES users(id),
  profile_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS training_plans (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL,
  name TEXT NOT NULL,
  goal_type TEXT,
  race_date TEXT,
  target_time TEXT,
  start_date TEXT,
  end_date TEXT,
  current_week INTEGER,
  status TEXT NOT NULL DEFAULT 'active',
  external_id TEXT,
  read_only INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_sessions (
  id TEXT PRIMARY KEY,
  plan_id TEXT NOT NULL REFERENCES training_plans(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id),
  week_index INTEGER NOT NULL,
  day_of_week INTEGER,
  date TEXT,
  session_type TEXT NOT NULL,
  distance_km REAL,
  duration_min REAL,
  target_pace TEXT,
  intensity TEXT,
  notes TEXT,
  source TEXT NOT NULL,
  external_id TEXT,
  confirmed INTEGER NOT NULL DEFAULT 0,
  completed_activity_id INTEGER REFERENCES activities(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_uploads (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  filename TEXT NOT NULL,
  mime TEXT NOT NULL,
  status TEXT NOT NULL,
  parsed_json TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_classifications (
  activity_id INTEGER PRIMARY KEY REFERENCES activities(id) ON DELETE CASCADE,
  run_type TEXT NOT NULL,
  intensity TEXT NOT NULL,
  confidence TEXT NOT NULL,
  source TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS today_choices (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  date TEXT NOT NULL,
  plan_session_id TEXT REFERENCES plan_sessions(id) ON DELETE SET NULL,
  choice TEXT NOT NULL,
  shoe_id TEXT REFERENCES user_shoes(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
