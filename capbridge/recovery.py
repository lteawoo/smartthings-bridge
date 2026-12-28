"""Local recovery copies, with offline and read-only defaults after restore."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .model import validate


def save(path, body):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(body)


def copy_install(config, target, *, restore=False):
    src = Path(config)
    cfg = json.loads(src.read_text(encoding="utf-8-sig"))
    validate(cfg)
    directory = src.parent if restore else Path(cfg["data"])
    dest = Path(target).resolve()
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name in ("server.key", "server.crt", "root.crt"):
        file = directory / name
        if file.is_symlink() or not file.is_file():
            raise ValueError("missing installation material")
        save(dest / name, file.read_bytes())
    db = directory / "bridge.sqlite"
    if db.exists():
        out = dest / "bridge.sqlite"
        save(out, b"")
        with (
            closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as live,
            closing(sqlite3.connect(out)) as backup,
        ):
            live.backup(backup)
            if backup.execute("pragma quick_check").fetchone() != ("ok",):
                raise ValueError("invalid backup")
    if restore:
        cfg.update(mode="shadow", data=str(dest), enroll_until=0)
        for k in (
            "mqtt",
            "ha",
            "snapshot",
            "ha_snapshot",
            "source_poll",
            "expires",
            "auto_enroll",
        ):
            cfg.pop(k, None)
        for d in cfg["devices"].values():
            d.pop("write", None)
    save(dest / "config.json", json.dumps(cfg, indent=2).encode())
