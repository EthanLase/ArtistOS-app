"""Comprueba que la versión es coherente en todo el repositorio.

Sin argumentos (CI normal):
  - `project.version` de pyproject.toml tiene formato X.Y.Z.
  - CHANGELOG.md tiene una sección para esa versión.

Con un tag como argumento (workflow de release):
  - además, el tag es exactamente `v` + esa versión.

Uso (desde la raíz del proyecto):
    python .github/scripts/check_version.py
    python .github/scripts/check_version.py v0.2.1
"""
import re
import sys
import tomllib
from pathlib import Path


def main(argv):
    with open("pyproject.toml", "rb") as fh:
        version = tomllib.load(fh)["project"]["version"]

    errors = []
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        errors.append(f"pyproject.toml: la versión «{version}» no tiene formato X.Y.Z")

    changelog = Path("CHANGELOG.md")
    heading = re.compile(rf"^## {re.escape(version)}( |$)", re.MULTILINE)
    if not changelog.exists():
        errors.append("falta CHANGELOG.md")
    elif not heading.search(changelog.read_text(encoding="utf-8")):
        errors.append(f"CHANGELOG.md no tiene una sección «## {version}»: regenéralo con git-cliff")

    if len(argv) > 1:
        tag = argv[1]
        if tag != f"v{version}":
            errors.append(f"el tag «{tag}» no coincide con la versión de pyproject.toml («v{version}»)")

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    if errors:
        return 1
    print(f"Versión {version}: correcta" + (f" (tag {argv[1]})" if len(argv) > 1 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
