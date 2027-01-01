"""
Escaneo de las carpetas del catálogo (tarea 8 de LaSelecta, ADR 0012). Sin interfaz y sin Flet.

- `scan()` recorre las carpetas del catálogo y crea o pone al día una ficha por archivo de audio, con
  sus etiquetas (mutagen, **solo lectura**) y su huella (`modules/fingerprint.py`). Lo guarda con las
  funciones de `modules/catalog.py`, en tandas de `BATCH`: si se cancela, lo hecho queda guardado.
- **Reescaneo rápido:** un archivo con la misma ruta, tamaño y fecha, y huella de la versión actual del
  método, no se vuelve a leer.
- **Nunca borra fichas.** Lo que no aparece en un recorrido **completo** queda «no encontrado»; una
  carpeta que no está (un disco desconectado) deja así todas sus fichas. Un recorrido cancelado o con
  subcarpetas que no se pudieron leer no da nada por perdido.
- **Permisos de Android** (`access`, los valores de `media_access`): sin permiso no se escanea nada,
  porque la carpeta parece vacía sin dar error; con solo el de audio, los .webm que no se ven no se dan
  por perdidos.
- **Relocalizar** (tarea 9): un archivo movido o renombrado aparece como ficha nueva y la antigua queda
  «no encontrada». Al final del escaneo, `catalog.relocate` las empareja por la huella cuando no hay
  dudas (la antigua pasa al archivo y la nueva se borra); las dudas quedan en
  `catalog.relocation_doubts()` y el usuario las resuelve con `catalog.relink` o `link_file`.
- Un solo escaneo a la vez (`ScanBusy`). `start()` lo lanza en un hilo; el progreso llega con
  `progress(hechos, total, ruta)` desde ese hilo.
"""
import contextlib
import os
import threading

from modules import applog
from modules import catalog
from modules import fingerprint as fp
from modules import tracklists as tl

try:
    import mutagen
    from mutagen.id3 import ID3
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

_log = applog.get_logger("library_scan")

AUDIO_EXTS = fp.EXTENSIONS
# Los mismos valores que modules/media_access (que no se importa aquí para no depender de Flet).
ALL, AUDIO_ONLY, NONE = "all", "audio", "none"
BATCH = 100

_busy = threading.Lock()
_threads = 0                 # hilos de `start` vivos, aviso final incluido (ver is_running)
_threads_lock = threading.Lock()


class ScanBusy(RuntimeError):
    """Ya hay un escaneo en marcha."""


def is_running():
    """Hay un escaneo en marcha, o uno de `start` que aún está dando su aviso final (`on_done`): ese aviso
    puede guardar en el catálogo, y quien espera a que acabe el escaneo no debe adelantarse."""
    return _busy.locked() or _threads > 0


@contextlib.contextmanager
def exclusive():
    """`with exclusive():` impide que empiece un escaneo mientras se mueven archivos (`modules/organize.py`): los
    daría por perdidos o crearía fichas repetidas. Lanza ScanBusy si ya hay uno."""
    if not _busy.acquire(blocking=False):
        raise ScanBusy()
    try:
        yield
    finally:
        _busy.release()


# ------------------------------------------------------------------ etiquetas

def _bpm(value):
    text = str(value or "").split(".")[0].strip()
    return int(text) if text.isdigit() and 0 < int(text) < 1000 else None


def read_tags(path):
    """Los campos de la ficha (catalog.TAG_FIELDS) desde el nombre y las etiquetas del archivo.

    Sin etiquetas, el título y el artista salen de un nombre «Artista - Título». Solo lee.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    artist, title = "", stem
    if " - " in stem:
        artist, title = (part.strip() for part in stem.split(" - ", 1))
    tags = {"title": title, "artist": artist, "album": "", "genre": "", "bpm": None, "musical_key": "",
            "duration": 0.0}
    if HAVE_MUTAGEN:
        try:
            audio = mutagen.File(path, easy=True)
            if audio is not None:
                def first(name):
                    try:
                        value = audio.get(name)
                    except Exception:
                        _log.debug("No se pudo leer la etiqueta %s de %s", name, path, exc_info=True)
                        return ""
                    return str(value[0]).strip() if value else ""

                tags["title"] = first("title") or tags["title"]
                tags["artist"] = first("artist") or tags["artist"]
                tags["album"] = first("album")
                tags["genre"] = first("genre")
                tags["bpm"] = _bpm(first("bpm"))
                try:
                    tags["duration"] = float(audio.info.length or 0.0)
                except Exception:
                    _log.debug("No se pudo leer la duración de %s", path, exc_info=True)
        except Exception:
            _log.debug("mutagen no pudo abrir %s", path, exc_info=True)
        if path.lower().endswith(".mp3"):
            try:
                id3 = ID3(path)
                if "TBPM" in id3:
                    tags["bpm"] = _bpm(id3["TBPM"]) or tags["bpm"]
                if "TKEY" in id3:
                    tags["musical_key"] = str(id3["TKEY"]).strip()
            except Exception:
                _log.debug("No se pudieron leer las etiquetas ID3 de %s", path, exc_info=True)
    tags["artist"], tags["album"] = tl.clean_meta(tags["artist"]), tl.clean_meta(tags["album"])
    return tags


# ------------------------------------------------------------------ recorrido

def _list_files(folder, cancel):
    """Los audios de `folder` y sus subcarpetas, ordenados. Devuelve (rutas, completo).

    `completo` es False si alguna subcarpeta no se pudo leer o se canceló: entonces no se puede saber
    qué falta.
    """
    files, problems = [], []

    def on_error(error):
        problems.append(error)
        _log.warning("No se pudo leer %s al escanear", getattr(error, "filename", folder), exc_info=error)

    for root, dirs, names in os.walk(folder, onerror=on_error):
        if cancel.is_set():
            return files, False
        dirs.sort()
        files.extend(os.path.join(root, n) for n in sorted(names) if n.lower().endswith(AUDIO_EXTS))
    return files, not problems


def _record(path, st, result):
    try:
        print_ = fp.fingerprint(path)
    except fp.FingerprintError as ex:
        _log.info("Sin huella para %s: %s", path, ex)
        print_ = None
    except OSError:
        _log.warning("No se pudo leer %s para su huella", path, exc_info=True)
        print_ = None
    if print_ is None:
        result["no_fingerprint"] += 1
    rec = {"path": path, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "fingerprint": print_,
           "fp_version": fp.METHOD_VERSION}
    rec.update(read_tags(path))
    return rec


def _notify(progress, done, total, path):
    if progress is None:
        return
    try:
        progress(done, total, path)
    except Exception:
        _log.warning("Falló el aviso de progreso del escaneo", exc_info=True)


def _new_result():
    return {"total": 0, "added": 0, "updated": 0, "found": 0, "unchanged": 0, "missing": 0,
            "relocated": 0, "doubts": 0, "no_fingerprint": 0, "missing_folders": 0, "incomplete_folders": 0, "cancelled": False,
            "no_access": False, "linked_entries": 0, "legacy_analysis": 0}


def scan(folder_ids=None, access=ALL, progress=None, cancel=None):
    """Escanea las carpetas del catálogo (todas, o las de `folder_ids`) y devuelve un resumen:

    {total, added, updated, found, unchanged, missing, relocated, doubts, no_fingerprint,
    missing_folders, incomplete_folders, cancelled, no_access, linked_entries, legacy_analysis}

    `relocated`: archivos movidos o renombrados que han recuperado su ficha (no cuentan en `added` ni en
    `missing`). `doubts`: cuántas huellas quedan por decidir (`catalog.relocation_doubts`).
    `linked_entries` y `legacy_analysis`: entradas de tracklist y análisis del JSON que estaban esperando
    la ficha de su ruta (`catalog.link_pending`).

    `cancel` es un threading.Event: se mira entre archivo y archivo. Lanza ScanBusy si ya hay otro.
    """
    result = _new_result()
    if access == NONE:
        result["no_access"] = True
        _log.info("Escaneo sin permiso para leer la música: no se toca nada")
        return result
    if not _busy.acquire(blocking=False):
        raise ScanBusy()
    cancel = cancel or threading.Event()
    keep = (lambda key: key.lower().endswith(".webm")) if access == AUDIO_ONLY else (lambda key: False)
    try:
        missing_before = catalog.missing_ids()
        new_ids = []
        plan = []
        for folder in catalog.folders():
            if folder_ids is not None and folder["id"] not in folder_ids:
                continue
            if cancel.is_set():
                break
            if not os.path.isdir(folder["path"]):
                result["missing_folders"] += 1
                result["missing"] += catalog.mark_folder_missing(folder["id"])
                _log.info("Carpeta no disponible: %s", folder["path"])
                continue
            files, complete = _list_files(folder["path"], cancel)
            plan.append((folder, files, complete))
        if cancel.is_set():
            result["cancelled"] = True
            return result
        result["total"] = sum(len(files) for _f, files, _c in plan)
        _notify(progress, 0, result["total"], None)
        done = 0
        for folder, files, complete in plan:
            done = _scan_folder(folder, files, complete, keep, cancel, progress, done, result, new_ids)
            if result["cancelled"]:
                break
        _relocate(new_ids, missing_before, result)
        linked = catalog.link_pending()
        result["linked_entries"], result["legacy_analysis"] = linked["entries"], linked["analysis"]
        _log.info("Escaneo del catálogo: %s", result)
        return result
    finally:
        _busy.release()


def _relocate(new_ids, missing_before, result):
    """Empareja lo nuevo con lo perdido y corrige las cuentas: un archivo movido no es nuevo ni perdido."""
    pairs = catalog.relocate(new_ids)
    result["relocated"] = len(pairs)
    result["added"] -= len(pairs)
    result["missing"] -= sum(1 for old_id, _new in pairs if old_id not in missing_before)
    result["doubts"] = len(catalog.relocation_doubts())


def _scan_folder(folder, files, complete, keep, cancel, progress, done, result, new_ids):
    index = catalog.scan_index(folder["id"])
    seen, batch = set(), {"new": [], "changed": [], "found": []}

    def flush():
        if any(batch.values()):
            counts = catalog.save_scanned(folder["id"], batch["new"], batch["changed"], batch["found"])
            new_ids.extend(counts.pop("new_ids"))
            for name, value in counts.items():
                result[name] += value
            for items in batch.values():
                items.clear()

    for path in files:
        if cancel.is_set():
            result["cancelled"] = True
            break
        try:
            st = os.stat(path)
        except OSError:
            _log.info("%s desapareció durante el escaneo", path)
            continue
        key = catalog.path_key(path)
        seen.add(key)
        known = index.get(key)
        if known and (known[1], known[2], known[3]) == (st.st_size, st.st_mtime_ns, fp.METHOD_VERSION):
            result["unchanged"] += 1
            if known[4]:
                batch["found"].append(known[0])
        elif known:
            batch["changed"].append((known[0], _record(path, st, result)))
        else:
            batch["new"].append(_record(path, st, result))
        done += 1
        _notify(progress, done, result["total"], path)
        if sum(len(items) for items in batch.values()) >= BATCH:
            flush()
    flush()
    if result["cancelled"]:
        return done
    if complete:
        result["missing"] += catalog.finish_folder_scan(folder["id"], seen, keep)
    else:
        result["incomplete_folders"] += 1
    return done


def link_file(track_id, file):
    """Enlace manual: la ficha «no encontrada» `track_id` pasa a ser el archivo `file`, que el usuario ha
    elegido (vale un archivo convertido, que tiene otra huella). Se leen su huella y sus etiquetas; lo
    escrito a mano en la ficha se conserva. Si el archivo ya tenía ficha, esa se borra.

    Lanza catalog.LinkError (not_found, outside_folders, unknown, not_missing, read_only).
    """
    try:
        st = os.stat(file)
    except OSError:
        raise catalog.LinkError("not_found") from None
    if not os.path.isfile(file):
        raise catalog.LinkError("not_found")
    catalog.attach_record(track_id, _record(file, st, {"no_fingerprint": 0}))


def start(folder_ids=None, access=ALL, progress=None, cancel=None, on_done=None):
    """Lanza `scan` en un hilo. Al terminar llama a `on_done(resumen, error)` (uno de los dos es None)."""
    global _threads

    def run():
        global _threads
        summary, error = None, None
        try:
            try:
                summary = scan(folder_ids, access, progress, cancel)
            except Exception as ex:
                if not isinstance(ex, ScanBusy):
                    _log.warning("Falló el escaneo del catálogo", exc_info=True)
                error = ex
            if on_done is not None:
                try:
                    on_done(summary, error)
                except Exception:
                    _log.warning("Falló el aviso de fin del escaneo", exc_info=True)
        finally:
            with _threads_lock:
                _threads -= 1

    with _threads_lock:
        _threads += 1
    thread = threading.Thread(target=run, daemon=True, name="library-scan")
    thread.start()
    return thread
