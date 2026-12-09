from __future__ import annotations

import os
import tomllib
from io import StringIO
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def private_values():
    out = {}
    try:
        p = ROOT / ".streamlit" / "secrets.toml"
        if p.exists():
            out.update(tomllib.loads(p.read_text(encoding="utf-8-sig")))
        p = ROOT / ".env"
        if p.exists():
            raw = p.read_bytes()
            encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            out.update(dotenv_values(stream=StringIO(raw.decode(encoding)), interpolate=False))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise ValueError("No se pudo leer la configuración privada. Revisa su formato.") from None
    return out


def setting(name, default=""):
    return str(os.environ.get(name) or private_values().get(name) or default).strip()


def integer(name, default, low, high):
    try:
        return max(low, min(high, int(setting(name, default))))
    except ValueError:
        raise ValueError(f"{name} debe ser un número entero.") from None


def private_key(name):
    value = setting(name)
    if not value or value.upper().startswith(("PEGA_", "TU_")) or any(c.isspace() for c in value):
        raise ValueError(f"Configura {name} en .env o en Streamlit Settings → Secrets.")
    return value


def api_key():
    return private_key("API_SPORTS_KEY")


def ninjas_key():
    return private_key("NINJAS_API_KEY")


def source():
    value = setting("NBA_SOURCE", "nba_com")
    if value not in {"nba_com", "api_sports"}:
        raise ValueError("NBA_SOURCE debe ser nba_com o api_sports.")
    return value


def db_path(selected_source=None):
    selected = selected_source or source()
    configured = setting(
        "NBA_DB", "data/nba_com.sqlite" if selected == "nba_com" else "data/nba.sqlite"
    )
    # La configuración anterior apuntaba aquí. Conservarla y abrir otra base para
    # NBA.com evita duplicar partidos o confundir IDs incompatibles de proveedores.
    if selected == "nba_com" and configured.replace("\\", "/") == "data/nba.sqlite":
        configured = "data/nba_com.sqlite"
    path = Path(configured)
    return path if path.is_absolute() else ROOT / path


def auto_sync():
    return setting("NBA_AUTO_SYNC", "false").lower() in {"true", "1", "yes"}


def setup():
    path = ROOT / ".env"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write((ROOT / ".env.example").read_text())
    else:
        raw = path.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        content = raw.decode(encoding)
        values = dotenv_values(stream=StringIO(content), interpolate=False)
        additions = {"NBA_SOURCE": "nba_com", "NINJAS_API_KEY": '""'}
        missing = [f"{name}={value}" for name, value in additions.items() if name not in values]
        if missing:
            path.write_text(
                content.rstrip("\r\n") + "\n" + "\n".join(missing) + "\n", encoding=encoding
            )
