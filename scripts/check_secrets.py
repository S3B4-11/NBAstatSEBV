"""Comprobación preventiva: solo imprime rutas, nunca posibles valores secretos."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
names = (
    subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    .stdout.decode()
    .split("\0")
)
bad = []
for name in names:
    if not name:
        continue
    p = Path(name)
    if (
        (p.name.startswith(".env") and p.name != ".env.example")
        or p.name == "secrets.toml"
        or p.suffix in {".sqlite", ".db", ".joblib", ".key", ".pem"}
        or name.startswith(("data/", "artifacts/", "reports/local/"))
    ):
        bad.append(name)
        continue
    try:
        text = (ROOT / p).read_text(encoding="utf-8")
    except (UnicodeError, OSError):
        continue
    for m in re.finditer(r'(?:API_SPORTS_KEY|NINJAS_API_KEY)\s*[=:]\s*[\'"]([^\'"\n]+)[\'"]', text):
        value = m[1].upper()
        if len(value) > 10 and not any(
            k in value for k in ["PEGA_", "TU_", "TEST_", "API_SPORTS_KEY", "NINJAS_API_KEY"]
        ):
            bad.append(name)
if bad:
    print("Revisa posibles archivos privados:", ", ".join(sorted(set(bad))))
    sys.exit(1)
print(
    "Sin archivos privados conocidos ni asignaciones de claves detectadas. Revisa también el diff."
)
