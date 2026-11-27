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
