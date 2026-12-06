"""
Escribir en los archivos, solo a petición (tarea 14 de LaSelecta, ADR 0013). Sin Flet.

Desde la tarea 14 la app **no escribe nunca en los archivos por su cuenta**: editar la ficha y analizar BPM y
tonalidad solo guardan en el catálogo. Este módulo es lo único que escribe etiquetas, y solo cuando el usuario
pulsa «Escribir en los archivos» y confirma la vista previa.

    plans = preview(ids_de_fichas)       # qué cambiaría en cada archivo (solo lee)
    result = write(plans)                # escribe; un fallo no para los demás

- Campos: título, artista, álbum, género, BPM y tonalidad (`FIELDS`). **Tipo y etiquetas nunca salen del
  catálogo.** Un campo vacío en la ficha no borra lo que tenga el archivo.
- Formatos (`FORMATS`): MP3 (ID3v2.3), FLAC, OGG y Opus (Vorbis comments: `BPM` e `INITIALKEY` para BPM y
  tonalidad), y M4A, sin tonalidad (no tiene un campo estándar). WAV, AAC, WEBM y el resto no se escriben: la
  vista previa los cuenta aparte.
- `write` vuelve a comprobar cada archivo justo antes de escribir (si cambió desde la vista previa, se usa lo
  que hay ahora) y lee lo escrito para confirmarlo.
"""
import os

from modules import applog
from modules import catalog

try:
    import mutagen
    from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TBPM, TCON, TIT2, TKEY, TPE1
    from mutagen.mp4 import MP4
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

_log = applog.get_logger("tag_writer")

FIELDS = ("title", "artist", "album", "genre", "bpm", "musical_key")
# Extensión → manera de escribir.
FORMATS = {".mp3": "id3", ".flac": "vorbis", ".ogg": "vorbis", ".opus": "vorbis", ".m4a": "mp4", ".mp4": "mp4"}
UNSUPPORTED_FIELDS = {"mp4": ("musical_key",)}

_ID3 = {"title": "TIT2", "artist": "TPE1", "album": "TALB", "genre": "TCON", "bpm": "TBPM", "musical_key": "TKEY"}
_VORBIS = {"title": "title", "artist": "artist", "album": "album", "genre": "genre", "bpm": "bpm",
           "musical_key": "initialkey"}
_MP4 = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "genre": "\xa9gen", "bpm": "tmpo"}


def format_of(path):
    """«id3», «vorbis», «mp4» o None si ese formato no se escribe."""
    return FORMATS.get(os.path.splitext(path)[1].lower())


def _text(value):
    return "" if value is None else str(value).strip()


def _bpm_text(value):
    text = _text(value).split(".")[0]
    return text if text.isdigit() and int(text) > 0 else ""


# ------------------------------------------------------------------ leer lo que tiene el archivo

def read_file(path, kind=None):
    """Lo que el archivo tiene ahora en cada campo de FIELDS ("" si nada). Lanza si no se puede abrir."""
    kind = kind or format_of(path)
    values = dict.fromkeys(FIELDS, "")
    if kind == "id3":
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            return values
        for name, frame in _ID3.items():
            if frame in tags:
                values[name] = _text(tags[frame])
    elif kind == "vorbis":
        audio = mutagen.File(path)
        if audio is None:
            raise ValueError("no es un archivo de audio que se pueda leer")
        tags = audio.tags or {}
        for name, key in _VORBIS.items():
            found = tags.get(key) if hasattr(tags, "get") else None
            values[name] = _text(found[0]) if found else ""
    elif kind == "mp4":
        tags = MP4(path).tags or {}
        for name, key in _MP4.items():
            found = tags.get(key)
            if found:
                values[name] = _text(found[0])
    else:
        raise ValueError("formato no admitido")
    values["bpm"] = _bpm_text(values["bpm"])
    return values


def _wanted(rec):
    """Lo que dice la ficha, en el mismo formato que `read_file`."""
    return {"title": _text(rec.get("title")), "artist": _text(rec.get("artist")), "album": _text(rec.get("album")),
            "genre": _text(rec.get("genre")), "bpm": _bpm_text(rec.get("bpm")),
            "musical_key": _text(rec.get("musical_key"))}


def _changes(current, wanted, kind):
    """[(campo, lo que tiene, lo que tendrá)] de los campos que cambian. Un campo vacío en la ficha no borra."""
    skip = UNSUPPORTED_FIELDS.get(kind, ())
    return [(f, current[f], wanted[f]) for f in FIELDS
            if f not in skip and wanted[f] and wanted[f] != current[f]]


# ------------------------------------------------------------------ vista previa

def preview(track_ids):
    """Qué cambiaría en cada archivo, sin tocar nada. Una entrada por ficha:

    {track_id, path, kind, changes: [(campo, antes, después)], skipped_fields: [campos que ese formato no admite
    y la ficha tiene], problem: None | "unsupported" | "missing" | "unreadable" | "no_mutagen", error}
    """
    plans = []
    for track_id in track_ids:
        rec = catalog.get_track(track_id)
        if rec is None:
            continue
        path, kind = rec["path"], format_of(rec["path"])
        plan = {"track_id": track_id, "path": path, "kind": kind, "changes": [], "skipped_fields": [],
                "problem": None, "error": ""}
        wanted = _wanted(rec)
        if not HAVE_MUTAGEN:
            plan["problem"] = "no_mutagen"
        elif kind is None:
            plan["problem"] = "unsupported"
        elif rec["missing"] or not os.path.isfile(path):
            plan["problem"] = "missing"
        else:
            try:
                plan["changes"] = _changes(read_file(path, kind), wanted, kind)
            except Exception as ex:
                _log.warning("No se pudieron leer las etiquetas de %s", path, exc_info=True)
                plan["problem"], plan["error"] = "unreadable", str(ex)
            plan["skipped_fields"] = [f for f in UNSUPPORTED_FIELDS.get(kind, ()) if wanted[f]]
        plans.append(plan)
    return plans


def summary(plans):
    """{to_write, unchanged, unsupported, missing, unreadable}: cuántos archivos hay en cada caso."""
    out = {"to_write": 0, "unchanged": 0, "unsupported": 0, "missing": 0, "unreadable": 0}
    for p in plans:
        if p["problem"] in ("unsupported", "no_mutagen"):
            out["unsupported"] += 1
        elif p["problem"]:
            out[p["problem"]] += 1
        elif p["changes"]:
            out["to_write"] += 1
        else:
            out["unchanged"] += 1
    return out


# ------------------------------------------------------------------ escribir

def _write_id3(path, values):
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    frames = {"TIT2": TIT2, "TPE1": TPE1, "TALB": TALB, "TCON": TCON, "TBPM": TBPM, "TKEY": TKEY}
    for name, value in values.items():
        frame = _ID3[name]
        tags.delall(frame)
        tags.add(frames[frame](encoding=3, text=[value]))
    tags.save(path, v2_version=3)


def _write_vorbis(path, values):
    audio = mutagen.File(path)
    if audio is None:
        raise ValueError("no es un archivo de audio que se pueda leer")
    if audio.tags is None:
        audio.add_tags()
    for name, value in values.items():
        audio[_VORBIS[name]] = [value]
    audio.save()


def _write_mp4(path, values):
    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    for name, value in values.items():
        audio.tags[_MP4[name]] = [int(value)] if name == "bpm" else [value]
    audio.save()


_WRITERS = {"id3": _write_id3, "vorbis": _write_vorbis, "mp4": _write_mp4}


def write(plans, progress=None, cancel=None):
    """Escribe los archivos de la vista previa que tienen cambios. Un fallo en uno no para los demás.

    `progress(hechos, total, ruta)` tras cada archivo; `cancel()` → True para parar entre archivos. Devuelve
    {written: [rutas], failed: [(ruta, error)], unchanged: n, cancelled: bool}.
    """
    todo = [p for p in plans if not p["problem"] and p["changes"]]
    result = {"written": [], "failed": [], "unchanged": 0, "cancelled": False}
    for i, plan in enumerate(todo, 1):
        if cancel and cancel():
            result["cancelled"] = True
            break
        path, kind = plan["path"], plan["kind"]
        try:
            rec = catalog.get_track(plan["track_id"])
            if rec is None:
                raise ValueError("la ficha ya no existe")
            wanted = _wanted(rec)
            changes = _changes(read_file(path, kind), wanted, kind)     # lo que hay ahora, no lo de la vista previa
            if not changes:
                result["unchanged"] += 1
            else:
                _WRITERS[kind](path, {f: new for f, _old, new in changes})
                after = read_file(path, kind)
                wrong = [f for f, _old, new in changes if after[f] != new]
                if wrong:
                    raise ValueError("no se guardó: " + ", ".join(wrong))
                result["written"].append(path)
        except Exception as ex:
            _log.warning("No se pudieron escribir las etiquetas en %s", path, exc_info=True)
            result["failed"].append((path, str(ex) or type(ex).__name__))
        if progress:
            progress(i, len(todo), path)
    _log.info("Escritura en archivos: %s escritos, %s con error, %s sin cambios%s", len(result["written"]),
              len(result["failed"]), result["unchanged"], " (cancelada)" if result["cancelled"] else "")
    return result
