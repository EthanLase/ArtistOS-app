"""Hook PostToolUse: pasa ruff al .py que Claude acaba de editar.

Si ruff encuentra errores, sale con 2 y Claude ve el resultado para arreglarlo.
Si ruff no está instalado, no hace nada (no debe estorbar).
"""
import json
import subprocess
import sys

def main():
    try:
        datos = json.load(sys.stdin)
    except ValueError:
        return 0
    ruta = (datos.get("tool_input", {}) or {}).get("file_path", "")
    if not ruta.endswith(".py"):
        return 0
    try:
        r = subprocess.run([sys.executable, "-m", "ruff", "check", ruta],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    if "No module named ruff" in r.stderr:
        return 0
    if r.returncode != 0:
        print(r.stdout or r.stderr, file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
