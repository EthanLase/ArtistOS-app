"""
Tracklists de LaSelecta: listas reutilizables y exportables.

Datos (dentro de data['laselecta']):
    playlists = [{"id", "name", "tracks": [entrada, ...]}]
    entrada   = {"path", "title", "artist", "album", "genre", "duration", "bpm", "key"}
La ruta se guarda con data_store.to_stored_path (relativa a Proyectos/ si es posible).

Exportación:
    M3U8   -> Rekordbox, VirtualDJ, Mixxx, Traktor y la mayoría de programas.
    CSV    -> hoja de cálculo / otros programas (incluye BPM, tonalidad y Camelot).
    Serato -> archivo .crate: en modules/serato.py.
"""
import copy
import csv
import os
from modules import catalog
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


def copy_name(name, taken, label):
    """El primer nombre libre para la copia de `name`: label(1), label(2)…

    `label(n)` da el nombre con su número (lo traduce la pantalla). Se compara sin mayúsculas ni espacios
    de los lados, para que la copia no se confunda con ninguna tracklist que ya exista.
    """
    used = {str(t).strip().casefold() for t in taken}
    n = 1
    while label(n).strip().casefold() in used:
        n += 1
    return label(n)


def duplicate_playlist(cfg, playlist, name):
    """Copia `playlist` con otro id y el nombre `name`, justo detrás de la original. Devuelve la copia.

    Los temas se copian enteros (copia profunda): cambiar una lista no toca la otra. Cada tema conserva
    su ficha del catálogo (`track_id` y la ruta con que se leyó), como en la original.
    """
    pls = get_playlists(cfg)
    clone = {"id": ds.new_id("pl"), "name": name.strip() or playlist["name"],
             "tracks": copy.deepcopy(playlist["tracks"])}
    at = next((i for i, p in enumerate(pls) if p is playlist), len(pls) - 1)
    pls.insert(at + 1, clone)
    return clone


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


def move_entry_to(playlist, index, target):
    """Lleva el tema de `index` a la posición `target` (arrastrar): los de en medio se desplazan.
    Devuelve False, sin tocar nada, si alguno está fuera de rango o es el mismo sitio."""
    items = playlist["tracks"]
    if index == target or not (0 <= index < len(items) and 0 <= target < len(items)):
        return False
    items.insert(target, items.pop(index))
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


# ----------------------------------------------------------------- en el catálogo (tarea 10)
# Desde la tarea 10 las tracklists se guardan en el catálogo, no en el JSON. La pantalla sigue
# trabajando con el formato de siempre ({"playlists": [...]}, entradas con ruta guardada y "key"):
# `catalog_load` lo lee del catálogo y `catalog_save` lo guarda entero.

def bpm_number(value):
    """Un BPM guardado como texto o número → entero positivo, o None."""
    try:
        bpm = int(round(float(str(value).strip().replace(",", "."))))
    except (TypeError, ValueError):
        return None
    return bpm if bpm > 0 else None


def duration_number(value):
    """Una duración guardada → segundos positivos, o 0.0."""
    try:
        duration = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return duration if duration > 0 else 0.0


def _text(value):
    return str(value).strip() if value is not None else ""


def to_catalog_entry(raw):
    """Una entrada del formato de siempre → la del catálogo (ruta absoluta), o None si no tiene ruta.

    La ruta se resuelve con `ds.expected_path`: nunca otro archivo por llamarse igual (ADR 0020).
    """
    stored = raw.get("path") if isinstance(raw, dict) else None
    if not isinstance(stored, str) or not stored.strip():
        return None
    return {"path": ds.expected_path(stored.strip()), "title": _text(raw.get("title")),
            "artist": clean_meta(_text(raw.get("artist"))), "album": clean_meta(_text(raw.get("album"))),
            "genre": _text(raw.get("genre")), "bpm": bpm_number(raw.get("bpm")),
            "musical_key": _text(raw.get("key")), "duration": duration_number(raw.get("duration"))}


def from_catalog_entry(entry):
    """Una entrada del catálogo → el formato de siempre (con su `track_id` y la ruta con que se leyó)."""
    stored = ds.to_stored_path(entry["path"])
    return {"path": stored, "loaded_path": stored, "title": entry["title"], "artist": entry["artist"],
            "album": entry["album"], "genre": entry["genre"], "duration": float(entry["duration"] or 0.0),
            "bpm": str(entry["bpm"] or ""), "key": entry["musical_key"], "track_id": entry["track_id"]}


def catalog_load():
    """Las tracklists del catálogo en el formato de siempre: {"playlists": [{id, name, tracks}]}."""
    return {"playlists": [{"id": p["id"], "name": p["name"],
                           "tracks": [from_catalog_entry(e) for e in p["entries"]]}
                          for p in catalog.playlists_full()]}


def catalog_save(lists):
    """Guarda en el catálogo todas las tracklists de `lists` (lanza catalog.ListsError o sqlite3.Error)."""
    out = []
    for playlist in get_playlists(lists):
        entries = []
        for raw in playlist["tracks"]:
            entry = to_catalog_entry(raw)
            if entry is not None:
                # Si la pantalla no cambió la ruta, la entrada sigue con su ficha aunque esta se haya movido
                # entre tanto (un escaneo la relocalizó); si la cambió, se busca la ficha de la ruta nueva.
                same = raw.get("loaded_path") == raw.get("path")
                entries.append(dict(entry, track_id=raw.get("track_id"), keep_track=same))
        out.append({"id": playlist["id"], "name": playlist["name"], "entries": entries})
    catalog.replace_playlists(out)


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


def m3u8_text(tracks, paths):
    """El contenido de un M3U8: de cada tema sus datos y, en «paths», la ruta que se escribe."""
    lines = ["#EXTM3U"]
    for t, path in zip(tracks, paths):
        secs = int(t.get("duration") or 0) or -1
        lines.append(f"#EXTINF:{secs},{_label(dict(t, path=path))}")
        lines.append(path)
    return "\n".join(lines) + "\n"


def export_m3u8(tracks, dest):
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(m3u8_text(tracks, [os.path.abspath(t["path"]) for t in tracks]))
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
