PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_runs (
    run_id INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    source_event_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    year INTEGER NOT NULL,
    season TEXT NOT NULL,
    event_type TEXT NOT NULL,
    starts_at TEXT,
    ends_at TEXT,
    is_target INTEGER NOT NULL CHECK (is_target IN (0, 1))
);
CREATE TABLE IF NOT EXISTS sources (
    source_id INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    raw_path TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    UNIQUE(url, raw_path, content_sha256)
);
CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    source_player_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    identity_status TEXT NOT NULL DEFAULT 'source_id_linked'
);
CREATE TABLE IF NOT EXISTS source_snapshots (
    source_id INTEGER PRIMARY KEY REFERENCES sources(source_id),
    snapshot_path TEXT NOT NULL,
    content_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS player_identifiers (
    source_player_id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL REFERENCES players(player_id),
    decision TEXT NOT NULL,
    evidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS teams (
    team_id TEXT PRIMARY KEY,
    source_team_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scopes (
    scope_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES events(event_id),
    grain TEXT NOT NULL CHECK (grain IN ('season', 'stage', 'day', 'match')),
    team_filter TEXT NOT NULL,
    stage TEXT,
    starts_at TEXT,
    ends_at TEXT,
    UNIQUE(scope_id, event_id),
    UNIQUE(event_id, grain, team_filter)
);
CREATE TABLE IF NOT EXISTS player_aliases (
    player_id TEXT NOT NULL REFERENCES players(player_id),
    source_player_id TEXT NOT NULL REFERENCES player_identifiers(source_player_id),
    event_id TEXT NOT NULL REFERENCES events(event_id),
    alias TEXT NOT NULL,
    alias_normalized TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    review_status TEXT NOT NULL,
    PRIMARY KEY(source_player_id, event_id, alias)
);
CREATE TABLE IF NOT EXISTS team_aliases (
    team_id TEXT NOT NULL REFERENCES teams(team_id),
    event_id TEXT NOT NULL REFERENCES events(event_id),
    alias TEXT NOT NULL,
    alias_normalized TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    PRIMARY KEY(team_id, event_id, alias)
);
CREATE TABLE IF NOT EXISTS rosters (
    event_id TEXT NOT NULL REFERENCES events(event_id),
    source_player_id TEXT NOT NULL REFERENCES player_identifiers(source_player_id),
    player_id TEXT NOT NULL REFERENCES players(player_id),
    team_id TEXT NOT NULL REFERENCES teams(team_id),
    registered_name TEXT NOT NULL,
    nickname TEXT NOT NULL,
    role TEXT,
    appearances INTEGER CHECK (appearances IS NULL OR appearances >= 0),
    appearances_status TEXT NOT NULL DEFAULT 'unknown',
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    PRIMARY KEY(event_id, source_player_id, team_id)
);
CREATE TABLE IF NOT EXISTS metrics (
    metric_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    dimension TEXT NOT NULL,
    category TEXT NOT NULL,
    raw_field TEXT NOT NULL,
    raw_unit TEXT NOT NULL,
    normalized_unit TEXT NOT NULL,
    multiplier REAL NOT NULL,
    source_sort_direction TEXT NOT NULL,
    aggregation_rule TEXT NOT NULL,
    numerator_field TEXT,
    denominator_field TEXT,
    definition TEXT NOT NULL,
    caveat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_tasks (
    task_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES events(event_id),
    scope_id TEXT NOT NULL,
    metric_id TEXT NOT NULL REFERENCES metrics(metric_id),
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    status TEXT NOT NULL,
    source_status TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    player_count INTEGER NOT NULL,
    missing_count INTEGER NOT NULL,
    note TEXT NOT NULL,
    FOREIGN KEY(scope_id, event_id) REFERENCES scopes(scope_id, event_id),
    UNIQUE(event_id, scope_id, metric_id)
);
CREATE TABLE IF NOT EXISTS player_stats (
    event_id TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    player_id TEXT NOT NULL REFERENCES players(player_id),
    source_player_id TEXT NOT NULL REFERENCES player_identifiers(source_player_id),
    team_id TEXT NOT NULL REFERENCES teams(team_id),
    metric_id TEXT NOT NULL REFERENCES metrics(metric_id),
    raw_value TEXT,
    value REAL CHECK(value IS NULL OR value >= 0),
    display_value TEXT NOT NULL,
    value_status TEXT NOT NULL CHECK(value_status IN ('present', 'missing')),
    official_rank INTEGER CHECK(official_rank IS NULL OR official_rank >= 1),
    api_rank INTEGER,
    calculated_rank_desc INTEGER CHECK(calculated_rank_desc IS NULL OR calculated_rank_desc >= 1),
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    source_sort TEXT NOT NULL,
    recovered INTEGER NOT NULL CHECK(recovered IN (0, 1)),
    collected_at TEXT NOT NULL,
    quality_flags TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    FOREIGN KEY(scope_id, event_id) REFERENCES scopes(scope_id, event_id),
    PRIMARY KEY(event_id, scope_id, player_id, team_id, metric_id),
    UNIQUE(event_id, scope_id, source_player_id, team_id, metric_id),
    CHECK((value_status='missing' AND value IS NULL) OR (value_status='present' AND value IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS stat_revisions (
    revision_id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES import_runs(run_id),
    event_id TEXT NOT NULL,
    source_player_id TEXT NOT NULL,
    metric_id TEXT NOT NULL,
    previous_record_json TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_fields (
    field_id TEXT PRIMARY KEY,
    ui_metric_id TEXT REFERENCES metrics(metric_id),
    description TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'raw_source_unit'
);
CREATE TABLE IF NOT EXISTS source_numeric_stats (
    event_id TEXT NOT NULL REFERENCES events(event_id),
    source_player_id TEXT NOT NULL REFERENCES player_identifiers(source_player_id),
    player_id TEXT NOT NULL REFERENCES players(player_id),
    team_id TEXT NOT NULL REFERENCES teams(team_id),
    field_id TEXT NOT NULL REFERENCES source_fields(field_id),
    raw_value TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(source_id),
    source_sort TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    PRIMARY KEY(event_id, source_player_id, team_id, field_id)
);
CREATE TABLE IF NOT EXISTS quality_findings (
    finding_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    event_id TEXT REFERENCES events(event_id),
    metric_id TEXT REFERENCES metrics(metric_id),
    detail TEXT NOT NULL,
    resolution TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_logs (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    user_query TEXT NOT NULL,
    question_type TEXT,
    query_parameters TEXT,
    retrieved_context TEXT,
    bot_response TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'success'
);

CREATE INDEX IF NOT EXISTS idx_stats_leaderboard ON player_stats(event_id, metric_id, is_active, value DESC);
CREATE INDEX IF NOT EXISTS idx_stats_history ON player_stats(player_id, metric_id, event_id);
CREATE INDEX IF NOT EXISTS idx_alias_search ON player_aliases(alias_normalized);
CREATE INDEX IF NOT EXISTS idx_roster_player ON rosters(player_id, event_id);
CREATE INDEX IF NOT EXISTS idx_source_history ON source_numeric_stats(player_id, field_id, event_id);

DROP VIEW IF EXISTS v_player_stats;
CREATE VIEW v_player_stats AS
SELECT s.*, p.display_name, r.nickname, r.registered_name, t.display_name AS current_team_name,
       ta.alias AS historical_team_name, e.name AS event_name, e.year, e.season, e.starts_at,
       m.name AS metric_name, m.normalized_unit AS unit, m.aggregation_rule,
       src.url AS source_url, src.raw_path, src.content_sha256
FROM player_stats s JOIN players p USING(player_id)
JOIN events e USING(event_id) JOIN teams t USING(team_id) JOIN metrics m USING(metric_id)
JOIN sources src USING(source_id)
JOIN rosters r ON r.event_id=s.event_id AND r.source_player_id=s.source_player_id AND r.team_id=s.team_id
LEFT JOIN team_aliases ta ON ta.team_id=s.team_id AND ta.event_id=s.event_id
AND ta.alias=(SELECT a.alias FROM team_aliases a JOIN sources z ON z.source_id=a.source_id
              WHERE a.team_id=s.team_id AND a.event_id=s.event_id
              ORDER BY z.collected_at DESC,a.source_id DESC,a.alias LIMIT 1)
WHERE s.is_active=1 AND r.is_active=1;

DROP VIEW IF EXISTS v_player_seasons;
CREATE VIEW v_player_seasons AS
SELECT r.*, e.name AS event_name, e.year, e.season, e.starts_at,
       p.display_name, ta.alias AS historical_team_name
FROM rosters r JOIN events e USING(event_id) JOIN players p USING(player_id)
LEFT JOIN team_aliases ta ON ta.team_id=r.team_id AND ta.event_id=r.event_id
AND ta.alias=(SELECT a.alias FROM team_aliases a JOIN sources z ON z.source_id=a.source_id
              WHERE a.team_id=r.team_id AND a.event_id=r.event_id
              ORDER BY z.collected_at DESC,a.source_id DESC,a.alias LIMIT 1)
WHERE r.is_active=1;
