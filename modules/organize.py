"""
Ordenar la música por géneros: agrupar las fichas y mover los archivos a carpetas (ADR 0031). Sin Flet: la
pantalla está en `genre_view.py`.

Es lo único que **mueve** archivos del usuario, y solo cuando confirma la vista previa:

    plan = preview(folder_ids, subfolders=False)   # qué va a dónde; no toca nada
    result = apply(plan["moves"])                  # mueve; un fallo no para los demás
    result = undo()                                # devuelve a su sitio lo último que se ordenó

- **Dónde van:** a `<carpeta de la Biblioteca>/<Género>/`, siempre dentro de la misma carpeta añadida. Nunca cambian
  de disco: es un cambio de nombre, no una copia. Nunca se sobrescribe: si el nombre está cogido, «nombre (2).ext».
- **Subcarpetas:** lo que está en una subcarpeta se queda, salvo que se pida; entonces conserva su subcarpeta dentro
  de la del género. Si la primera subcarpeta es la de un género, se cambia por la del género actual.
- **Lo que nunca se mueve** (`kept` dice por qué): sin género, lo de ArtistOS (`Proyectos/`, sus datos, el programa),
  lo que usa un tema de ControlRoom, las copias de Gig Sync y las subcarpetas con proyectos de un DAW.
- **Ficha y tracklists:** cada archivo se mueve y acto seguido su ficha pasa a la ruta nueva (`catalog.move_track`)
  con el mismo id. Si eso falla, el archivo vuelve a su sitio.
- **Deshacer:** lo que se va a mover se apunta **antes** de empezar (`catalog.organize_log`). Si la app se cierra a
  medias, `recover()` pone al día el catálogo y lo ya movido se puede deshacer igual.
"""
import collections
import os
import re
import threading
import time

from modules import applog
from modules import catalog
from modules import data_store as ds
from modules import library_scan
from modules.library_list import normalize
from modules.usb_copy import REGISTRY_NAME

_log = applog.get_logger("organize")

BATCHES_KEPT = 10                  # cuántas veces seguidas se puede deshacer
LOCKED_RETRIES = 6                 # Windows no mueve un archivo abierto; al parar el reproductor tarda un poco
LOCKED_WAIT = 0.3
LOCKED_ERROR = 32                  # ERROR_SHARING_VIOLATION
DAW_EXTS = (".als", ".flp", ".ptx", ".cpr", ".rpp", ".logicx", ".song", ".reason", ".aup3", ".bwproject")
# Por qué se queda un archivo donde está.
NO_GENRE, IN_PLACE, SUBFOLDER, APP, IN_USE, USB, DAW, MISSING = (
    "no_genre", "in_place", "subfolder", "app", "in_use", "usb", "daw", "missing")

_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}

_state = {"changes": 0}            # sube al acabar de mover: quien tenga rutas en memoria sabe que debe releerlas
_state_lock = threading.Lock()


def changes():
    return _state["changes"]


# ------------------------------------------------------------------ géneros

def genre_key(genre):
    """Con lo que se comparan dos géneros: «Hip  Hop», «hip hop» y «HIP HOP» son el mismo."""
    return " ".join(normalize(genre).split())


def groups(tracks):
    """(géneros, sin_género): [{key, name, tracks}] por nombre, y las fichas que no tienen. El nombre de cada uno
    es la forma más usada."""
    found, names, without = {}, {}, []
    for t in tracks:
        key = genre_key(t.get("genre"))
        if not key:
            without.append(t)
            continue
        found.setdefault(key, []).append(t)
        names.setdefault(key, collections.Counter())[" ".join(t["genre"].split())] += 1
    out = [{"key": k, "name": min(names[k].items(), key=lambda kv: (-kv[1], kv[0]))[0], "tracks": ts}
           for k, ts in found.items()]
    return sorted(out, key=lambda g: g["key"]), without


def folder_name(genre):
    """El nombre de carpeta de un género, válido en Windows: «Hip Hop/Rap» → «Hip Hop-Rap»."""
    name = re.sub(r'[\\/|]+', "-", genre or "")
    name = " ".join(re.sub(r'[:*?"<>\x00-\x1f]', " ", name).split())[:60].strip(" .-")
    if not name:
        return ""
    return name + "_" if name.split(".")[0].lower() in _RESERVED else name


# ------------------------------------------------------------------ vista previa

def _project_files():
    """Los `path_key` de los audios que usan los temas de ControlRoom."""
    out = set()
    for proj in ds.get_data().get("projects") or ():
        if not isinstance(proj, dict):
            continue
        for box in [proj] + [s for s in proj.get("subfolders") or () if isinstance(s, dict)]:
            for song in box.get("tracks") or ():
                for name in ("beat_path", "mix_path"):
                    path = ds.expected_path(song.get(name)) if isinstance(song, dict) else ""
                    if path:
                        out.add(catalog.path_key(path))
    return out


class _Disk:
    """Lo que hace falta saber de las carpetas, leyendo cada una una sola vez."""

    def __init__(self):
        self._names = {}

    def names(self, folder):
        if folder not in self._names:
            try:
                self._names[folder] = os.listdir(folder)
            except OSError:
                self._names[folder] = []
        return self._names[folder]

    def has_daw_project(self, folder):
        return any(n.lower().endswith(DAW_EXTS) for n in self.names(folder))

    def has_usb_registry(self, folder):
        return REGISTRY_NAME in self.names(folder)

    def existing(self, root, name):
        """La subcarpeta de `root` que ya se llama como el género aunque cambien mayúsculas o tildes, o `name`."""
        for found in self.names(root):
            if genre_key(found) == genre_key(name) and os.path.isdir(os.path.join(root, found)):
                return found
        return name


def _free_name(dest, taken):
    """`dest`, o «nombre (2).ext» si ya hay un archivo, una ficha u otro movimiento con ese nombre."""
    stem, ext = os.path.splitext(dest)
    n, out = 1, dest
    while catalog.path_key(out) in taken or os.path.lexists(out):
        n += 1
        out = f"{stem} ({n}){ext}"
    return out


def preview(folder_ids=None, subfolders=False):
    """Qué se movería, sin tocar nada: {moves: [{track_id, title, genre, root, src, dst}], kept: {motivo: cuántas}}.

    `folder_ids`: las carpetas de la Biblioteca que se ordenan (None = todas). `subfolders`: también lo que ya está
    en una subcarpeta.
    """
    every = catalog.tracks()
    named, _without = groups(every)
    names = {g["key"]: folder_name(g["name"]) for g in named}
    genre_dirs = {genre_key(n) for n in names.values() if n}
    genre_dirs |= {genre_key(d) for batch in catalog.organize_log() for d in batch.get("genres", ())}
    roots = {f["id"]: f["path"] for f in catalog.folders()}
    own = [ds.MUSIC_DIR, *ds.EXTRA_MUSIC_DIRS, ds.APP_DIR, ds.BASE_DIR]
    in_use, disk = _project_files(), _Disk()
    taken = {catalog.path_key(t["path"]) for t in every}
    moves, kept = [], collections.Counter()
    for t in every:
        if folder_ids is not None and t["folder_id"] not in folder_ids:
            continue
        src, root = t["path"], roots[t["folder_id"]]
        reason, dst = _destination(t, src, root, names, genre_dirs, own, in_use, disk, subfolders)
        if reason:
            kept[reason] += 1
            continue
        dst = _free_name(dst, taken)
        taken.add(catalog.path_key(dst))
        moves.append({"track_id": t["id"], "title": t["title"] or os.path.basename(src), "root": root,
                      "genre": names[genre_key(t["genre"])], "src": src, "dst": dst})
    moves.sort(key=lambda m: (genre_key(m["genre"]), normalize(m["title"])))
    return {"moves": moves, "kept": dict(kept)}


def _destination(t, src, root, names, genre_dirs, own, in_use, disk, subfolders):
    """(motivo para quedarse, None) o (None, ruta nueva) de una ficha."""
    if t["missing"] or not os.path.isfile(src):
        return MISSING, None
    name = names.get(genre_key(t["genre"]))
    if not name:
        return NO_GENRE, None
    if any(ds.is_inside(src, folder) for folder in own):
        return APP, None
    if catalog.path_key(src) in in_use:
        return IN_USE, None
    parts = os.path.relpath(os.path.dirname(src), root).replace("\\", "/").split("/")
    parts = [] if parts == ["."] else parts
    chain = [os.path.join(root, *parts[:i]) for i in range(len(parts) + 1)]
    if any(disk.has_usb_registry(folder) for folder in chain):
        return USB, None
    if any(disk.has_daw_project(folder) for folder in chain[1:]):     # suelto en la raíz no dice de quién es cada audio
        return DAW, None
    if not parts and genre_key(os.path.basename(root.rstrip("\\/"))) == genre_key(name):
        return IN_PLACE, None                 # la carpeta añadida ya es la de ese género
    if parts and genre_key(parts[0]) == genre_key(name):
        return IN_PLACE, None
    if parts and genre_key(parts[0]) in genre_dirs:
        parts = parts[1:]                     # estaba ordenada y le han cambiado el género
    elif parts and not subfolders:
        return SUBFOLDER, None
    return None, os.path.join(root, disk.existing(root, name), *parts, os.path.basename(src))


# ------------------------------------------------------------------ mover

def _rename(src, dst):
    """Cambia el archivo de sitio, sin sobrescribir nunca. Espera un poco si otro programa lo tiene abierto."""
    for attempt in range(LOCKED_RETRIES):
        if os.path.lexists(dst):              # en Linux y macOS, `rename` sustituiría el archivo sin avisar
            raise FileExistsError(dst)
        try:
            os.rename(src, dst)
            return
        except PermissionError as ex:
            if getattr(ex, "winerror", None) != LOCKED_ERROR or attempt == LOCKED_RETRIES - 1:
                raise                         # sin permiso de verdad: esperar no lo arregla
            time.sleep(LOCKED_WAIT)


def _make_dirs(folder):
    """Crea `folder` y devuelve las carpetas que no existían, de fuera adentro."""
    new, current = [], folder
    while current and not os.path.isdir(current):
        new.append(current)
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    os.makedirs(folder, exist_ok=True)
    return new[::-1]


def _remove_empty(folders):
    """Borra las carpetas vacías de la lista (`rmdir` no borra una que tenga algo)."""
    for folder in sorted(set(folders), key=len, reverse=True):
        try:
            os.rmdir(folder)
        except OSError:
            _log.debug("La carpeta %s se queda", folder, exc_info=True)


def _move_one(track_id, src, dst):
    """Mueve un archivo y su ficha, o ninguno de los dos."""
    _rename(src, dst)
    try:
        catalog.move_track(track_id, dst)
    except BaseException:
        _rename(dst, src)
        raise


def _notify(progress, done, total, path):
    if progress is None:
        return
    try:
        progress(done, total, path)
    except Exception:
        _log.warning("Falló el aviso de progreso al ordenar", exc_info=True)


def _finished():
    with _state_lock:
        _state["changes"] += 1


def apply(moves, progress=None, cancel=None):
    """Mueve los archivos de la vista previa. Un fallo en uno no para los demás.

    `progress(hechos, total, ruta)`; `cancel`: un threading.Event que se mira entre archivos. Devuelve
    {moved: [(ruta antes, ruta ahora)], failed: [(ruta, error)], cancelled}. Lanza `library_scan.ScanBusy` si hay un
    escaneo en marcha y catalog.FolderError si el catálogo no se puede escribir; entonces no se ha movido nada.
    """
    result = {"moved": [], "failed": [], "cancelled": False}
    if not moves:
        return result
    with library_scan.exclusive():
        log = catalog.organize_log()
        batch = {"at": catalog._now(), "pending": True, "dirs": [], "genres": sorted({m["genre"] for m in moves}),
                 "moves": [[m["track_id"], m["src"], m["dst"]] for m in moves]}
        catalog.save_organize_log(log + [batch])          # antes de mover nada: así siempre se puede deshacer
        done = []
        try:
            for i, move in enumerate(moves, 1):
                if cancel is not None and cancel.is_set():
                    result["cancelled"] = True
                    break
                src, dst = move["src"], move["dst"]
                try:
                    track = catalog.get_track(move["track_id"])
                    if track is None or catalog.path_key(track["path"]) != catalog.path_key(src):
                        raise FileNotFoundError(src)      # ha cambiado desde la vista previa
                    batch["dirs"] += _make_dirs(os.path.dirname(dst))
                    _move_one(move["track_id"], src, dst)
                    done.append([move["track_id"], src, dst])
                    result["moved"].append((src, dst))
                except Exception as ex:
                    _log.warning("No se pudo mover %s a %s", src, dst, exc_info=True)
                    result["failed"].append((src, str(ex)))
                _notify(progress, i, len(moves), src)
        finally:
            _remove_empty(batch["dirs"])                  # las de los que han fallado
            batch.update(pending=False, moves=done)
            catalog.save_organize_log((log + [batch] if done else log)[-BATCHES_KEPT:])
            _finished()
    _log.info("Ordenar por géneros: %s movidos, %s con error", len(result["moved"]), len(result["failed"]))
    return result


# ------------------------------------------------------------------ deshacer

def last_batch():
    """{at, count} de lo último que se ordenó y se puede deshacer, o None."""
    log = catalog.organize_log()
    return {"at": log[-1]["at"], "count": len(log[-1]["moves"])} if log else None


def undo(progress=None):
    """Devuelve a su sitio lo último que se ordenó. Devuelve {moved, failed, gone}.

    `gone`: los que ya no están donde los dejó ArtistOS (los movió o borró el usuario). Los que fallan se quedan
    apuntados para volver a intentarlo. Nunca sobrescribe: si en el sitio de antes hay otro archivo, falla.
    """
    result = {"moved": [], "failed": [], "gone": 0}
    with library_scan.exclusive():
        log = catalog.organize_log()
        if not log:
            return result
        batch, left = log[-1], []
        try:
            for i, (track_id, src, dst) in enumerate(batch["moves"], 1):
                if not os.path.isfile(dst):
                    result["gone"] += 1
                else:
                    try:
                        os.makedirs(os.path.dirname(src), exist_ok=True)
                        _move_one(track_id, dst, src)
                        result["moved"].append((dst, src))
                    except Exception as ex:
                        _log.warning("No se pudo devolver %s a %s", dst, src, exc_info=True)
                        result["failed"].append((dst, str(ex)))
                        left.append([track_id, src, dst])
                _notify(progress, i, len(batch["moves"]), dst)
        finally:
            handled = len(result["moved"]) + result["gone"] + len(left)
            left += batch["moves"][handled:]              # solo si algo lo cortó a medias
            _remove_empty(batch.get("dirs", ()))
            catalog.save_organize_log(log[:-1] + ([dict(batch, moves=left)] if left else []))
            _finished()
    _log.info("Orden deshecho: %s devueltos, %s con error", len(result["moved"]), len(result["failed"]))
    return result


def recover():
    """Si la app se cerró mientras movía, pone al día el catálogo con lo que llegó a moverse. Devuelve cuántas
    fichas ha corregido. No mueve nada."""
    if catalog.is_read_only() or not any(b.get("pending") for b in catalog.organize_log()):
        return 0
    fixed = 0
    try:
        with library_scan.exclusive():
            log = catalog.organize_log()
            for batch in log:
                if not batch.get("pending"):
                    continue
                done = [m for m in batch["moves"] if os.path.isfile(m[2]) and not os.path.lexists(m[1])]
                for track_id, src, dst in done:
                    track = catalog.get_track(track_id)
                    if track and catalog.path_key(track["path"]) == catalog.path_key(src):
                        catalog.move_track(track_id, dst)
                        fixed += 1
                batch.update(pending=False, moves=done)
            catalog.save_organize_log([b for b in log if b["moves"]])
    except library_scan.ScanBusy:
        return 0                                          # se está moviendo ahora mismo, en otra vista
    if fixed:
        _log.warning("Se cerró la app mientras ordenaba: %s fichas puestas al día", fixed)
    return fixed
