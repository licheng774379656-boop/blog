import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, render_template, request
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix

from .content import cover_url, markdown, reading_minutes
from .db import close_db, init_database, session_secret, settings


def env_flag(name, default):
    return os.environ.get(name, default).lower() in {"1", "true", "yes"}


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATA_DIR=Path(os.environ.get("BLOG_DATA_DIR", app.instance_path)),
        SEED_DEMO=env_flag("BLOG_SEED_DEMO", "0"),
        SECRET_KEY=os.environ.get("BLOG_SECRET_KEY"),
        SESSION_COOKIE_NAME="orbit_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env_flag("BLOG_SECURE_COOKIES", "0"),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        SESSION_REFRESH_EACH_REQUEST=False,
        BEHIND_PROXY=env_flag("BLOG_BEHIND_PROXY", "0"),
        TRUSTED_HOSTS=os.environ.get("BLOG_TRUSTED_HOSTS", "").split() or None,
        MAX_CONTENT_LENGTH=13 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=768 * 1024,
    )
    if config:
        app.config.update(config)
    app.config["DATA_DIR"] = Path(app.config["DATA_DIR"]).resolve()
    app.config["MEDIA_DIR"] = app.config["DATA_DIR"] / "media"
    app.config["MEDIA_DIR"].mkdir(parents=True, exist_ok=True)
    if app.config["BEHIND_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.teardown_appcontext(close_db)
    with app.app_context():
        init_database()
        if not app.secret_key:
            app.secret_key = session_secret()

    from . import admin, public
    from .maintenance import register_commands

    app.register_blueprint(public.bp)
    app.register_blueprint(admin.bp)
    register_commands(app)

    @app.context_processor
    def inject_settings():
        return {"site": settings()}

    app.add_template_global(cover_url, "cover_url")
    app.add_template_filter(lambda body: Markup(markdown.render(body or "")), "markdown")
    app.add_template_filter(reading_minutes, "reading_minutes")
    app.add_template_filter(lambda value: (value or "")[:10].replace("-", "."), "date_label")

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https: http:; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        if request.blueprint == "admin":
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if request.endpoint in {"public.post", "public.media"}:
            response.headers["Cache-Control"] = "private, no-cache"
        return response

    messages = {
        400: ("请求无效", "请返回上一个页面后重试。"),
        404: ("页面未找到", "这篇内容可能已经撤回，或者链接有误。"),
        413: ("文件过大", "请选择 12 MB 以内的图片后重试。"),
    }
    for code, content in messages.items():
        def error_page(error, content=content):
            return render_template("error.html", code=error.code, heading=content[0], message=content[1]), error.code

        app.register_error_handler(code, error_page)

    return app
