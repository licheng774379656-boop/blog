import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import request, url_for
from markdown_it import MarkdownIt

markdown = MarkdownIt("commonmark", {"html": False}).enable("table")
MEDIA_NAME = re.compile(r"[a-f0-9]{32}\.webp\Z")
BUILTIN_IMAGES = {"keyboard", "orbit", "cloud", "signal", "terminal", "city"}
SITE_TIMEZONE = timezone(timedelta(hours=8))


def http_url(value):
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"https", "http"} and bool(parsed.hostname) and not parsed.username
    except ValueError:
        return False


def cover_url(cover):
    if cover in BUILTIN_IMAGES:
        return url_for("static", filename=f"images/{cover}.webp")
    if MEDIA_NAME.fullmatch(cover):
        return url_for("public.media", filename=cover)
    if http_url(cover):
        return cover
    return ""


def markdown_media(body):
    for token in markdown.parse(body):
        for child in token.children or ():
            if child.type in {"image", "link_open"}:
                attribute = "src" if child.type == "image" else "href"
                source = child.attrGet(attribute) or ""
                if source.startswith("/media/"):
                    filename = urlsplit(source).path.removeprefix("/media/")
                    if MEDIA_NAME.fullmatch(filename):
                        yield filename


def date_label(value, include_time=False):
    date_format = "%Y.%m.%d %H:%M" if include_time else "%Y.%m.%d"
    return datetime.fromisoformat(value).astimezone(SITE_TIMEZONE).strftime(date_format)


def publication_input(value):
    if not value:
        return ""
    local_time = datetime.fromisoformat(value).astimezone(SITE_TIMEZONE).replace(tzinfo=None)
    return local_time.isoformat(timespec="minutes")


def parse_publication(value, previous):
    if not value or value == publication_input(previous):
        return previous
    selected = datetime.strptime(value, "%Y-%m-%dT%H:%M").replace(tzinfo=SITE_TIMEZONE)
    return selected.astimezone(timezone.utc).isoformat(timespec="microseconds")


def page_number():
    return max(1, min(1_000_000, request.args.get("page", 1, type=int)))
