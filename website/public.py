import sqlite3

from flask import (
    Blueprint, abort, current_app, make_response, render_template, request, send_from_directory,
)

from .admin import is_owner
from .content import MEDIA_NAME, page_number
from .db import POST_SELECT, categories, get_db

bp = Blueprint("public", __name__)
PAGE_SIZE = 12


def public_posts(category="", query="", page=1, size=PAGE_SIZE):
    db = get_db()
    conditions = ["posts.status = 'published'"]
    params = []
    if category:
        conditions.append("categories.slug = ?")
        params.append(category)
    if query:
        pattern = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(
            "(posts.title LIKE ? ESCAPE '\\' OR posts.summary LIKE ? ESCAPE '\\' OR posts.body LIKE ? ESCAPE '\\')"
        )
        params.extend([f"%{pattern}%"] * 3)
    where = " WHERE " + " AND ".join(conditions)
    total = db.execute(
        "SELECT count(*) FROM posts LEFT JOIN categories ON categories.id = posts.category_id" + where,
        params,
    ).fetchone()[0]
    rows = db.execute(
        POST_SELECT + where + " ORDER BY posts.pinned DESC, posts.published_at DESC, posts.id DESC LIMIT ? OFFSET ?",
        [*params, size, (page - 1) * size],
    ).fetchall()
    return rows, total


@bp.get("/")
def home():
    posts, _ = public_posts(size=6)
    return render_template("home.html", posts=posts, categories=categories())


@bp.get("/archive")
def archive():
    category = request.args.get("category", "")[:64]
    query = request.args.get("q", "").strip()[:120]
    page = page_number()
    posts, total = public_posts(category, query, page)
    if page > 1 and not posts:
        abort(404)
    return render_template(
        "archive.html", posts=posts, categories=categories(), category=category,
        query=query, page=page, last_page=max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE),
    )


@bp.get("/posts/<slug>")
def post(slug):
    db = get_db()
    row = db.execute(POST_SELECT + " WHERE posts.slug = ? AND posts.status = 'published'", (slug,)).fetchone()
    if row is None:
        abort(404)
    related = []
    if row["category_id"] is not None:
        related = db.execute(
            POST_SELECT + """ WHERE posts.category_id = ? AND posts.status = 'published' AND posts.id <> ?
                               ORDER BY posts.published_at DESC, posts.id DESC LIMIT 3""",
            (row["category_id"], row["id"]),
        ).fetchall()
    return render_template("post.html", post=row, related=related)


@bp.get("/about")
def about():
    return render_template("about.html")


@bp.get("/media/<filename>")
def media(filename):
    if not MEDIA_NAME.fullmatch(filename):
        abort(404)
    db = get_db()
    if is_owner():
        exists = db.execute("SELECT 1 FROM media WHERE filename = ?", (filename,)).fetchone()
    else:
        exists = db.execute(
            """SELECT 1 FROM post_media JOIN posts ON posts.id = post_id
               WHERE filename = ? AND posts.status = 'published' LIMIT 1""",
            (filename,),
        ).fetchone()
    if exists is None:
        abort(404)
    return send_from_directory(current_app.config["MEDIA_DIR"], filename, mimetype="image/webp")


@bp.get("/health")
def health():
    try:
        get_db().execute("SELECT value FROM settings WHERE key = '_initialized'").fetchone()
    except sqlite3.Error:
        return make_response("unavailable\n", 503)
    return make_response("ok\n", 200, {"Content-Type": "text/plain; charset=utf-8"})
