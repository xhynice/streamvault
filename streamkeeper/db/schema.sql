-- 流藏 StreamVault · SQLite 核心模型
-- 约定：结构化、可检索、需要去重/并发的数据放 SQLite；大型原文快照同时写 JSON 文件便于迁移。
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_identities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'guest',            -- guest | login
  label TEXT NOT NULL DEFAULT '',
  cookie_json TEXT NOT NULL DEFAULT '{}',
  device_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'active',          -- active | cooldown | invalid
  fail_count INTEGER NOT NULL DEFAULT 0,
  cooldown_until INTEGER NOT NULL DEFAULT 0,
  last_used_at INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(platform, kind)
);

CREATE TABLE IF NOT EXISTS platform_rules (
  platform TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  checksum TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'builtin',
  content_json TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS authors (
  platform TEXT NOT NULL,
  author_id TEXT NOT NULL,
  sec_uid TEXT NOT NULL DEFAULT '',
  unique_id TEXT NOT NULL DEFAULT '',
  nickname TEXT NOT NULL DEFAULT '',
  avatar TEXT NOT NULL DEFAULT '',
  signature TEXT NOT NULL DEFAULT '',
  follower_count INTEGER NOT NULL DEFAULT 0,
  following_count INTEGER NOT NULL DEFAULT 0,
  work_count INTEGER NOT NULL DEFAULT 0,
  live_status INTEGER NOT NULL DEFAULT 0,
  live_room_key TEXT NOT NULL DEFAULT '',
  profile_json TEXT NOT NULL DEFAULT '{}',
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (platform, author_id)
);

CREATE TABLE IF NOT EXISTS works (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL,
  work_type TEXT NOT NULL DEFAULT 'video',        -- video | image | atlas
  title TEXT NOT NULL DEFAULT '',
  desc_text TEXT NOT NULL DEFAULT '',
  author_id TEXT NOT NULL DEFAULT '',
  author_name TEXT NOT NULL DEFAULT '',
  author_avatar TEXT NOT NULL DEFAULT '',
  author_sec_uid TEXT NOT NULL DEFAULT '',
  author_unique_id TEXT NOT NULL DEFAULT '',
  cover_url TEXT NOT NULL DEFAULT '',
  duration_ms INTEGER NOT NULL DEFAULT 0,
  create_time INTEGER NOT NULL DEFAULT 0,
  share_url TEXT NOT NULL DEFAULT '',
  stats_json TEXT NOT NULL DEFAULT '{}',
  media_json TEXT NOT NULL DEFAULT '{}',
  raw_json TEXT NOT NULL DEFAULT '{}',
  local_dir TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'single',
  download_status TEXT NOT NULL DEFAULT 'none',   -- none | queued | downloading | partial | completed | failed
  comments_status TEXT NOT NULL DEFAULT 'none',   -- none | queued | collecting | completed | partial | failed
  comments_count INTEGER NOT NULL DEFAULT 0,
  collected_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(platform, work_id)
);
CREATE INDEX IF NOT EXISTS idx_works_author ON works(platform, author_id, create_time DESC);
CREATE INDEX IF NOT EXISTS idx_works_created ON works(create_time DESC);
CREATE INDEX IF NOT EXISTS idx_works_updated ON works(updated_at DESC);

CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL,
  comment_id TEXT NOT NULL,
  root_id TEXT NOT NULL DEFAULT '',
  parent_id TEXT NOT NULL DEFAULT '',
  level INTEGER NOT NULL DEFAULT 1,               -- 1 一级评论 / 2 二级回复
  user_id TEXT NOT NULL DEFAULT '',
  user_name TEXT NOT NULL DEFAULT '',
  user_avatar TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '',
  emoji_json TEXT NOT NULL DEFAULT '[]',
  sticker_url TEXT NOT NULL DEFAULT '',
  images_json TEXT NOT NULL DEFAULT '[]',
  like_count INTEGER NOT NULL DEFAULT 0,
  reply_count INTEGER NOT NULL DEFAULT 0,
  ip_label TEXT NOT NULL DEFAULT '',
  is_author INTEGER NOT NULL DEFAULT 0,
  create_time INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT NOT NULL DEFAULT '{}',
  collected_at INTEGER NOT NULL,
  UNIQUE(platform, comment_id)
);
CREATE INDEX IF NOT EXISTS idx_comments_work ON comments(platform, work_id, level, root_id, id);
CREATE INDEX IF NOT EXISTS idx_comments_root ON comments(platform, work_id, root_id, id);

CREATE TABLE IF NOT EXISTS media_assets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL DEFAULT '',
  comment_id TEXT NOT NULL DEFAULT '',
  asset_type TEXT NOT NULL,                       -- video | image | cover | music | comment_image | sticker | avatar | recording
  quality TEXT NOT NULL DEFAULT '',
  source_url TEXT NOT NULL DEFAULT '',
  local_path TEXT NOT NULL DEFAULT '',
  size_bytes INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL DEFAULT '',
  width INTEGER NOT NULL DEFAULT 0,
  height INTEGER NOT NULL DEFAULT 0,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'saved',
  created_at INTEGER NOT NULL,
  UNIQUE(platform, work_id, comment_id, asset_type, quality, local_path)
);
CREATE INDEX IF NOT EXISTS idx_assets_work ON media_assets(platform, work_id);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL,                             -- collect | download | collect_comments | live_record | subscription_run | storage_sync
  platform TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',         -- pending | running | paused | completed | failed | cancelled
  priority INTEGER NOT NULL DEFAULT 5,
  progress REAL NOT NULL DEFAULT 0,
  payload_json TEXT NOT NULL DEFAULT '{}',
  result_json TEXT NOT NULL DEFAULT '{}',
  error TEXT NOT NULL DEFAULT '',
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  parent_id INTEGER,
  scheduled_at INTEGER NOT NULL DEFAULT 0,
  started_at INTEGER NOT NULL DEFAULT 0,
  finished_at INTEGER NOT NULL DEFAULT 0,
  heartbeat_at INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, priority DESC, id);
CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_id);

CREATE TABLE IF NOT EXISTS task_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL,
  level TEXT NOT NULL DEFAULT 'info',
  message TEXT NOT NULL,
  data_json TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_task_logs_task ON task_logs(task_id, id DESC);

CREATE TABLE IF NOT EXISTS download_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER,
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL DEFAULT '',
  comment_id TEXT NOT NULL DEFAULT '',
  asset_type TEXT NOT NULL DEFAULT 'video',
  quality TEXT NOT NULL DEFAULT '',
  label TEXT NOT NULL DEFAULT '',
  source_url TEXT NOT NULL,
  target_path TEXT NOT NULL,
  part_path TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',         -- pending | downloading | paused | completed | failed | cancelled
  priority INTEGER NOT NULL DEFAULT 5,
  total_bytes INTEGER NOT NULL DEFAULT 0,
  downloaded_bytes INTEGER NOT NULL DEFAULT 0,
  etag TEXT NOT NULL DEFAULT '',
  last_modified TEXT NOT NULL DEFAULT '',
  checksum TEXT NOT NULL DEFAULT '',
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 5,
  error TEXT NOT NULL DEFAULT '',
  headers_json TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL,
  started_at INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL,
  completed_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_downloads_status ON download_jobs(status, priority DESC, id);
CREATE INDEX IF NOT EXISTS idx_downloads_task ON download_jobs(task_id);
CREATE INDEX IF NOT EXISTS idx_downloads_work ON download_jobs(platform, work_id);

CREATE TABLE IF NOT EXISTS live_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER,
  platform TEXT NOT NULL,
  room_key TEXT NOT NULL,
  room_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  anchor_id TEXT NOT NULL DEFAULT '',
  anchor_name TEXT NOT NULL DEFAULT '',
  anchor_avatar TEXT NOT NULL DEFAULT '',
  cover_url TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'starting',        -- starting | live | reconnecting | offline | stopped | failed
  quality_requested TEXT NOT NULL DEFAULT 'best',
  quality_actual TEXT NOT NULL DEFAULT '',
  record_enabled INTEGER NOT NULL DEFAULT 1,
  danmaku_enabled INTEGER NOT NULL DEFAULT 1,
  danmaku_categories_json TEXT NOT NULL DEFAULT '[]',
  danmaku_available INTEGER NOT NULL DEFAULT 1,
  danmaku_note TEXT NOT NULL DEFAULT '',
  stream_url TEXT NOT NULL DEFAULT '',
  record_dir TEXT NOT NULL DEFAULT '',
  online_count INTEGER NOT NULL DEFAULT 0,
  danmaku_count INTEGER NOT NULL DEFAULT 0,
  reconnect_count INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '',
  options_json TEXT NOT NULL DEFAULT '{}',
  last_heartbeat_at INTEGER NOT NULL DEFAULT 0,
  started_at INTEGER NOT NULL,
  ended_at INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_live_status ON live_sessions(status, id DESC);
CREATE INDEX IF NOT EXISTS idx_live_room ON live_sessions(platform, room_key);

CREATE TABLE IF NOT EXISTS live_segments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  quality TEXT NOT NULL DEFAULT '',
  format TEXT NOT NULL DEFAULT 'ts',
  size_bytes INTEGER NOT NULL DEFAULT 0,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  sequence INTEGER NOT NULL DEFAULT 0,
  started_at INTEGER NOT NULL,
  ended_at INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY(session_id) REFERENCES live_sessions(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segments_session ON live_segments(session_id, sequence);

CREATE TABLE IF NOT EXISTS danmaku (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  platform TEXT NOT NULL,
  room_id TEXT NOT NULL DEFAULT '',
  event_id TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'chat',
  user_id TEXT NOT NULL DEFAULT '',
  user_name TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL DEFAULT '{}',
  ts_ms INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  UNIQUE(session_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_danmaku_session ON danmaku(session_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_danmaku_category ON danmaku(session_id, category, id DESC);

CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'user',
  account_key TEXT NOT NULL,
  account_name TEXT NOT NULL DEFAULT '',
  avatar TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '',
  interval_sec INTEGER NOT NULL DEFAULT 900,
  options_json TEXT NOT NULL DEFAULT '{}',
  enabled INTEGER NOT NULL DEFAULT 1,
  last_checked_at INTEGER NOT NULL DEFAULT 0,
  last_work_at INTEGER NOT NULL DEFAULT 0,
  last_cursor TEXT NOT NULL DEFAULT '',
  last_status TEXT NOT NULL DEFAULT 'idle',
  last_error TEXT NOT NULL DEFAULT '',
  new_count INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(platform, account_key)
);

CREATE TABLE IF NOT EXISTS collect_checkpoints (
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  state_json TEXT NOT NULL DEFAULT '{}',
  updated_at INTEGER NOT NULL,
  PRIMARY KEY(platform, work_id, kind)
);

CREATE TABLE IF NOT EXISTS monitor_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  subscription_id INTEGER NOT NULL,
  platform TEXT NOT NULL,
  kind TEXT NOT NULL,
  event_key TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL,
  UNIQUE(subscription_id, event_key),
  FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_monitor_events_sub ON monitor_events(subscription_id, id DESC);

CREATE TABLE IF NOT EXISTS subscription_works (
  subscription_id INTEGER NOT NULL,
  platform TEXT NOT NULL,
  work_id TEXT NOT NULL,
  discovered_at INTEGER NOT NULL,
  PRIMARY KEY(subscription_id, work_id),
  FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS storage_objects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  local_path TEXT NOT NULL,
  remote_bucket TEXT NOT NULL,
  remote_path TEXT NOT NULL,
  size_bytes INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  error TEXT NOT NULL DEFAULT '',
  last_synced_at INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  UNIQUE(remote_bucket, remote_path)
);
CREATE INDEX IF NOT EXISTS idx_storage_status ON storage_objects(status, id);

CREATE TABLE IF NOT EXISTS risk_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  kind TEXT NOT NULL,
  message TEXT NOT NULL DEFAULT '',
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_created ON risk_events(created_at DESC);