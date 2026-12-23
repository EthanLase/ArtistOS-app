"""Archivos de audio de los proyectos para la sincronización (ADR 0010, tarea 8). Solo disco: sin red ni interfaz.

Solo se sincronizan los campos `beat_path` (el beat) y `mix_path` (la mezcla) de cada tema, con su ruta relativa a la
carpeta de proyectos (`ds.MUSIC_DIR`), que es igual en el PC y en el móvil. Reglas, todas pensadas para que el
otro dispositivo no pueda escribir donde no debe ni estropear lo que ya hay:

- Solo rutas **relativas y limpias** (sin `..`, sin unidad ni barra inicial, sin nombres que Windows prohíbe)
  y solo extensiones de **audio**; cualquier otra cosa se rechaza.
- Nunca se pisa un archivo que ya existe: si tiene otro contenido, se avisa (conflicto) y no se toca.
- Una copia se escribe a un archivo temporal, se comprueba el tamaño y el hash SHA-256 y solo entonces se
  renombra: una copia cortada, dañada o cancelada no deja ningún archivo a medias.
"""
import errno
import hashlib
import os
import secrets
import shutil
from dataclasses import dataclass, field

from modules import data_store as ds

AUDIO_EXT = (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".aif", ".aiff", ".wma")
AUDIO_KEYS = ("beat_path", "mix_path")      # los campos de un tema cuyo audio viaja
MAX_FILE = 1024 ** 3                      # 1 GiB por archivo
CHUNK = 256 * 1024
MIN_FREE = 64 * 1024 * 1024               # colchón que debe quedar libre tras copiar
_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class Cancelled(Exception):
    """El usuario canceló la copia."""


# ----------------------------------------------------------------- rutas seguras
def clean_rel(rel):
    """Devuelve la ruta relativa normalizada («Álbum/Tema/beat.mp3») o lanza ValueError si no es segura."""
    if not isinstance(rel, str) or not rel or len(rel) > 300:
        raise ValueError("Ruta no válida")
    text = rel.replace("\\", "/")
    if text.startswith("/") or text[1:2] == ":" or any(ord(c) < 32 for c in text):
        raise ValueError("La ruta debe ser relativa a la carpeta de proyectos")
    parts = text.split("/")
    for part in parts:
        if (part in ("", ".", "..") or len(part) > 120 or part != part.strip() or part.endswith(".")
                or any(c in part for c in '<>:"|?*') or part.split(".")[0].lower() in _WIN_RESERVED):
            raise ValueError(f"Nombre no válido en la ruta: {part!r}")
    if not parts[-1].lower().endswith(AUDIO_EXT):
        raise ValueError("Solo se sincronizan archivos de audio")
    return "/".join(parts)


def full_path(root, rel):
    """(ruta limpia, ruta completa en `root`). ValueError si no es segura o acaba fuera de `root`."""
    rel = clean_rel(rel)
    base = os.path.realpath(root)
    path = os.path.realpath(os.path.join(base, *rel.split("/")))   # realpath: un enlace no puede sacarla de `root`
    if path == base or not ds.is_inside(path, base):
        raise ValueError("La ruta sale de la carpeta de proyectos")
    return rel, path


def referenced(data):
    """([rutas relativas de los beats y mezclas de los temas, sin repetir y en orden], cuántos se saltan por no ser válidos).

    `data` son los datos compartidos (ds.shared_data()). Una ruta absoluta heredada o con una extensión que no
    es de audio se cuenta como saltada: no se puede copiar con seguridad.
    """
    rels, skipped = [], 0
    projects = data.get("projects") if isinstance(data, dict) else None
    for proj in projects if isinstance(projects, list) else []:
        if not isinstance(proj, dict):
            continue
        tracks = list(proj.get("tracks") or [])
        for sub in proj.get("subfolders") or []:
            tracks += list(sub.get("tracks") or []) if isinstance(sub, dict) else []
        for path in (trk.get(key) for trk in tracks if isinstance(trk, dict) for key in AUDIO_KEYS):
            if not path:
                continue
            try:
                rel = clean_rel(path)
            except ValueError:
                skipped += 1
                continue
            if rel not in rels:
                rels.append(rel)
    return rels, skipped


# ----------------------------------------------------------------- comparación
@dataclass
class FilesPlan:
    """Qué hay que copiar. `pull`/`push`: [(ruta, tamaño, sha256)] a traer del otro lado / a mandarle."""
    pull: list = field(default_factory=list)
    push: list = field(default_factory=list)
    same: int = 0
    conflicts: list = field(default_factory=list)     # en los dos lados con contenido distinto: no se toca
    missing: list = field(default_factory=list)       # en ninguno de los dos
    skipped: int = 0                                  # no válidos (ruta absoluta, no es audio…)

    @property
    def pull_bytes(self):
        return sum(size for _rel, size, _sha in self.pull)

    @property
    def push_bytes(self):
        return sum(size for _rel, size, _sha in self.push)

    @property
    def pending(self):
        return bool(self.pull or self.push)


def make_plan(rels, local, remote, skipped=0):
    """Compara lo que hay en cada lado. `local` y `remote`: {ruta: {"size", "sha256"} o None si no está}."""
    plan = FilesPlan(skipped=skipped)
    for rel in rels:
        mine, theirs = local.get(rel), remote.get(rel)
        theirs = theirs if isinstance(theirs, dict) and "sha256" in theirs and "size" in theirs else None
        if mine and theirs:
            if mine["sha256"] == theirs["sha256"] and mine["size"] == theirs["size"]:
                plan.same += 1
            else:
                plan.conflicts.append(rel)
        elif mine:
            plan.push.append((rel, mine["size"], mine["sha256"]))
        elif theirs:
            plan.pull.append((rel, theirs["size"], theirs["sha256"]))
        else:
            plan.missing.append(rel)
    return plan


# ----------------------------------------------------------------- el disco de un dispositivo
class DiskFiles:
    """Los archivos de audio de un dispositivo, bajo `root` (una ruta o una función que la da)."""

    def __init__(self, root):
        self._root = root
        self._hashes = {}                    # (ruta, tamaño, fecha) -> sha256: no se vuelve a leer lo que no cambia

    def root(self):
        return self._root() if callable(self._root) else self._root

    def describe(self, rel):
        """{"size", "sha256"} del archivo, o None si no existe. ValueError si la ruta no es segura o es enorme."""
        rel, path = full_path(self.root(), rel)
        try:
            if not os.path.isfile(path):
                return None
            stat = os.stat(path)
        except OSError:
            return None
        if stat.st_size > MAX_FILE:
            raise ValueError("El archivo es demasiado grande")
        key = (path, stat.st_size, stat.st_mtime_ns)
        if key not in self._hashes:
            digest = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(CHUNK), b""):
                    digest.update(chunk)
            self._hashes = {key: digest.hexdigest()}       # solo se recuerda el último: no crece sin límite
        return {"size": stat.st_size, "sha256": self._hashes[key]}

    def open_read(self, rel):
        """(archivo abierto en binario, tamaño). FileNotFoundError si no está; ValueError si la ruta no vale."""
        rel, path = full_path(self.root(), rel)
        f = open(path, "rb")
        try:
            return f, os.fstat(f.fileno()).st_size
        except BaseException:
            f.close()
            raise

    def has_space(self, needed):
        folder = os.path.realpath(self.root())
        while folder and not os.path.isdir(folder):
            parent = os.path.dirname(folder)
            if parent == folder:
                break
            folder = parent
        try:
            return shutil.disk_usage(folder).free >= needed + MIN_FREE
        except OSError:
            return False

    def receive(self, rel, size, sha256, read, progress=None, cancel=None):
        """Guarda `size` bytes leídos con `read(n)` como `rel`, solo si llegan completos y con ese SHA-256.

        Nunca pisa un archivo existente (FileExistsError). Si algo falla o se cancela (`Cancelled`) no queda
        ningún archivo a medias.
        """
        rel, path = full_path(self.root(), rel)
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_FILE:
            raise ValueError("Tamaño no válido")
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise ValueError("Huella no válida")
        if os.path.lexists(path):
            raise FileExistsError("Ya existe un archivo con ese nombre")
        if not self.has_space(size):
            raise OSError(errno.ENOSPC, "No hay espacio suficiente")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.part-{secrets.token_hex(4)}"
        digest, got = hashlib.sha256(), 0
        try:
            with open(tmp, "wb") as f:
                while got < size:
                    if cancel and cancel():
                        raise Cancelled()
                    chunk = read(min(CHUNK, size - got))
                    if not chunk:
                        raise ValueError("La transferencia se cortó")
                    f.write(chunk)
                    digest.update(chunk)
                    got += len(chunk)
                    if progress:
                        progress(len(chunk))
            if digest.hexdigest() != sha256:
                raise ValueError("El archivo llegó dañado")
            if os.path.lexists(path):                     # alguien lo creó mientras tanto
                raise FileExistsError("Ya existe un archivo con ese nombre")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
