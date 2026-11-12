"""Prueba de humo: importa la app entera con las dependencias reales del lockfile.

No abre ninguna ventana ni construye vistas; solo detecta dependencias que faltan
o imports rotos. Los datos apuntan a una carpeta temporal para no tocar el JSON real.

Uso (desde la raíz del proyecto):  python .github/scripts/smoke_imports.py
"""
import importlib
import os
import pkgutil
import sys
import tempfile

os.environ["FLET_APP_STORAGE_DATA"] = tempfile.mkdtemp(prefix="artistos_smoke_")
sys.path.insert(0, os.getcwd())

import flet  # noqa: E402
import librosa  # noqa: E402,F401
import mutagen  # noqa: E402,F401
import numpy  # noqa: E402,F401
import yt_dlp  # noqa: E402,F401

import main  # noqa: E402,F401
import modules  # noqa: E402

imported = []
for info in pkgutil.iter_modules(modules.__path__):
    if info.name.startswith("test_") or info.name == "fake_flet":
        continue
    importlib.import_module(f"modules.{info.name}")
    imported.append(info.name)

print(f"flet {flet.version.version} | {len(imported)} módulos importados: {', '.join(imported)}")
