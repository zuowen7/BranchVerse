PRAGMA foreign_keys = ON;
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE auth_accounts (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE stories (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    root_node_id TEXT,
    visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'unlisted', 'private')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE nodes (
    id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    parent_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    choice_label TEXT NOT NULL,
    body TEXT NOT NULL,
    author_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('canon', 'community', 'personal')),
    ending INTEGER NOT NULL DEFAULT 0 CHECK (ending IN (0, 1)),
    base_likes INTEGER NOT NULL DEFAULT 0,
    branched_from_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    branch_root_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT,
    branch_depth INTEGER NOT NULL DEFAULT 0 CHECK (branch_depth >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE reactions (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('like')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, node_id, kind)
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    node_id TEXT REFERENCES nodes(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('play', 'complete', 'branch_open', 'branch_publish')),
    session_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_nodes_story_parent ON nodes(story_id, parent_id);
CREATE INDEX idx_nodes_story_created ON nodes(story_id, created_at DESC);
CREATE INDEX idx_nodes_branch_root ON nodes(branch_root_node_id);
CREATE INDEX idx_reactions_node ON reactions(node_id);
CREATE INDEX idx_events_node_type ON events(node_id, event_type);
CREATE INDEX idx_events_story_type ON events(story_id, event_type);
CREATE INDEX idx_sessions_user ON sessions(user_id);
