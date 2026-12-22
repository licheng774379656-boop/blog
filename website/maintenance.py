import os
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

import click
from flask import current_app
from werkzeug.security import generate_password_hash

from .content import MEDIA_NAME
from .db import get_db


def register_commands(app):
    @app.cli.command("set-admin")
    @click.password_option(confirmation_prompt=True)
    def set_admin(password):
        """Set the owner password and expire existing owner sessions."""
        if not 12 <= len(password) <= 256:
            raise click.ClickException("Set a password between 12 and 256 characters.")
        db = get_db()
        with db:
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", [
                ("_owner_password", generate_password_hash(password)),
                ("_owner_session", secrets.token_hex(32)),
            ])
            db.execute("DELETE FROM login_attempts")
        click.echo("后台密码已设置。")

    @app.cli.command("backup")
    @click.argument("destination", type=click.Path(path_type=Path))
    def backup(destination):
        """Write a consistent database and media backup to a new ZIP file."""
        data = current_app.config["DATA_DIR"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            snapshot = Path(temp) / "blog.sqlite3"
            archive = Path(temp) / "backup.zip"
            db = get_db()
            with db:
                db.execute("BEGIN IMMEDIATE")
                with closing(sqlite3.connect(data / "blog.sqlite3")) as source, closing(sqlite3.connect(snapshot)) as copy:
                    source.backup(copy)
                    copy.execute("PRAGMA journal_mode = DELETE")
                with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
                    bundle.write(snapshot, "blog.sqlite3")
                    for row in db.execute("SELECT filename FROM media"):
                        filename = row["filename"]
                        bundle.write(data / "media" / filename, f"media/{filename}")
            archive.chmod(0o600)
            try:
                os.link(archive, destination)
            except FileExistsError as error:
                raise click.ClickException(f"Backup already exists: {destination}") from error
        click.echo(f"备份已保存到 {destination}")


@click.command()
@click.argument("archive", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("destination", type=click.Path(path_type=Path))
def restore(archive, destination):
    """Restore an Orbit backup to a new data directory."""
    if destination.exists() or destination.is_symlink():
        raise click.ClickException("请选择一个尚不存在的恢复目录。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "data"
        staging.mkdir(mode=0o700)
        (staging / "media").mkdir()
        seen = set()
        try:
            with zipfile.ZipFile(archive) as bundle:
                for entry in bundle.infolist():
                    name = entry.filename
                    valid = name == "blog.sqlite3" or (
                        name.startswith("media/") and MEDIA_NAME.fullmatch(name.removeprefix("media/"))
                    )
                    if not valid or name in seen:
                        raise ValueError("unexpected archive entry")
                    seen.add(name)
                    with bundle.open(entry) as source, (staging / name).open("xb") as output:
                        shutil.copyfileobj(source, output)
            if "blog.sqlite3" not in seen:
                raise ValueError("database missing")
            with closing(sqlite3.connect(staging / "blog.sqlite3")) as restored, restored:
                if restored.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("database integrity check failed")
                expected = {f"media/{name}" for name, in restored.execute("SELECT filename FROM media")}
                if seen != expected | {"blog.sqlite3"}:
                    raise ValueError("media list does not match database")
                restored.execute("UPDATE settings SET value = ? WHERE key = '_owner_session'", (secrets.token_hex(32),))
                restored.execute("UPDATE settings SET value = ? WHERE key = '_session_secret'", (secrets.token_hex(32),))
                restored.execute("DELETE FROM login_attempts")
            staging.rename(destination)
        except (ValueError, sqlite3.Error, zipfile.BadZipFile, OSError) as error:
            raise click.ClickException(f"恢复失败（{error}）") from error
    click.echo(f"已恢复到 {destination}")


if __name__ == "__main__":
    restore()
