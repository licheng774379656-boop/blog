import math
import re
from urllib.parse import urlsplit

from flask import request, url_for
from markdown_it import MarkdownIt

markdown = MarkdownIt("commonmark", {"html": False}).enable("table")
MEDIA_NAME = re.compile(r"[a-f0-9]{32}\.webp\Z")
BUILTIN_IMAGES = {"keyboard", "orbit", "cloud", "signal", "terminal", "city"}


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


def reading_minutes(body):
    chinese = len(re.findall(r"[\u3400-\u9fff]", body))
    words = len(re.findall(r"[a-zA-Z0-9]+", body))
    return max(1, math.ceil(chinese / 450 + words / 220))


def page_number():
    return max(1, min(1_000_000, request.args.get("page", 1, type=int)))
