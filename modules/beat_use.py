"""
Usar un beat de la biblioteca en un tema (tarea 15 de LaSelecta, ADR 0016). Sin Flet: la pantalla está en
`library_sheet.py`.

«Usar en un tema» **copia** el audio en la carpeta del tema (`Proyectos/<álbum>/<tema>/`), pone esa copia en
`beat_path` y guarda en el tema `beat_origin`, el id de la ficha del catálogo de la que salió:

    beat_use.songs(ds.get_data()["projects"])        # [(id del tema, «Álbum › Carpeta › Tema»)] para elegir
    beat_use.use_beat(ds.get_data(), song_id, ficha) # copia y anota; quien llama guarda con ds.save_data()
    beat_use.songs_using(projects, ficha_id)         # los temas que la usan, calculados: no se guardan dos veces

- `beat_origin` es una clave nueva con "" por defecto: no sube `SCHEMA_VERSION` ni se añade al cargar (así los temas
  antiguos no cuentan como cambiados en la sincronización). Se lee siempre con `origin_of`.
- Cargar otro beat a mano en LyriCraft la vacía. Un id que no esté en el catálogo de este dispositivo (la biblioteca
  es de cada equipo, ADR 0015) se ignora sin borrarlo: puede ser una ficha del otro dispositivo.
- La copia siempre va a la carpeta del tema, aunque el original ya esté dentro de `Proyectos/` (otro tema): cada tema
  conserva el beat sobre el que se escribió. Si ya hay un archivo con ese nombre y es el mismo, se reutiliza; si es
  otro, la copia se llama «nombre (2).ext».
"""
import filecmp
import os
import shutil

from modules import applog
from modules import data_store as ds

_log = applog.get_logger("beat_use")

ORIGIN_KEY = "beat_origin"


def origin_of(song):
    """El id de la ficha de la que salió el beat del tema, o "" (beat cargado a mano o anterior a la tarea 15)."""
    value = song.get(ORIGIN_KEY) if isinstance(song, dict) else None
    return value if isinstance(value, str) else ""


def _walk(projects):
    """(álbum, carpeta o None, tema) de todos los temas, en el orden del árbol de Producer."""
    for proj in projects or ():
        if not isinstance(proj, dict):
            continue
        for song in proj.get("tracks") or ():
            if isinstance(song, dict):
                yield proj, None, song
        for sub in proj.get("subfolders") or ():
            if not isinstance(sub, dict):
                continue
            for song in sub.get("tracks") or ():
                if isinstance(song, dict):
                    yield proj, sub, song


def label(proj, sub, song):
    parts = [proj.get("name") or "—"] + ([sub.get("name") or "—"] if sub else []) + [song.get("title") or "—"]
    return " › ".join(parts)


def songs(projects):
    """Los temas que se pueden elegir: [(id, «Álbum › Carpeta › Tema»)], en el orden del árbol."""
    return [(song["id"], label(proj, sub, song)) for proj, sub, song in _walk(projects) if song.get("id")]


def find_song(projects, song_id):
    """(álbum, tema) del tema con ese id, o (None, None)."""
    for proj, _sub, song in _walk(projects):
        if song_id and song.get("id") == song_id:
            return proj, song
    return None, None


def current_beat_name(song):
    """El nombre del archivo del beat que ya tiene el tema, o "" si no tiene."""
    stored = str(song.get("beat_path") or "").replace("\\", "/")
    return os.path.basename(stored)


def songs_using(projects, track_id):
    """Los temas cuyo beat salió de esa ficha: [«Álbum › Carpeta › Tema»]."""
    if not track_id:
        return []
    return [label(proj, sub, song) for proj, sub, song in _walk(projects) if origin_of(song) == track_id]


def _same_file(a, b):
    try:
        return os.path.samefile(a, b) or filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def copy_into(src, folder):
    """Copia `src` en `folder` y devuelve la ruta de la copia. Nunca pisa un archivo distinto."""
    ds.ensure_folder(folder)
    name, ext = os.path.splitext(os.path.basename(src))
    dest, n = os.path.join(folder, name + ext), 1
    while os.path.exists(dest):
        if os.path.isfile(dest) and _same_file(src, dest):
            return dest
        n += 1
        dest = os.path.join(folder, f"{name} ({n}){ext}")
    part = dest + ".part"
    try:
        shutil.copy2(src, part)
        os.replace(part, dest)
    finally:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                _log.warning("No se pudo borrar la copia a medias %s", part, exc_info=True)
    return dest


def use_beat(data, song_id, track):
    """Copia el audio de la ficha `track` ({id, path}) en el tema `song_id` y anota su origen. Devuelve el tema.

    No guarda: quien llama hace `ds.save_data()`. Lanza KeyError si el tema ya no existe, FileNotFoundError si el
    original no está y OSError si la copia falla (en esos casos el tema queda como estaba).
    """
    proj, song = find_song(data.get("projects"), song_id)
    if song is None:
        raise KeyError(song_id)
    src = track.get("path") or ""
    if not os.path.isfile(src):
        raise FileNotFoundError(src)
    dest = copy_into(src, ds.track_folder(proj, song))
    song["beat_path"] = ds.to_stored_path(dest)
    song[ORIGIN_KEY] = str(track["id"])
    return song
