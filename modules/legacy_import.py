"""
Importación única de las tracklists y el análisis del JSON al catálogo (tarea 10 de LaSelecta).

Hasta la tarea 10, LaSelecta guardaba en `data["laselecta"]` (clave local del JSON):

    playlists = [{"id", "name", "tracks": [{"path", "title", "artist", "album", "genre", "duration", "bpm", "key"}]}]
    analysis  = {ruta guardada: {"bpm", "key", "duration"}}

con las rutas de `data_store.to_stored_path` (relativas a Proyectos/ si se podía) o heredadas de otro
usuario de Windows.

- `run()` lo pasa al catálogo **una vez**: el catálogo lo apunta en `meta` y repetirlo no hace nada.
- **El JSON no se toca** (ni se guarda): queda como vuelta atrás, y `schema_version` no sube.
- Las rutas se resuelven con `data_store.expected_path`, que **nunca** coge otro archivo por llamarse
  igual (ADR 0020). Un archivo que no está entra igual, sin ficha: se enlaza al escanear si aparece en
  su ruta, o a mano.
- Un `"Desconocido"` de las tracklists antiguas pasa a artista o álbum vacío.
- Lo que aún no tiene ficha (la carpeta no se ha escaneado) se enlaza por la ruta al escanear.

Sin Flet: aquí solo se lee el JSON; lo guarda `modules/catalog.py`.
"""
import os

from modules import applog
from modules import catalog
from modules import data_store as ds
from modules import tracklists as tl

_log = applog.get_logger("legacy_import")

DEFAULT_NAME = "Tracklist"     # el mismo nombre que da tracklists.create_playlist a una lista sin nombre


def _bpm(value):
    try:
        bpm = int(round(float(str(value).strip().replace(",", "."))))
    except (TypeError, ValueError):
        return None
    return bpm if bpm > 0 else None


def _duration(value):
    try:
        duration = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return duration if duration > 0 else 0.0


def _text(value):
    return str(value).strip() if value is not None else ""


def _resolve(stored):
    """La ruta absoluta donde debe estar lo guardado (exista o no), o '' si no hay ruta."""
    if not isinstance(stored, str) or not stored.strip():
        return ""
    return ds.expected_path(stored.strip())


def _entry(raw):
    path = _resolve(raw.get("path")) if isinstance(raw, dict) else ""
    if not path:
        return None
    return {"path": path, "title": _text(raw.get("title")),
            "artist": tl.clean_meta(_text(raw.get("artist"))), "album": tl.clean_meta(_text(raw.get("album"))),
            "genre": _text(raw.get("genre")), "bpm": _bpm(raw.get("bpm")),
            "musical_key": _text(raw.get("key")), "duration": _duration(raw.get("duration"))}


def read(cfg):
    """Lo que hay que importar de `cfg` (= data["laselecta"]), sin tocarlo ni mirar el catálogo.

    Devuelve (tracklists, análisis, resumen); el formato es el de `catalog.save_legacy_import`.
    """
    summary = {"playlists": 0, "entries": 0, "missing_files": 0, "skipped": 0, "analysis": 0}
    playlists = []
    raw_lists = cfg.get("playlists") if isinstance(cfg, dict) else None
    for raw in raw_lists if isinstance(raw_lists, list) else []:
        if not isinstance(raw, dict):
            summary["skipped"] += 1
            continue
        entries = []
        raw_entries = raw.get("tracks")
        for raw_entry in raw_entries if isinstance(raw_entries, list) else []:
            entry = _entry(raw_entry)
            if entry is None:
                summary["skipped"] += 1
                continue
            entries.append(entry)
        summary["entries"] += len(entries)
        summary["missing_files"] += sum(1 for e in entries if not os.path.isfile(e["path"]))
        playlists.append({"id": _text(raw.get("id")), "name": _text(raw.get("name")) or DEFAULT_NAME,
                          "entries": entries})
    summary["playlists"] = len(playlists)

    analysis = []
    raw_analysis = cfg.get("analysis") if isinstance(cfg, dict) else None
    for stored, values in (raw_analysis.items() if isinstance(raw_analysis, dict) else ()):
        path = _resolve(stored)
        if not path or not isinstance(values, dict):
            summary["skipped"] += 1
            continue
        item = {"path": path, "bpm": _bpm(values.get("bpm")), "musical_key": _text(values.get("key")),
                "duration": _duration(values.get("duration"))}
        if item["bpm"] is None and not item["musical_key"] and not item["duration"]:
            summary["skipped"] += 1
            continue
        analysis.append(item)
    summary["analysis"] = len(analysis)
    return playlists, analysis, summary


def run(cfg=None):
    """Importa una vez las tracklists y el análisis del JSON. Devuelve el resumen, o None si ya se hizo.

    Resumen: {playlists, entries, missing_files, skipped, analysis, linked_entries, linked_analysis}.
    `cfg` es `data["laselecta"]` (por defecto, el del JSON de la app); no se modifica.
    """
    if catalog.legacy_import_done() is not None:
        return None
    if cfg is None:
        cfg = ds.get_data().get("laselecta") or {}
    playlists, analysis, summary = read(cfg)
    linked = catalog.save_legacy_import(playlists, analysis, summary)
    if linked is None:
        return None
    summary = dict(summary, linked_entries=linked["entries"], linked_analysis=linked["analysis"])
    _log.info("Datos de LaSelecta del JSON importados al catálogo: %s", summary)
    return summary
