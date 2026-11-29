"""
Listas de Serato (.crate): escribirlas sin perder las que ya hubiera (ADR 0021).
Solo disco: ni interfaz ni textos.

Un .crate no lleva música, solo rutas relativas a la raíz de SU disco. Por eso una lista
con canciones de varios discos se guarda en partes: una por disco, con el mismo nombre,
en la carpeta _Serato_ de cada uno (así lo hace Serato). El disco principal, el de la
carpeta Música del usuario, usa Música/_Serato_; los demás, la raíz del disco.

    plan = plan_export(rutas, nombre, main_subcrates_dir(), drives=connected_drives())
    ... preguntar si plan.to_replace o plan.others ...
    copias = write(plan)
"""
import ntpath
import os
import re
import struct
import time
from dataclasses import dataclass, field

from modules import applog

_log = applog.get_logger("serato")

# Aquí se guardan las listas reemplazadas: dentro de _Serato_, pero fuera de Subcrates,
# para que no aparezcan como listas.
BACKUPS_DIR = "ArtistOS-copias"
_TMP_SUFFIX = ".artistos-tmp"
_VERSION = "1.0/Serato ScratchLive Crate"


# ----------------------------------------------------------------- formato
def _chunk(tag, payload):
    return tag.encode("ascii") + struct.pack(">I", len(payload)) + payload


def _chunks(data):
    pos = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("lista de Serato incompleta")
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        if pos + 8 + size > len(data):
            raise ValueError("lista de Serato incompleta")
        yield data[pos:pos + 4], data[pos + 8:pos + 8 + size]
        pos += 8 + size


def crate_path(path):
    """Serato guarda la ruta relativa a la raíz del disco, sin letra de unidad y con '/'."""
    p = path.replace("\\", "/")
    if not re.match(r"^[A-Za-z]:/", p):  # ruta no-Windows: normalizar a absoluta
        p = os.path.abspath(path).replace("\\", "/")
    p = re.sub(r"^[A-Za-z]:", "", p)
    return p.lstrip("/")


def crate_bytes(paths):
    data = _chunk("vrsn", _VERSION.encode("utf-16-be"))
    for p in paths:
        data += _chunk("otrk", _chunk("ptrk", crate_path(p).encode("utf-16-be")))
    return data


def read_paths(data):
    """Las rutas de un .crate, en orden. ValueError si no se puede leer como tal."""
    chunks = list(_chunks(data))
    if not chunks or chunks[0][0] != b"vrsn":
        raise ValueError("no es una lista de Serato")
    return [body.decode("utf-16-be")
            for tag, track in chunks if tag == b"otrk"
            for field_tag, body in _chunks(track) if field_tag == b"ptrk"]


def write_file(paths, dest):
    """Un único .crate donde se pida (el usuario ya ha elegido el archivo)."""
    with open(dest, "wb") as f:
        f.write(crate_bytes(paths))
    return len(paths)


# ----------------------------------------------------------------- discos
def main_subcrates_dir():
    """Carpeta Subcrates de Serato en el disco principal (o '' si no existe)."""
    cand = os.path.join(os.path.expanduser("~"), "Music", "_Serato_", "Subcrates")
    return cand if os.path.isdir(cand) else ""


def drive_of(path):
    """«D:» para una ruta de Windows, "" si no tiene letra y None si es de red."""
    drive = ntpath.splitdrive(path)[0]
    if drive.startswith(("\\\\", "//")):
        return None
    return drive.upper()


def connected_drives():
    listdrives = getattr(os, "listdrives", None)       # solo existe en Windows (Python 3.12+)
    try:
        return [drive_of(d) for d in listdrives()] if listdrives else []
    except OSError:
        _log.warning("No se han podido listar los discos", exc_info=True)
        return []


def _drive_root(drive):
    return drive + os.sep


# ----------------------------------------------------------------- plan
@dataclass
class Part:
    drive: str          # «D:»; "" fuera de Windows
    dest: str           # el .crate que corresponde a este disco
    paths: list
    exists: bool = False
    same: bool = False  # ya existe con las mismas canciones y en el mismo orden


@dataclass
class Plan:
    name: str
    parts: list = field(default_factory=list)
    network: list = field(default_factory=list)   # canciones de red: se quedan fuera
    others: list = field(default_factory=list)    # (disco, archivo): partes que no se tocan

    @property
    def to_write(self):
        return [p for p in self.parts if not p.same]

    @property
    def to_replace(self):
        return [p for p in self.parts if p.exists and not p.same]


def _same_tracks(dest, paths):
    # Serato añade columnas y orden de pantalla al reescribir: se comparan solo las canciones.
    try:
        with open(dest, "rb") as f:
            return read_paths(f.read()) == [crate_path(p) for p in paths]
    except (OSError, ValueError):
        _log.warning("No se ha podido leer %s", dest, exc_info=True)
        return False


def plan_export(paths, name, main_dir, main_drive=None, drives=(), root=_drive_root):
    """Qué hay que escribir y qué hay ya. No escribe nada. `name` es un nombre de archivo válido."""
    if main_drive is None:
        main_drive = drive_of(main_dir) or ""

    def dest_for(drive):
        folder = main_dir if drive in ("", main_drive) else os.path.join(root(drive), "_Serato_", "Subcrates")
        return os.path.join(folder, f"{name}.crate")

    plan = Plan(name)
    by_drive = {}
    for path in paths:
        drive = drive_of(path)
        if drive is None:
            plan.network.append(path)
        else:
            by_drive.setdefault(drive or main_drive, []).append(path)
    for drive, tracks in by_drive.items():
        part = Part(drive, dest_for(drive), tracks, exists=os.path.isfile(dest_for(drive)))
        part.same = part.exists and _same_tracks(part.dest, tracks)
        plan.parts.append(part)
    # Serato junta las partes del mismo nombre: hay que avisar de las que sigan en otros discos.
    for drive in dict.fromkeys([main_drive, *drives]):
        if drive is not None and drive not in by_drive and os.path.isfile(dest_for(drive)):
            plan.others.append((drive, dest_for(drive)))
    return plan


# ----------------------------------------------------------------- escritura
def _backup(dest, stamp):
    """Copia `dest` a _Serato_/ArtistOS-copias sin pisar otra copia. Devuelve dónde queda."""
    with open(dest, "rb") as f:
        old = f.read()
    folder = os.path.join(os.path.dirname(os.path.dirname(dest)), BACKUPS_DIR)
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(dest))[0]
    number = 1
    while True:
        suffix = "" if number == 1 else f"-{number}"
        copy = os.path.join(folder, f"{base}-{stamp}{suffix}.crate")
        try:
            with open(copy, "xb") as f:
                f.write(old)
            return copy
        except FileExistsError:
            number += 1


def write(plan, now=None):
    """Escribe las partes que cambian y devuelve las copias de las que había.

    Primero se hacen todas las copias: si una falla, no se reemplaza nada. Se vuelve a mirar
    el disco, así que también se copia una lista aparecida después de hacer el plan.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S", now or time.localtime())
    pending = [p for p in plan.parts if not (os.path.isfile(p.dest) and _same_tracks(p.dest, p.paths))]
    backups = [_backup(p.dest, stamp) for p in pending if os.path.isfile(p.dest)]
    for part in pending:
        os.makedirs(os.path.dirname(part.dest), exist_ok=True)
        tmp = part.dest + _TMP_SUFFIX
        try:
            with open(tmp, "wb") as f:
                f.write(crate_bytes(part.paths))
            os.replace(tmp, part.dest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return backups
