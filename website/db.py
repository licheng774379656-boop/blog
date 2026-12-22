import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    tone TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    cover TEXT NOT NULL DEFAULT '',
    external_url TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'withdrawn')),
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS posts_public ON posts(status, pinned, published_at);
CREATE TABLE IF NOT EXISTS media (
    filename TEXT PRIMARY KEY,
    original_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS post_media (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    filename TEXT NOT NULL REFERENCES media(filename) ON DELETE CASCADE,
    PRIMARY KEY (post_id, filename)
);
CREATE INDEX IF NOT EXISTS post_media_by_file ON post_media(filename, post_id);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (
    address TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    since INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS login_attempts_by_time ON login_attempts(since);
"""

DEFAULT_SETTINGS = {
    "site_name": "成意满满",
    "site_english": "CHENG YI MAN MAN",
    "hero_title": "好奇心，\n保持在线。",
    "description": "写代码、做实验，记录那些值得分享的发现。",
    "about": "欢迎来到成意满满。这里用来整理技术笔记、实验项目和生活中的观察。",
    "contact_url": "",
    "contact_label": "",
}

CATEGORY_DEFAULTS = [
    ("技术笔记", "notes", "violet", 10),
    ("实验项目", "projects", "blue", 20),
    ("资源分享", "resources", "teal", 30),
    ("生活随笔", "journal", "rose", 40),
]

POST_SELECT = """
SELECT posts.*, categories.name AS category_name, categories.slug AS category_slug,
       categories.tone AS category_tone FROM posts
LEFT JOIN categories ON categories.id = posts.category_id
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    if "db" not in g:
        db = sqlite3.connect(current_app.config["DATA_DIR"] / "blog.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def categories():
    return get_db().execute("SELECT * FROM categories ORDER BY position, id").fetchall()


def settings():
    if "blog_settings" not in g:
        rows = get_db().execute("SELECT key, value FROM settings WHERE key NOT LIKE '\\_%' ESCAPE '\\'")
        g.blog_settings = DEFAULT_SETTINGS | dict(rows)
    return g.blog_settings


def init_database():
    db = get_db()
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(SCHEMA)

    with db:
        db.execute("BEGIN IMMEDIATE")
        initialized = db.execute("SELECT 1 FROM settings WHERE key = '_initialized'").fetchone()
        if initialized:
            return
        db.executemany("INSERT INTO settings VALUES (?, ?)", DEFAULT_SETTINGS.items())
        db.executemany(
            "INSERT INTO categories (name, slug, tone, position) VALUES (?, ?, ?, ?)",
            CATEGORY_DEFAULTS,
        )
        if current_app.config["SEED_DEMO"]:
            seed_demo(db)
        db.execute("INSERT INTO settings VALUES ('_initialized', '1')")


def seed_demo(db):
    source = Path(__file__).with_name("demo.json")
    categories = {row["slug"]: row["id"] for row in db.execute("SELECT id, slug FROM categories")}
    for post in json.loads(source.read_text(encoding="utf-8")):
        timestamp = f"{post['date']}T04:00:00+00:00"
        db.execute(
            """INSERT INTO posts (slug, title, summary, body, cover, category_id, status, pinned,
                                   created_at, updated_at, published_at)
               VALUES (?, ?, ?, ?, ?, ?, 'published', ?, ?, ?, ?)""",
            (
                post["slug"], post["title"], post["summary"], post["body"],
                post["cover"], categories[post["category"]], post.get("pinned", 0),
                timestamp, timestamp, timestamp,
            ),
        )


def session_secret():
    db = get_db()
    with db:
        db.execute("INSERT OR IGNORE INTO settings VALUES ('_session_secret', ?)", (secrets.token_hex(32),))
        return db.execute("SELECT value FROM settings WHERE key = '_session_secret'").fetchone()[0]
