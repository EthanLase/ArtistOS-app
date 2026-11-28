"""
Copia de música a un USB o disco, comprobada (ADR 0018). Solo disco: sin interfaz y sin textos
(aquí solo hay códigos; las frases las pone la pantalla).

Reglas:
- Un tema solo está copiado si coinciden el tamaño y el contenido (SHA-256), no basta el nombre.
- Los archivos van a la raíz del destino y los nombres se comparan sin distinguir mayúsculas.
- Cada contenido se copia una vez, aunque se pida varias veces o con varios nombres.
- Una copia se escribe en un temporal, se vuelve a leer y solo entonces recibe su nombre.
- Si el nombre lo ocupa otro contenido, la copia se llama «tema (2).mp3».
- Solo se sobrescribe una copia que hizo ArtistOS y que sigue como la dejó.

Para saber cuáles son suyas lleva un registro en el destino (`.artistos-usb.json`): de cada copia,
su nombre, tamaño, huella y a qué originales corresponde. De cada original guarda un hash de su
ruta, no la ruta, que puede llevar el nombre del usuario. Un archivo que ya estaba en el destino
no se apunta, aunque sea idéntico al original. Sin registro se sigue copiando bien: solo deja de
poder actualizar.

Límite: al releer una copia, el sistema puede responder desde la memoria. La comprobación no
garantiza que el USB la haya guardado bien: hay que expulsarlo antes de desconectarlo.

Uso: `make_plan` lee y compara sin escribir nada; `copy` ejecuta ese plan.
"""
import errno
import hashlib
import json
import os
import re
import secrets
import shutil
from dataclasses import dataclass, field

from modules import applog

_log = applog.get_logger("usb")

REGISTRY_NAME = ".artistos-usb.json"
_REGISTRY_FORMAT = "artistos-usb"
_REGISTRY_VERSION = 1
_MAX_REGISTRY = 8 * 1024 * 1024
# Solo se borran restos con este nombre exacto: son temporales de ArtistOS.
_TEMP_NAME = re.compile(r"\.artistos-parte-[0-9a-f]{8}\.tmp")
CHUNK = 256 * 1024
MIN_FREE = 1024 * 1024                  # colchón que debe quedar libre en el destino

# Estado de cada tema
MISSING = "missing"          # no se encuentra el original
UNREADABLE = "unreadable"    # el original no se puede leer
NEW = "new"                  # falta en el destino
SAME = "same"                # ya está en el destino, comprobado
SHARED = "shared"            # mismo contenido que otro que se va a copiar: basta una copia
RENAMED = "renamed"          # el nombre está ocupado por otro contenido: se copiará con otro
UPDATE = "update"            # hay una copia nuestra anterior, sin tocar: se actualizará
UNCHECKED = "unchecked"      # solo revisión rápida: puede que esté; falta comparar el contenido
OCCUPIED = "occupied"        # solo revisión rápida: con ese nombre hay un archivo de otro tamaño
_TO_COPY = (NEW, RENAMED, UPDATE)

# Por qué no se pudo copiar un tema
SOURCE_UNREADABLE = "source_unreadable"
SOURCE_CHANGED = "source_changed"        # el original cambió mientras tanto
TARGET_TAKEN = "target_taken"            # alguien ocupó el nombre mientras tanto
TARGET_CHANGED = "target_changed"        # la copia que se iba a actualizar ya no es la misma
BAD_COPY = "bad_copy"                    # lo escrito no coincide con el original
WRITE_FAILED = "write_failed"
DISCONNECTED = "disconnected"            # estos dos detienen toda la copia
NO_SPACE = "no_space"
_STOPS = (DISCONNECTED, NO_SPACE)


class Cancelled(Exception):
    """El usuario canceló."""


class DestinationUnavailable(OSError):
    """El destino no existe o ha dejado de estar accesible."""


class _CopyError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Source:
    """Un original que se quiere tener en el destino.

    `path`: su ruta completa, o None si no se encontró (entonces hace falta `name`).
    `ref`: identidad que no cambia al mover el archivo (la ficha del catálogo, cuando exista);
    si está vacía, el original se reconoce por su ruta.
    """
    path: str | None
    name: str = ""
    ref: str = ""

    @property
    def file_name(self):
        return os.path.basename(self.path) if self.path else self.name

    @property
    def key(self):
        base = self.ref or os.path.normcase(os.path.abspath(self.path or self.name))
        return hashlib.sha256(base.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass
class Item:
    source: Source
    status: str = ""
    target: str = ""                                  # nombre que tiene o tendrá en el destino
    size: int = 0
    sha256: str = ""
    previous: str = ""                                # solo UPDATE: huella que debe tener aún la copia
    keys: list = field(default_factory=list)          # originales que cubre esta copia


@dataclass
class Plan:
    dest: str
    items: list
    registry: "_Registry"
    stale: set = field(default_factory=set)           # copias del registro que ya no son como se dejaron

    @property
    def to_copy(self):
        return [i for i in self.items if i.status in _TO_COPY]

    @property
    def copy_bytes(self):
        return sum(i.size for i in self.to_copy)

    def space_needed(self):
        """Hueco libre que hace falta en el destino para copiarlo todo.

        No es la suma sin más: al actualizar una copia, la antigua deja su sitio libre.
        """
        used = peak = 0
        for item in self.to_copy:
            peak = max(peak, used + item.size)        # el temporal convive con lo que sustituye
            used += item.size
            if item.status == UPDATE:
                try:
                    used -= os.path.getsize(os.path.join(self.dest, item.target))
                except OSError:
                    pass
        return peak + MIN_FREE if self.to_copy else 0


@dataclass
class Result:
    copied: list = field(default_factory=list)        # nuevas, también las que van con otro nombre
    updated: list = field(default_factory=list)
    same: list = field(default_factory=list)          # ya estaban, o les sirve una copia recién hecha
    missing: list = field(default_factory=list)       # sin original
    failed: list = field(default_factory=list)        # [(Item, motivo)]
    pending: list = field(default_factory=list)       # no se llegaron a intentar
    cancelled: bool = False
    stopped: str = ""                                 # DISCONNECTED o NO_SPACE
    registry_saved: bool = True

    @property
    def ok(self):
        return not (self.missing or self.failed or self.pending or self.cancelled or self.stopped)


# ----------------------------------------------------------------- registro del destino
def _valid_name(name):
    """Un nombre de archivo suelto: el registro viene del destino y no puede apuntar fuera de él."""
    return (isinstance(name, str) and 0 < len(name) <= 255 and not name.endswith((".", " "))
            and not any(c in name for c in "/\\:\0")
            and name.casefold() != REGISTRY_NAME and not _TEMP_NAME.fullmatch(name.casefold()))


class _Registry:
    """Las copias que ha hecho ArtistOS: [{"name", "size", "sha256", "sources": [clave, …]}].

    Cada original está como mucho en una copia: la que tiene ahora su contenido. Una copia que
    se queda sin originales no se borra del registro: sigue en el destino y su contenido sirve
    para no copiarlo otra vez. Solo se olvida cuando se ve que ya no es como se dejó.
    """

    def __init__(self, entries=(), writable=True):
        self.entries = list(entries)
        self.writable = writable
        self.dirty = False

    def named(self, name):
        folded = name.casefold()
        return next((e for e in self.entries if e["name"].casefold() == folded), None)

    def owned_by(self, key):
        return next((e for e in self.entries if key in e["sources"]), None)

    def with_content(self, size, sha256):
        return [e for e in self.entries if e["size"] == size and e["sha256"] == sha256]

    def forget(self, name):
        entry = self.named(name)
        if entry:
            self.entries.remove(entry)
            self.dirty = True

    def assign(self, keys, name):
        """Esos originales pasan a estar en la copia «name» (o en ninguna, si no es nuestra)."""
        target = self.named(name)
        for entry in self.entries:
            if entry is not target and set(entry["sources"]) & set(keys):
                entry["sources"] = [k for k in entry["sources"] if k not in keys]
                self.dirty = True
        if target:
            new = [k for k in keys if k not in target["sources"]]
            target["sources"] += new
            self.dirty = self.dirty or bool(new)

    def record(self, name, size, sha256, keys):
        self.forget(name)
        self.entries.append({"name": name, "size": size, "sha256": sha256, "sources": []})
        self.dirty = True
        self.assign(keys, name)


def _valid_entry(entry):
    return (isinstance(entry, dict) and _valid_name(entry.get("name"))
            and type(entry.get("size")) is int and isinstance(entry.get("sha256"), str)
            and isinstance(entry.get("sources"), list)
            and all(isinstance(k, str) for k in entry["sources"]))


def _load_registry(dest):
    path = os.path.join(dest, REGISTRY_NAME)
    try:
        if os.path.getsize(path) > _MAX_REGISTRY:
            raise ValueError("registro demasiado grande")
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return _Registry()
    except OSError:
        # No se ha podido leer, pero puede estar bien: no se pisa.
        _log.warning("No se pudo leer el registro del destino", exc_info=True)
        return _Registry(writable=False)
    except (ValueError, RecursionError):
        _log.warning("El registro del destino está dañado: se empieza uno nuevo", exc_info=True)
        return _Registry()
    if not isinstance(raw, dict) or raw.get("format") != _REGISTRY_FORMAT:
        _log.warning("El registro del destino no se reconoce: se empieza uno nuevo")
        return _Registry()
    version = raw.get("version")
    if version != _REGISTRY_VERSION:
        _log.warning("Registro del destino de otra versión (%r)", version)
        # El de una versión más nueva no se toca.
        return _Registry(writable=not (type(version) is int and version > _REGISTRY_VERSION))
    entries = raw.get("files")
    return _Registry([dict(e, sources=list(e["sources"])) for e in entries if _valid_entry(e)]
                     if isinstance(entries, list) else [])


def _save_registry(dest, registry):
    """Escritura atómica. False si hay cambios que no se han podido guardar."""
    if not registry.dirty:
        return True
    if not registry.writable:
        return False
    tmp = os.path.join(dest, _temp_name())
    try:
        with open(tmp, "x", encoding="utf-8") as f:
            json.dump({"format": _REGISTRY_FORMAT, "version": _REGISTRY_VERSION,
                       "files": registry.entries}, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(dest, REGISTRY_NAME))
    except OSError:
        _log.warning("No se pudo guardar el registro del destino", exc_info=True)
        return False
    finally:
        _remove_quietly(tmp)
    registry.dirty = False
    return True


# ----------------------------------------------------------------- archivos
def _temp_name():
    return f".artistos-parte-{secrets.token_hex(4)}.tmp"


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass                    # lo normal: el temporal ya se renombró


def _list(dest):
    """{nombre sin mayúsculas: [nombres reales]} de lo que hay en la raíz del destino."""
    if not dest or not os.path.isdir(dest):
        raise DestinationUnavailable("El destino no está disponible")
    names = {}
    try:
        with os.scandir(dest) as entries:
            for entry in entries:
                names.setdefault(entry.name.casefold(), []).append(entry.name)
    except OSError as ex:
        raise DestinationUnavailable("No se puede leer el destino") from ex
    return names


def _actual(listing, name):
    """El nombre tal como está en el destino, o "" si no está."""
    found = listing.get(name.casefold(), [])
    return name if name in found else (found[0] if found else "")


def _family(name):
    """tema.mp3, tema (2).mp3, tema (3).mp3…"""
    stem, ext = os.path.splitext(name)
    yield name
    number = 2
    while True:
        yield f"{stem} ({number}){ext}"
        number += 1


def _family_present(name, listing):
    """Los de la familia de «name» que hay en el destino: primero el original y luego por número."""
    stem, ext = os.path.splitext(name.casefold())
    pattern = re.compile(re.escape(stem) + r"(?: \((\d+)\))?" + re.escape(ext))
    found = []
    for folded, actual in listing.items():
        match = pattern.fullmatch(folded)
        if match:
            found += [(int(match.group(1) or 0), a) for a in actual]
    return [a for _number, a in sorted(found)]


def _hash_file(path, cancel=None):
    """(tamaño, SHA-256) de un archivo."""
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while True:
            if cancel and cancel():
                raise Cancelled()
            chunk = f.read(CHUNK)
            if not chunk:
                return size, digest.hexdigest()
            digest.update(chunk)
            size += len(chunk)


class _DestFiles:
    """Compara archivos del destino, leyendo cada uno como mucho una vez y solo si el tamaño coincide."""

    def __init__(self, dest, cancel):
        self.dest, self.cancel, self._read = dest, cancel, {}

    def matches(self, name, size, sha256):
        if not name:
            return False
        path = os.path.join(self.dest, name)
        try:
            if not os.path.isfile(path) or os.path.getsize(path) != size:
                return False
            if name not in self._read:
                self._read[name] = _hash_file(path, self.cancel)
        except OSError as ex:
            if not os.path.isdir(self.dest):
                raise DestinationUnavailable("El destino ha dejado de estar disponible") from ex
            _log.warning("No se pudo leer un archivo del destino", exc_info=True)
            return False
        return self._read[name] == (size, sha256)


def _unique(sources):
    """Sin originales repetidos. Los que no se han encontrado se dejan todos: sin ruta no se
    puede saber si dos «beat.mp3» son el mismo, y cada uno tiene que salir en el resumen."""
    seen = set()
    for source in sources:
        if not source.path:
            yield source
        elif source.key not in seen:
            seen.add(source.key)
            yield source


# ----------------------------------------------------------------- revisión y plan
def quick_check(sources, dest):
    """Estado aproximado sin leer ningún archivo. Nunca dice que algo está copiado."""
    listing, registry = _list(dest), _load_registry(dest)
    items = []
    for source in _unique(sources):
        item = Item(source, MISSING, source.file_name)
        items.append(item)
        if not source.path or not os.path.isfile(source.path):
            continue
        try:
            item.size = os.path.getsize(source.path)
        except OSError:
            item.status = UNREADABLE
            continue
        candidates = _family_present(item.target, listing)
        own = registry.owned_by(source.key)
        if own:
            candidates.append(_actual(listing, own["name"]))
        item.status = OCCUPIED if _actual(listing, item.target) else NEW
        for name in filter(None, candidates):
            try:
                if os.path.getsize(os.path.join(dest, name)) == item.size:
                    item.status = UNCHECKED
                    break
            except OSError:
                pass
    return items


def make_plan(sources, dest, cancel=None, progress=None):
    """Compara los originales con el destino. No escribe nada.

    `cancel()` verdadero lanza Cancelled; `progress(hechos, total)` avisa al leer cada original.
    Lanza DestinationUnavailable si no se puede leer el destino.
    """
    listing, registry = _list(dest), _load_registry(dest)
    disk = _DestFiles(dest, cancel)
    sources = list(_unique(sources))
    items, readable = [], []
    for done, source in enumerate(sources, 1):
        if cancel and cancel():
            raise Cancelled()
        item = Item(source, target=source.file_name, keys=[source.key])
        items.append(item)
        if not source.path or not os.path.isfile(source.path):
            item.status = MISSING
        elif not _valid_name(item.target):
            item.status = UNREADABLE
        else:
            try:
                item.size, item.sha256 = _hash_file(source.path, cancel)
                readable.append(item)
            except OSError:
                _log.warning("No se pudo leer un original", exc_info=True)
                item.status = UNREADABLE
        if progress:
            progress(done, len(sources))

    # 1.º lo que ya está: esas copias no se pueden actualizar para otro original.
    present, claimed = {}, set()
    for item in readable:
        own = registry.owned_by(item.source.key)
        candidates = [_actual(listing, own["name"])] if own else []
        candidates += _family_present(item.source.file_name, listing)
        candidates += [_actual(listing, e["name"]) for e in registry.with_content(item.size, item.sha256)]
        found = next((c for c in candidates if disk.matches(c, item.size, item.sha256)), None)
        if found:
            item.status, item.target = SAME, found
            present[item.size, item.sha256] = found
            claimed.add(found.casefold())

    # 2.º lo que falta.
    wanted = {}                                       # contenido -> originales que ahora lo tienen
    for item in readable:
        wanted.setdefault((item.size, item.sha256), set()).add(item.source.key)
    stale, planned, planned_names = set(), {}, set()
    for item in readable:
        if item.status == SAME:
            continue
        content = (item.size, item.sha256)
        if content in present:
            item.status, item.target = SAME, present[content]
        elif content in planned:
            item.status, item.target = SHARED, planned[content].target
            planned[content].keys.append(item.source.key)
        else:
            own = registry.owned_by(item.source.key)
            name = _actual(listing, own["name"]) if own else ""
            # Se actualiza solo si nadie más necesita lo que tiene ahora esa copia...
            free = (own is not None and own["name"].casefold() not in claimed | planned_names
                    and set(own["sources"]) <= wanted[content]
                    and os.path.splitext(own["name"])[1].casefold()
                    == os.path.splitext(item.target)[1].casefold())
            # ...y si sigue exactamente como la dejó ArtistOS.
            untouched = free and disk.matches(name, own["size"], own["sha256"])
            if free and not untouched:
                stale.add(own["name"])
            if untouched:
                item.status, item.target, item.previous = UPDATE, name, own["sha256"]
            else:
                item.target = next(c for c in _family(item.source.file_name)
                                   if c.casefold() not in listing and c.casefold() not in planned_names)
                item.status = NEW if item.target == item.source.file_name else RENAMED
            planned[content] = item
            planned_names.add(item.target.casefold())
    return Plan(dest, items, registry, stale)


# ----------------------------------------------------------------- copia
def _remove_leftovers(dest):
    """Temporales que quedaron de una copia interrumpida (p. ej. al desconectar el USB)."""
    for names in _list(dest).values():
        for name in names:
            path = os.path.join(dest, name)
            if _TEMP_NAME.fullmatch(name) and os.path.isfile(path):
                _remove_quietly(path)


def _failure(dest, ex):
    if not os.path.isdir(dest):
        return DISCONNECTED
    return NO_SPACE if ex.errno == errno.ENOSPC else WRITE_FAILED


def _publish(dest, tmp, item):
    """Da al temporal ya comprobado su nombre definitivo, mirando otra vez qué hay allí."""
    listing = _list(dest)
    final = os.path.join(dest, item.target)
    if item.status == UPDATE:
        if not _actual(listing, item.target) or _hash_file(final)[1] != item.previous:
            raise _CopyError(TARGET_CHANGED)
        os.replace(tmp, final)
    else:
        if item.target.casefold() in listing:
            raise _CopyError(TARGET_TAKEN)
        os.rename(tmp, final)


def _safe_copy(dest, item, progress, cancel):
    tmp = os.path.join(dest, _temp_name())
    expected = (item.size, item.sha256)
    try:
        if shutil.disk_usage(dest).free < item.size + MIN_FREE:
            raise _CopyError(NO_SPACE)
        try:
            source = open(item.source.path, "rb")
        except OSError as ex:
            raise _CopyError(SOURCE_UNREADABLE) from ex
        digest, size = hashlib.sha256(), 0
        with source, open(tmp, "xb") as out:
            while True:
                if cancel and cancel():
                    raise Cancelled()
                try:
                    chunk = source.read(CHUNK)
                except OSError as ex:
                    raise _CopyError(SOURCE_UNREADABLE) from ex
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                size += len(chunk)
                if progress:
                    progress(len(chunk))
            out.flush()
            os.fsync(out.fileno())
        if (size, digest.hexdigest()) != expected:
            raise _CopyError(SOURCE_CHANGED)
        if _hash_file(tmp, cancel) != expected:
            raise _CopyError(BAD_COPY)
        _publish(dest, tmp, item)
    except OSError as ex:
        _log.warning("Falló una copia al destino", exc_info=True)
        raise _CopyError(_failure(dest, ex)) from ex
    finally:
        _remove_quietly(tmp)                          # pase lo que pase, no queda nada a medias


def copy(plan, progress=None, cancel=None, on_item=None):
    """Ejecuta un plan. Un tema que falla no para a los demás; sin destino o sin espacio, sí.

    `progress(bytes)` avisa de lo escrito (el total es `plan.copy_bytes`) y
    `on_item(item, número, total)`, de cada archivo que se empieza. No lanza por fallos de disco
    ni al cancelar: todo queda contado en el Result. Un plan se usa una sola vez.
    """
    result = Result(missing=[i for i in plan.items if i.status == MISSING],
                    failed=[(i, SOURCE_UNREADABLE) for i in plan.items if i.status == UNREADABLE])
    queue = plan.to_copy
    shared = [i for i in plan.items if i.status == SHARED]
    registry = plan.registry
    try:
        _remove_leftovers(plan.dest)
    except DestinationUnavailable:
        result.stopped = DISCONNECTED
        result.pending = [i for i in plan.items if i.status not in (MISSING, UNREADABLE)]
        return result

    for name in plan.stale:
        registry.forget(name)
    for item in plan.items:
        if item.status != SAME:
            continue
        entry = registry.named(item.target)
        if entry and (entry["size"], entry["sha256"]) != (item.size, item.sha256):
            registry.forget(item.target)              # ya no es la copia que dejó ArtistOS
        registry.assign(item.keys, item.target)
        result.same.append(item)
    saved = _save_registry(plan.dest, registry)

    done, errors = {}, {}                             # por contenido, para los que comparten copia
    for position, item in enumerate(queue):
        content = (item.size, item.sha256)
        try:
            if cancel and cancel():
                raise Cancelled()
            if on_item:
                on_item(item, position + 1, len(queue))
            _safe_copy(plan.dest, item, progress, cancel)
        except Cancelled:
            result.cancelled = True
            result.pending += queue[position:]
            break
        except _CopyError as ex:
            result.failed.append((item, ex.reason))
            errors[content] = ex.reason
            if ex.reason in _STOPS:
                result.stopped = ex.reason
                result.pending += queue[position + 1:]
                break
            continue
        done[content] = item
        (result.updated if item.status == UPDATE else result.copied).append(item)
        registry.record(item.target, item.size, item.sha256, item.keys)
        saved = _save_registry(plan.dest, registry)   # tras cada copia: un corte no la deja sin apuntar

    for item in shared:
        content = (item.size, item.sha256)
        if content in done:
            result.same.append(item)
        elif content in errors:
            result.failed.append((item, errors[content]))
        else:
            result.pending.append(item)
    result.registry_saved = saved
    return result
