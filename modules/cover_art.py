"""Carátulas de los temas para la notificación del reproductor nativo de Android (tarea 3c del móvil).

Lee la imagen que trae el propio archivo de audio (ID3 APIC, MP4 `covr`, FLAC y Ogg) y la copia a una caché de la
app. **Nunca escribe en el archivo de audio ni en su carpeta** (eso solo lo hace `tag_writer`). Sin Flet.

El nombre en la caché sale de la ruta, el tamaño y la fecha del audio (`cache_path`), así que se conoce antes de
extraer nada: el reproductor manda la cola con esas rutas y las va rellenando en segundo plano. La notificación
carga la imagen al empezar cada tema; si para entonces no existe (o el tema no tiene carátula), sale sin imagen.
"""
import base64
import hashlib
import os
import tempfile

from modules import applog

try:
    import mutagen
    from mutagen.flac import Picture
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

_log = applog.get_logger("cover_art")

MAX_BYTES = 5 * 1024 * 1024     # una carátula más grande no es una carátula: se ignora
KEEP = 300                       # imágenes que se guardan en la caché (las más antiguas se borran)


def cache_path(path, cache_dir):
    """Dónde iría la carátula de `path`, o None si el archivo no existe. No lee el audio ni escribe nada."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8", "surrogatepass")
    return os.path.join(cache_dir, hashlib.sha1(key).hexdigest() + ".img")


def _picture(audio):
    """Los bytes de la carátula de un archivo abierto con mutagen, o None. Prefiere la portada (tipo 3)."""
    tags = getattr(audio, "tags", None)
    pics = []
    if tags is not None and hasattr(tags, "getall"):                    # ID3 (MP3, AIFF, WAV)
        pics = [(p.type, p.data) for p in tags.getall("APIC")]
    elif tags is not None and "covr" in tags:                           # MP4 / M4A
        pics = [(3, bytes(c)) for c in tags["covr"]]
    if not pics and getattr(audio, "pictures", None):                   # FLAC
        pics = [(p.type, p.data) for p in audio.pictures]
    if not pics and tags is not None:                                   # Ogg Vorbis / Opus
        try:
            blocks = tags.get("metadata_block_picture") or []
        except Exception:
            blocks = []
        for block in blocks:
            try:
                p = Picture(base64.b64decode(block))
                pics.append((p.type, p.data))
            except Exception:
                _log.debug("Carátula Ogg ilegible", exc_info=True)
    pics = [(t, d) for t, d in pics if d and len(d) <= MAX_BYTES]
    if not pics:
        return None
    pics.sort(key=lambda p: p[0] != 3)
    return pics[0][1]


def extract(path, cache_dir):
    """Copia la carátula de `path` a la caché y devuelve su ruta, o None si no tiene. Si ya está, no lee nada."""
    target = cache_path(path, cache_dir)
    if target is None:
        return None
    if os.path.isfile(target):
        return target
    if not HAVE_MUTAGEN:
        return None
    try:
        data = _picture(mutagen.File(path))
    except Exception:
        _log.warning("No se pudo leer la carátula de %s", os.path.basename(path), exc_info=True)
        return None
    if not data:
        return None
    try:
        os.makedirs(cache_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=cache_dir, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, target)         # la notificación nunca ve una imagen a medias
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
    except OSError:
        _log.warning("No se pudo guardar la carátula en la caché", exc_info=True)
        return None
    return target


def prune(cache_dir, keep=KEEP):
    """Deja en la caché solo las `keep` imágenes usadas más recientemente (y borra restos `.part`)."""
    try:
        entries = [e for e in os.scandir(cache_dir) if e.is_file()]
    except OSError:
        return
    images = sorted((e for e in entries if e.name.endswith(".img")), key=lambda e: e.stat().st_mtime, reverse=True)
    for e in images[keep:] + [e for e in entries if e.name.endswith(".part")]:
        try:
            os.remove(e.path)
        except OSError:
            _log.debug("No se pudo borrar %s de la caché de carátulas", e.name, exc_info=True)
