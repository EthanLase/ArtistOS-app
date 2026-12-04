"""Hook PreToolUse: impide que Claude edite o suba a git los datos reales.

Bloquea (código de salida 2):
- Edit/Write/MultiEdit sobre artist_os_data.json (y sus .bak) o cookies.txt.
- Comandos de Bash que hagan `git add`/`git commit -a` mencionando esos archivos,
  o `git add -f`/`--force` (el JSON real está en .gitignore y solo entraría forzado).
"""
import json
import re
import sys

PROTEGIDOS = re.compile(r"artist_os_data\.json|cookies\.txt|artist_os_catalog\.db", re.I)

def main():
    try:
        datos = json.load(sys.stdin)
    except ValueError:
        return 0
    herramienta = datos.get("tool_name", "")
    entrada = datos.get("tool_input", {}) or {}
    if herramienta in ("Edit", "Write", "MultiEdit"):
        ruta = entrada.get("file_path", "")
        if PROTEGIDOS.search(ruta.replace("\\", "/").rsplit("/", 1)[-1]):
            print(f"Bloqueado: {ruta} son datos reales del usuario y no se editan.", file=sys.stderr)
            return 2
    if herramienta == "Bash":
        cmd = entrada.get("command", "")
        if re.search(r"\bgit\s+add\b[^\n;&|]*\s(-f|--force)\b", cmd):
            print("Bloqueado: git add forzado. Los datos privados están en .gitignore a propósito.", file=sys.stderr)
            return 2
        if re.search(r"\bgit\s+(add|commit)\b", cmd) and PROTEGIDOS.search(cmd):
            print("Bloqueado: no se suben a git los datos reales, las cookies ni el catálogo.", file=sys.stderr)
            return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
