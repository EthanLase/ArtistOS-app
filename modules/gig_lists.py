"""
Las listas que Gig Sync deja en el destino: un .crate para Serato y un M3U8 para otros
programas (ADR 0022). Solo disco: ni interfaz ni textos.

- El .crate va en _Serato_/Subcrates de la raíz del disco, con el prefijo «ArtistOS - » para
  que Serato no lo junte con una lista del mismo nombre. El M3U8 va en ArtistOS-listas, dentro
  del destino, con rutas relativas.
- Solo se actualiza una lista que escribió ArtistOS para la misma tracklist y que sigue igual.
  En cualquier otro caso se crea «nombre (2)». Antes de actualizar un .crate se copia.
- Lo escrito se apunta en ArtistOS-listas/registro.json: de cada lista, su nombre, la
  tracklist y una huella. En Serato la huella es de sus canciones y su orden, porque Serato
  añade columnas al reescribirla; en el M3U8, del archivo entero. Sin registro no se pisa nada.

Uso: `disk_root` dice si en un destino se pueden dejar listas y `write` las deja.
"""
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field

from modules import applog
from modules import serato
from modules import tracklists as tl

_log = applog.get_logger("gig_lists")

LISTS_DIR = "ArtistOS-listas"
RECORD_NAME = "registro.json"
CRATE_PREFIX = "ArtistOS - "
_RECORD_FORMAT = "artistos-listas"
_RECORD_VERSION = 1
_MAX_RECORD = 2 * 1024 * 1024
_TMP_SUFFIX = ".artistos-tmp"

# Clases de lista
SERATO = "serato"
M3U8 = "m3u8"

# Qué ha pasado con cada una
NEW = "new"
UPDATED = "updated"
UNCHANGED = "unchanged"
FAILED = "failed"

# Por qué en un destino no se pueden dejar listas
NOT_WINDOWS = "not_windows"          # sin letra de unidad: no se sabe dónde las buscaría Serato
NETWORK = "network"
SYSTEM_DISK = "system_disk"


@dataclass
class ListResult:
    kind: str
    status: str
    name: str = ""              # sin extensión
    renamed: bool = False       # nueva con un número: el nombre sin él estaba ocupado
    error: str = ""


@dataclass
class Outcome:
    lists: list = field(default_factory=list)
    record_saved: bool = True


# ----------------------------------------------------------------- dónde se pueden dejar
def _system_drives():
    return {serato.drive_of(os.path.expanduser("~")), os.environ.get("SystemDrive", "").upper()} - {"", None}


def disk_root(dest, system_drives=None):
    """(raíz del disco, "") si en «dest» se pueden dejar listas; si no, ("", motivo).

    Una carpeta de red con letra asignada no se distingue de un disco.
    """
    drive = serato.drive_of(dest)
    if drive is None:
        return "", NETWORK
    if not drive:
        return "", NOT_WINDOWS
    if drive in (_system_drives() if system_drives is None else system_drives):
        return "", SYSTEM_DISK
    return drive + os.sep, ""


# ----------------------------------------------------------------- registro de lo escrito
def _valid_entry(entry):
    return (isinstance(entry, dict) and entry.get("kind") in (SERATO, M3U8)
            and all(isinstance(entry.get(k), str) for k in ("file", "list_id", "print")))


def _load_record(folder):
    """(entradas, se puede escribir). El registro viene del destino: se valida."""
    path = os.path.join(folder, RECORD_NAME)
    try:
        if os.path.getsize(path) > _MAX_RECORD:
            raise ValueError("registro demasiado grande")
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return [], True
    except OSError:
        # No se ha podido leer, pero puede estar bien: no se pisa.
        _log.warning("No se pudo leer el registro de listas", exc_info=True)
        return [], False
    except (ValueError, RecursionError):
        _log.warning("El registro de listas está dañado: se empieza uno nuevo", exc_info=True)
        return [], True
    if not isinstance(raw, dict) or raw.get("format") != _RECORD_FORMAT:
        _log.warning("El registro de listas no se reconoce: se empieza uno nuevo")
        return [], True
    version = raw.get("version")
    if version != _RECORD_VERSION:
        _log.warning("Registro de listas de otra versión (%r)", version)
        return [], not (type(version) is int and version > _RECORD_VERSION)
    entries = raw.get("lists")
    return [e for e in entries if _valid_entry(e)] if isinstance(entries, list) else [], True


def _remember(entries, kind, name, list_id, fingerprint):
    entries[:] = [e for e in entries if (e["kind"], e["file"].casefold()) != (kind, name.casefold())]
    entries.append({"kind": kind, "file": name, "list_id": list_id, "print": fingerprint})


def _save_record(folder, entries, writable):
    if not writable:
        return False
    data = json.dumps({"format": _RECORD_FORMAT, "version": _RECORD_VERSION, "lists": entries}, indent=1)
    try:
        _write_atomic(os.path.join(folder, RECORD_NAME), data.encode("utf-8"), replace=True)
    except (OSError, ValueError):
        _log.warning("No se pudo guardar el registro de listas", exc_info=True)
        return False
    return True


# ----------------------------------------------------------------- archivos
def _fingerprint(kind, data):
    """ValueError si «data» no es una lista de esa clase."""
    if kind == SERATO:
        data = "\0".join(serato.read_paths(data)).encode("utf-16-be", "surrogatepass")
    return hashlib.sha256(data).hexdigest()


def _fingerprint_of_file(kind, path):
    try:
        with open(path, "rb") as f:
            return _fingerprint(kind, f.read())
    except (OSError, ValueError):
        _log.warning("No se pudo leer una lista del destino", exc_info=True)
        return None


def _write_atomic(path, data, replace):
    """Se escribe aparte y se renombra. Con replace=False no pisa un archivo que haya aparecido."""
    tmp = path + _TMP_SUFFIX
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if not replace and os.path.exists(path):
            raise FileExistsError(f"Ya existe: {path}")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _place(kind, folder, base, ext, wanted, list_id, entries):
    """(estado, nombre de archivo) que le toca a una lista cuya huella será «wanted»."""
    listing = {n.casefold(): n for n in os.listdir(folder)} if os.path.isdir(folder) else {}
    pattern = re.compile(re.escape(base.casefold()) + r"(?: \((\d+)\))?" + re.escape(ext))
    family = []
    for folded, actual in listing.items():
        match = pattern.fullmatch(folded)
        if match:
            family.append((int(match.group(1) or 0), actual))
    ours = ""
    for _number, name in sorted(family):
        current = _fingerprint_of_file(kind, os.path.join(folder, name))
        if current == wanted:
            return UNCHANGED, name                     # ya hay una con justo esto: no se toca
        owned = any(e["kind"] == kind and e["file"].casefold() == name.casefold()
                    and e["list_id"] == list_id and e["print"] == current for e in entries)
        if owned and not ours:
            ours = name
    if ours:
        return UPDATED, ours
    name, number = base + ext, 2
    while name.casefold() in listing:
        name, number = f"{base} ({number}){ext}", number + 1
    return NEW, name


def write(dest, root, list_id, name, tracks, now=None):
    """Deja las dos listas. Un fallo en una no impide la otra.

    `root`: la raíz del disco de `dest` (ver `disk_root`). `tracks`: diccionarios con "path" (la
    copia, dentro de `dest`) y sus datos, en el orden de la tracklist. `name` es un nombre de
    archivo válido y `list_id` identifica la tracklist.
    """
    lists_dir = os.path.join(dest, LISTS_DIR)
    stamp = time.strftime("%Y%m%d-%H%M%S", now or time.localtime())
    entries, writable = _load_record(lists_dir)
    outcome = Outcome()
    for kind in (SERATO, M3U8):
        try:
            if not os.path.isdir(dest):                # no hay que volver a crear lo que ha desaparecido
                raise FileNotFoundError(f"No está disponible: {dest}")
            if kind == SERATO:
                folder, base, ext = os.path.join(root, "_Serato_", "Subcrates"), CRATE_PREFIX + name, ".crate"
                data = serato.crate_bytes([t["path"] for t in tracks])
            else:
                folder, base, ext = lists_dir, name, ".m3u8"
                relative = [os.path.relpath(t["path"], lists_dir).replace(os.sep, "/") for t in tracks]
                data = tl.m3u8_text(tracks, relative).encode("utf-8")
            wanted = _fingerprint(kind, data)
            status, file_name = _place(kind, folder, base, ext, wanted, list_id, entries)
            result = ListResult(kind, status, os.path.splitext(file_name)[0],
                                renamed=status == NEW and file_name != base + ext)
            if status != UNCHANGED:
                target = os.path.join(folder, file_name)
                if status == UPDATED and kind == SERATO:
                    serato.backup(target, stamp)       # Serato puede haberle añadido columnas
                os.makedirs(folder, exist_ok=True)
                _write_atomic(target, data, replace=status == UPDATED)
                _remember(entries, kind, file_name, list_id, wanted)
                try:
                    os.makedirs(lists_dir, exist_ok=True)
                except OSError:
                    _log.warning("No se pudo crear la carpeta de listas", exc_info=True)
                # Tras cada lista: un corte no la deja sin apuntar.
                outcome.record_saved = _save_record(lists_dir, entries, writable) and outcome.record_saved
            outcome.lists.append(result)
        except (OSError, ValueError) as ex:
            _log.warning("No se pudo guardar una lista en el destino", exc_info=True)
            outcome.lists.append(ListResult(kind, FAILED, error=str(ex)))
    return outcome
