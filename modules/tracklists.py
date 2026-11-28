"""
Tracklists de LaSelecta: listas reutilizables y exportables.

Datos (dentro de data['laselecta']):
    playlists = [{"id", "name", "tracks": [entrada, ...]}]
    entrada   = {"path", "title", "artist", "album", "genre", "duration", "bpm", "key"}
La ruta se guarda con data_store.to_stored_path (relativa a Proyectos/ si es posible).

Exportación:
    M3U8   -> Rekordbox, VirtualDJ, Mixxx, Traktor y la mayoría de programas.
    CSV    -> hoja de cálculo / otros programas (incluye BPM, tonalidad y Camelot).
    Serato -> archivo .crate (formato binario de Serato; ver nota en export_serato_crate).
"""
import csv
import os
import re
import struct
from modules import data_store as ds
from modules.musickeys import camelot


# ----------------------------------------------------------------- datos
# Hasta la versión 0.6.0, un artista o álbum sin dato se guardaba con esta palabra. No es un texto
# de pantalla (el que se ve sale de i18n): solo sirve para reconocer esos datos antiguos.
_LEGACY_UNKNOWN = "Desconocido"


def clean_meta(value):
    """Artista o álbum tal como se guardan y se comparan: "" si no se conoce."""
    return "" if not value or value == _LEGACY_UNKNOWN else value


def get_playlists(cfg):
    return cfg.setdefault("playlists", [])


def find_playlist(cfg, pid):
    return next((p for p in get_playlists(cfg) if p.get("id") == pid), None)


def create_playlist(cfg, name):
    playlist = {"id": ds.new_id("pl"), "name": name.strip() or "Tracklist", "tracks": []}
    get_playlists(cfg).append(playlist)
    return playlist


def entry_from_track(t):
    return {
        "path": ds.to_stored_path(t["path"]),
        "title": t.get("title", ""), "artist": clean_meta(t.get("artist")),
        "album": clean_meta(t.get("album")),
        "genre": t.get("genre", ""), "duration": float(t.get("duration") or 0.0),
        "bpm": str(t.get("bpm", "")), "key": t.get("key", ""),
    }


def add_tracks(playlist, tracks):
    """Añade temas sin duplicar rutas. Devuelve (añadidos, omitidos)."""
    existing = {e["path"] for e in playlist["tracks"]}
    added = skipped = 0
    for t in tracks:
        entry = entry_from_track(t)
        if entry["path"] in existing:
            skipped += 1
            continue
        playlist["tracks"].append(entry)
        existing.add(entry["path"])
        added += 1
    return added, skipped


def move_entry(playlist, index, delta):
    new = index + delta
    items = playlist["tracks"]
    if not (0 <= index < len(items) and 0 <= new < len(items)):
        return False
    items[index], items[new] = items[new], items[index]
    return True


def remove_entry(playlist, index):
    if 0 <= index < len(playlist["tracks"]):
        del playlist["tracks"][index]
        return True
    return False


# ----------------------------------------------------------------- originales movidos
def _original_key(stored):
    """Para saber si dos rutas guardadas apuntan al mismo original, exista o no."""
    return os.path.normcase(os.path.normpath(ds.expected_path(stored))) if stored else ""


def _index(cfg):
    """{clave del original: [(tracklist, entrada)]}. Cada ruta distinta se mira en disco una sola vez."""
    index, keys = {}, {}
    for playlist in get_playlists(cfg):
        for entry in playlist["tracks"]:
            stored = entry.get("path") or ""
            if stored not in keys:
                keys[stored] = _original_key(stored)
            if keys[stored]:
                index.setdefault(keys[stored], []).append((playlist, entry))
    return index


def _entries_of(cfg, stored):
    """[(tracklist, entrada)] de todas las entradas que usan ese original."""
    return _index(cfg).get(_original_key(stored), [])


def missing_originals(cfg):
    """Los originales que no están donde dice su ruta, cada uno una vez y en el orden de las listas.

    [{"stored": ruta guardada, "playlists": [nombres], "contents": [(nombre, claves de esa lista)]}]
    """
    index = _index(cfg)
    contents = {}
    for key, uses in index.items():
        for playlist, _entry in uses:
            contents.setdefault(playlist["id"], set()).add(key)
    missing = []
    for uses in index.values():
        stored = uses[0][1]["path"]
        if os.path.isfile(ds.expected_path(stored)):
            continue
        lists = {playlist["id"]: playlist["name"] for playlist, _entry in uses}
        missing.append({"stored": stored, "playlists": list(lists.values()),
                        "contents": [(name, contents[pid]) for pid, name in lists.items()]})
    return missing


def repeats_in(original, new_path):
    """Como playlists_that_would_repeat, para un elemento de missing_originals y sin volver al disco."""
    key = _original_key(ds.to_stored_path(new_path))
    return [name for name, keys in original["contents"] if key in keys]


def playlists_using(cfg, stored):
    """Las tracklists que usan ese original, sin repetir y en su orden."""
    names = {}
    for playlist, _entry in _entries_of(cfg, stored):
        names[playlist["id"]] = playlist["name"]
    return list(names.values())


def playlists_that_would_repeat(cfg, old, new_path):
    """Las que, al cambiar `old` por `new_path`, tendrían ese archivo en más de una entrada."""
    new_key = _original_key(ds.to_stored_path(new_path))
    if new_key == _original_key(old):
        return []
    using = {p["id"] for p, _e in _entries_of(cfg, old)}
    return [p["name"] for p in get_playlists(cfg)
            if p["id"] in using and any(_original_key(e.get("path")) == new_key for e in p["tracks"])]


def same_file_name(old, new_path):
    def name(path):
        return os.path.basename(str(path).replace("\\", "/")).casefold()
    return name(old) == name(new_path)


def relocate(cfg, old, new_path, info):
    """El original guardado como `old` está ahora en `new_path`: lo cambia en todas las tracklists.

    Con el mismo nombre de archivo, cada entrada conserva sus datos y el análisis guardado pasa
    también a la ruta nueva. Con otro nombre no se hereda nada: manda `info`, lo leído del archivo
    elegido. No se borra ninguna entrada ni ningún análisis. Devuelve las entradas cambiadas.
    """
    found = _entries_of(cfg, old)
    _move(cfg, found, old, new_path, info)
    return len(found)


def relocate_many(cfg, changes, read_info=None):
    """Varios `(ruta guardada, ruta nueva)` a la vez, con las mismas reglas que relocate.

    `read_info(ruta)` lee los datos de un archivo y solo se usa con los que cambian de nombre; sin él,
    esos no se admiten. Devuelve cuántos originales se han cambiado.
    """
    if read_info is None and not all(same_file_name(old, new) for old, new in changes):
        raise ValueError("Para cambiar de nombre hace falta leer el archivo nuevo")
    index = _index(cfg)                       # antes de cambiar nada: los antiguos faltan, los nuevos no
    # Todo se lee antes de tocar la primera entrada: si algo falla, no queda un cambio a medias.
    found = [(index.get(_original_key(old), []), old, new,
              {} if same_file_name(old, new) else read_info(new)) for old, new in changes]
    for uses, old, new, info in found:
        _move(cfg, uses, old, new, info)
    return sum(1 for uses, _old, _new, _info in found if uses)


def _move(cfg, found, old, new_path, info):
    new_stored = ds.to_stored_path(new_path)
    keep = same_file_name(old, new_path)
    if keep and found:
        analysis = cfg.get("analysis", {})
        for key in [old] + [e["path"] for _p, e in found]:
            if key in analysis and new_stored not in analysis:
                analysis[new_stored] = dict(analysis[key])
    for _playlist, entry in found:
        if keep:
            entry["path"] = new_stored
        else:
            entry.clear()
            entry.update(entry_from_track(dict(info, path=new_path)))


def total_duration(entries):
    return sum(float(e.get("duration") or 0) for e in entries)


def fmt_hms(seconds):
    s = int(seconds or 0)
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


# ----------------------------------------------------------------- exportación
# 'tracks' son diccionarios con 'path' ABSOLUTO existente + metadatos.
def _label(t):
    artist = clean_meta(t.get("artist"))
    if artist:
        return f"{artist} - {t.get('title', '')}"
    return t.get("title", "") or os.path.splitext(os.path.basename(t["path"]))[0]


def export_m3u8(tracks, dest):
    lines = ["#EXTM3U"]
    for t in tracks:
        secs = int(t.get("duration") or 0) or -1
        lines.append(f"#EXTINF:{secs},{_label(t)}")
        lines.append(os.path.abspath(t["path"]))
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return len(tracks)


def export_csv(tracks, dest):
    with open(dest, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel lo abre bien
        w = csv.writer(f)
        w.writerow(["#", "Título", "Artista", "Álbum", "BPM", "Tonalidad", "Camelot",
                    "Duración (s)", "Género", "Ruta"])
        for i, t in enumerate(tracks, 1):
            w.writerow([i, t.get("title", ""), clean_meta(t.get("artist")), clean_meta(t.get("album")),
                        t.get("bpm", ""),
                        t.get("key", ""), camelot(t.get("key", "")), int(t.get("duration") or 0),
                        t.get("genre", ""), os.path.abspath(t["path"])])
    return len(tracks)


def _chunk(tag, payload):
    return tag.encode("ascii") + struct.pack(">I", len(payload)) + payload


def serato_path(path):
    """Serato guarda la ruta relativa a la raíz del disco, sin letra de unidad y con '/'."""
    p = path.replace("\\", "/")
    if not re.match(r"^[A-Za-z]:/", p):  # ruta no-Windows: normalizar a absoluta
        p = os.path.abspath(path).replace("\\", "/")
    p = re.sub(r"^[A-Za-z]:", "", p)
    return p.lstrip("/")


def serato_crate_bytes(paths):
    data = _chunk("vrsn", "1.0/Serato ScratchLive Crate".encode("utf-16-be"))
    for p in paths:
        data += _chunk("otrk", _chunk("ptrk", serato_path(p).encode("utf-16-be")))
    return data


def export_serato_crate(tracks, dest):
    """
    Escribe un .crate de Serato (vrsn + otrk/ptrk, rutas en UTF-16BE).
    NOTA: generado a partir del formato documentado por la comunidad; no verificado con Serato DJ
    en esta versión. Colócalo en <Música>/_Serato_/Subcrates con Serato cerrado.
    """
    with open(dest, "wb") as f:
        f.write(serato_crate_bytes([t["path"] for t in tracks]))
    return len(tracks)


def serato_subcrates_dir():
    """Carpeta Subcrates de Serato en el disco principal (o '' si no existe)."""
    cand = os.path.join(os.path.expanduser("~"), "Music", "_Serato_", "Subcrates")
    return cand if os.path.isdir(cand) else ""
