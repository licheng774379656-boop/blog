import io
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timezone

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, session, url_for,
)
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import check_password_hash

from .content import BUILTIN_IMAGES, MEDIA_NAME, http_url, markdown_media, page_number, parse_publication
from .db import DEFAULT_SETTINGS, POST_SELECT, categories, get_db, now, settings

bp = Blueprint("admin", __name__, url_prefix="/admin")
TONES = {"violet": "紫色", "blue": "蓝色", "teal": "青色", "rose": "粉色", "orange": "橙色"}
STATUSES = {"draft": "草稿", "published": "已发布", "withdrawn": "已撤回"}
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def is_owner():
    version = session.get("owner")
    if not version:
        return False
    row = get_db().execute("SELECT value FROM settings WHERE key = '_owner_session'").fetchone()
    return row is not None and secrets.compare_digest(version, row["value"])


@bp.app_template_global()
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@bp.before_request
def protect_admin():
    if request.endpoint != "admin.login" and not is_owner():
        return redirect(url_for("admin.login"))
    if request.method == "POST":
        token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
        if not secrets.compare_digest(session.get("csrf", "").encode(), token.encode()) or not token:
            abort(400)


def allow_login_attempt(address):
    db = get_db()
    timestamp = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM login_attempts WHERE since <= ?", (timestamp - 600,))
        row = db.execute("SELECT attempts FROM login_attempts WHERE address = ?", (address,)).fetchone()
        if row and row["attempts"] >= 8:
            return False
        db.execute(
            """INSERT INTO login_attempts (address, attempts, since) VALUES (?, 1, ?)
               ON CONFLICT (address) DO UPDATE SET attempts = attempts + 1""",
            (address, timestamp),
        )
    return True


@bp.route("/login", methods=["GET", "POST"])
def login():
    if is_owner():
        return redirect(url_for("admin.dashboard"))
    db = get_db()
    credential = dict(db.execute("SELECT key, value FROM settings WHERE key IN ('_owner_password', '_owner_session')"))
    configured = bool(credential.get("_owner_password"))
    if request.method == "POST" and configured:
        address = request.remote_addr or "unknown"
        if not allow_login_attempt(address):
            flash("登录尝试过多，请稍后再试。", "error")
            return render_template("login.html", configured=configured), 429

        password = request.form.get("password", "")
        if len(password) <= 256 and check_password_hash(credential["_owner_password"], password):
            with db:
                db.execute("DELETE FROM login_attempts WHERE address = ?", (address,))
            session.clear()
            session["owner"] = credential["_owner_session"]
            session.permanent = True
            return redirect(url_for("admin.dashboard"))
        flash("密码不正确，请重试。", "error")
        return render_template("login.html", configured=configured), 401
    return render_template("login.html", configured=configured)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("public.home"))


@bp.get("/")
def dashboard():
    status = request.args.get("status", "")
    params = [status] if status in STATUSES else []
    where = " WHERE posts.status = ?" if params else ""
    page = page_number()
    db = get_db()
    total = db.execute("SELECT count(*) FROM posts" + where, params).fetchone()[0]
    page_size = 20
    rows = db.execute(
        POST_SELECT + where + " ORDER BY posts.updated_at DESC, posts.id DESC LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    counts = {state: 0 for state in STATUSES}
    counts.update(dict(db.execute("SELECT status, count(*) FROM posts GROUP BY status")))
    if page > 1 and not rows:
        abort(404)
    return render_template(
        "dashboard.html", posts=rows, statuses=STATUSES, counts=counts, status=status,
        page=page, last_page=max(1, (total + page_size - 1) // page_size),
    )


@bp.route("/posts/new", methods=["GET", "POST"])
@bp.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
def edit(post_id=None):
    db = get_db()
    post = {"status": "draft", "cover": "", "title": "", "body": "", "summary": "", "external_url": "", "published_at": None}
    if post_id is not None:
        row = db.execute(POST_SELECT + " WHERE posts.id = ?", (post_id,)).fetchone()
        if row is None:
            abort(404)
        post = dict(row)
    if request.method == "GET":
        return render_template("editor.html", post=post, statuses=STATUSES, categories=categories())

    action = request.form.get("action")
    if action not in {"save", "preview", "publish", "withdraw"}:
        abort(400)
    if action == "withdraw":
        if post["status"] != "published":
            abort(400)
        with db:
            result = db.execute(
                "UPDATE posts SET status = 'withdrawn', updated_at = ? WHERE id = ? AND updated_at = ?",
                (updated_time(), post_id, request.form.get("revision", "")),
            )
        flash("已撤回文章。" if result.rowcount else "这篇文章已更新，请确认最新状态后再操作。")
        return redirect(url_for("admin.edit", post_id=post_id))

    fields = {name: request.form.get(name, "").strip() for name in ("title", "summary", "body", "cover", "external_url")}
    category_id = request.form.get("category_id", type=int)
    category = None
    if category_id is not None:
        category = db.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        if category is None:
            abort(400)
    fields.update(category_id=category_id, pinned=int("pinned" in request.form))
    post.update(fields)
    if category:
        post.update(category_name=category["name"], category_slug=category["slug"], category_tone=category["tone"])
    else:
        post.update(category_name=None, category_slug=None, category_tone=None)
    post["updated_at"] = request.form.get("revision", "")

    try:
        post["published_at"] = parse_publication(request.form.get("published_at", "").strip(), post["published_at"])
    except (ValueError, OverflowError):
        error = "请填写有效的发布时间。"
    else:
        error = validate_post(post, action)
    if error is None and action == "preview":
        return render_template("post.html", post=post, preview=True)
    if error is None and post_id is not None:
        revision = db.execute("SELECT updated_at FROM posts WHERE id = ?", (post_id,)).fetchone()
        if revision is None or revision["updated_at"] != post["updated_at"]:
            error = "这篇文章已在其他页面保存。请复制当前改动，再刷新编辑页。"
    if error:
        flash(error, "error")
        return render_template("editor.html", post=post, statuses=STATUSES, categories=categories()), 422

    timestamp = updated_time()
    status = "published" if action == "publish" else post["status"]
    published_at = post.get("published_at") or (timestamp if status == "published" else None)
    fields.update(status=status, published_at=published_at, updated_at=timestamp)
    try:
        with db:
            if post_id is None:
                fields.update(slug=uuid.uuid4().hex[:16], created_at=timestamp)
                cursor = db.execute(
                    """INSERT INTO posts (slug, title, summary, body, cover, external_url, category_id,
                                          status, pinned, created_at, updated_at, published_at)
                       VALUES (:slug, :title, :summary, :body, :cover, :external_url, :category_id,
                               :status, :pinned, :created_at, :updated_at, :published_at)""",
                    fields,
                )
                post_id = cursor.lastrowid
            else:
                fields.update(id=post_id, previous_revision=post["updated_at"])
                cursor = db.execute(
                    """UPDATE posts SET title=:title, summary=:summary, body=:body, cover=:cover,
                              external_url=:external_url, category_id=:category_id, pinned=:pinned,
                              status=:status, published_at=:published_at, updated_at=:updated_at
                       WHERE id=:id AND updated_at=:previous_revision""",
                    fields,
                )
                if not cursor.rowcount:
                    flash("这篇文章已在其他页面保存。请复制当前改动，再刷新编辑页。", "error")
                    return render_template("editor.html", post=post, statuses=STATUSES, categories=categories()), 409
            sync_media(db, post_id, fields)
    except sqlite3.IntegrityError:
        flash("保存失败，请检查分类或图片是否仍然可用。", "error")
        return render_template("editor.html", post=post, statuses=STATUSES, categories=categories()), 422

    flash("文章已发布。" if action == "publish" else "已保存。")
    return redirect(url_for("admin.edit", post_id=post_id))


@bp.route("/posts/<int:post_id>/delete", methods=["GET", "POST"])
def delete_post(post_id):
    db = get_db()
    post = db.execute("SELECT id, title, updated_at FROM posts WHERE id = ?", (post_id,)).fetchone()
    if post is None:
        abort(404)

    if request.method == "POST":
        with db:
            result = db.execute(
                "DELETE FROM posts WHERE id = ? AND updated_at = ?",
                (post_id, request.form.get("revision", "")),
            )
        if result.rowcount:
            flash("文章已删除。")
            return redirect(url_for("admin.dashboard"))
        flash("文章在确认期间有更新，请核对后再删除。", "error")
        return redirect(url_for("admin.delete_post", post_id=post_id))

    return render_template("delete_post.html", post=post)


def updated_time():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def validate_post(post, action):
    if action != "preview" and not post["title"]:
        return "请填写标题。"
    if (action == "publish" or post["status"] == "published") and not post["body"]:
        return "发布文章前请填写正文。"
    if len(post["title"]) > 120 or len(post["summary"]) > 240 or len(post["body"]) > 160_000:
        return "标题、摘要或正文超过长度限制。"
    cover = post["cover"]
    if len(cover) > 2048 or (cover and cover not in BUILTIN_IMAGES and not (MEDIA_NAME.fullmatch(cover) or http_url(cover))):
        return "请选择有效的封面，或填写 HTTP / HTTPS 图片地址。"
    if MEDIA_NAME.fullmatch(cover) and get_db().execute("SELECT 1 FROM media WHERE filename = ?", (cover,)).fetchone() is None:
        return "找不到这张封面，请重新选择。"
    external = post["external_url"]
    if len(external) > 2048 or (external and not http_url(external)):
        return "外部链接须使用 HTTP 或 HTTPS 地址。"
    return None


def sync_media(db, post_id, fields):
    references = set(markdown_media(fields["body"]))
    cover = fields["cover"]
    if MEDIA_NAME.fullmatch(cover):
        references.add(cover)
    db.execute("DELETE FROM post_media WHERE post_id = ?", (post_id,))
    db.executemany(
        "INSERT INTO post_media SELECT ?, filename FROM media WHERE filename = ?",
        [(post_id, filename) for filename in references],
    )


@bp.route("/categories", methods=["GET", "POST"])
def manage_categories():
    if request.method == "POST":
        db = get_db()
        category_id = request.form.get("category_id", type=int)
        name = request.form.get("name", "").strip()
        tone = request.form.get("tone")
        position = request.form.get("position", type=int)
        if not name or len(name) > 32 or tone not in TONES or position is None or abs(position) > 9999:
            flash("请填写分类名称、颜色和有效的排序值。", "error")
        else:
            try:
                with db:
                    if category_id is None:
                        db.execute(
                            "INSERT INTO categories (name, slug, tone, position) VALUES (?, ?, ?, ?)",
                            (name, uuid.uuid4().hex[:12], tone, position),
                        )
                    else:
                        db.execute("UPDATE categories SET name=?, tone=?, position=? WHERE id=?", (name, tone, position, category_id))
                flash("分类已保存。")
            except sqlite3.IntegrityError:
                flash("这个分类名称已经存在。", "error")
        return redirect(url_for("admin.manage_categories"))
    return render_template("categories.html", categories=categories(), tones=TONES)


@bp.route("/settings", methods=["GET", "POST"])
def manage_settings():
    data = settings()
    if request.method == "POST":
        data = {key: request.form.get(key, "").strip() for key in DEFAULT_SETTINGS}
        required = ("site_name", "hero_title", "description")
        text_limit = {"site_name": 32, "site_english": 32, "hero_title": 56, "description": 180,
                      "about": 20_000, "contact_label": 60, "contact_url": 2048}
        if any(not data[key] for key in required) or any(len(value) > text_limit[key] for key, value in data.items()):
            flash("请填写站名、首页标题和简介，并检查文字长度。", "error")
        elif data["contact_url"] and not http_url(data["contact_url"]):
            flash("联系链接须使用 HTTP 或 HTTPS 地址。", "error")
        else:
            db = get_db()
            with db:
                db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", data.items())
            flash("站点设置已保存。")
            return redirect(url_for("admin.manage_settings"))
    return render_template("settings.html", form=data)


@bp.get("/media")
def library():
    page = page_number()
    db = get_db()
    page_size = 24
    files = db.execute(
        "SELECT * FROM media ORDER BY created_at DESC LIMIT ? OFFSET ?", (page_size + 1, (page - 1) * page_size),
    ).fetchall()
    if request.args.get("format") == "json":
        return jsonify(files=[media_record(row) for row in files[:page_size]], more=len(files) > page_size)
    return render_template("media.html", files=files[:page_size], page=page, more=len(files) > page_size)


def media_record(row):
    return dict(row) | {"url": url_for("public.media", filename=row["filename"])}


@bp.post("/media")
def upload():
    file = request.files.get("image")
    if not file or not file.filename:
        return upload_error("请选择一张图片。", 400)
    data = file.stream.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        return upload_error("请选择 12 MB 以内的图片。", 413)
    try:
        output = io.BytesIO()
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF")) as image:
            if image.width * image.height > 25_000_000:
                raise ValueError("image dimensions exceed limit")
            image.thumbnail((2400, 2400))
            image = ImageOps.exif_transpose(image)
            image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB").save(
                output, "WEBP", quality=86,
            )
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return upload_error("无法读取图片。请使用 JPEG、PNG、WebP 或 GIF 格式，且不超过 2500 万像素。", 422)

    filename = f"{uuid.uuid4().hex}.webp"
    record = {"filename": filename, "original_name": file.filename[:200], "created_at": now()}
    destination = current_app.config["MEDIA_DIR"] / filename
    db = get_db()
    created = False
    try:
        with db:
            db.execute("INSERT INTO media VALUES (:filename, :original_name, :created_at)", record)
            with destination.open("xb") as target:
                created = True
                target.write(output.getbuffer())
    except (OSError, sqlite3.Error):
        if created:
            destination.unlink(missing_ok=True)
        raise
    if request.headers.get("Accept") == "application/json":
        return jsonify(media_record(record)), 201
    flash("图片已上传。")
    return redirect(url_for("admin.library"))


def upload_error(message, status):
    if request.headers.get("Accept") == "application/json":
        return jsonify(error=message), status
    flash(message, "error")
    return redirect(url_for("admin.library"))
