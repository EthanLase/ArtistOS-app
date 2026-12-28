"""
ArtistOS v9 - Capa de datos única.

- Una sola caché en memoria compartida por todos los módulos (sin datos desincronizados).
- Escritura atómica del JSON.
- Rutas compatibles con Android (FLET_APP_STORAGE_DATA) y escritorio.
- Rutas de archivos guardadas de forma relativa a la carpeta de proyectos.
"""
import os
import re
import copy
import hashlib
import json
import datetime
import uuid
import shutil
import tempfile
from modules import applog

_log = applog.get_logger("data_store")

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STORAGE = os.getenv("FLET_APP_STORAGE_DATA")
# La plantilla de `flet build` pone FLET_PLATFORM («windows», «macos», «linux», «android», «ios»); desde VS Code no
# existe. Solo una app empaquetada de escritorio la tiene con un valor que no es de móvil.
PACKAGED_DESKTOP = os.getenv("FLET_PLATFORM", "").lower() not in ("", "android", "ios")
DESKTOP_MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Documents", "ArtistOS", "Proyectos")
# Otras carpetas donde buscar una ruta relativa que no está en MUSIC_DIR (ver más abajo).
EXTRA_MUSIC_DIRS = ()

if _STORAGE:
    # App empaquetada (APK y `flet build`): datos en su almacenamiento privado y escribible
    BASE_DIR = _STORAGE
    if PACKAGED_DESKTOP:
        # El .exe busca la música donde la versión de VS Code, en Documentos (antes de la 0.9.1 la buscaba en su
        # carpeta de datos y no encontraba los beats). Lo que quedase allí se sigue encontrando.
        MUSIC_DIR = DESKTOP_MUSIC_DIR
        EXTRA_MUSIC_DIRS = (os.path.join(BASE_DIR, "Proyectos"),)
    else:
        MUSIC_DIR = os.path.join(BASE_DIR, "Proyectos")
else:
    # Escritorio desde el código: JSON junto al proyecto (independiente del cwd) y música en Documentos
    BASE_DIR = APP_DIR
    MUSIC_DIR = DESKTOP_MUSIC_DIR

DATA_FILE = os.path.join(BASE_DIR, "artist_os_data.json")
BUNDLED_FILE = os.path.join(APP_DIR, "artist_os_data.json")

# Estado de UI compartido entre módulos (p. ej. proyecto seleccionado en el Hub)
STATE = {"project_id": None}

_cache = None
# Lo último cargado o guardado, por registro: {id: (tipo, firma)}. Sirve para saber, al guardar,
# qué registros son nuevos, han cambiado o han desaparecido (ver _track_changes).
_baseline = None

# Versión del formato del JSON. Se sube en 1 cada vez que cambia la forma de los datos
# de un modo que _normalize no puede arreglar solo (renombrar o reestructurar claves).
# Los archivos anteriores a este campo cuentan como versión 0.
SCHEMA_VERSION = 2


def _folder_id(project_id, name, seen):
    """Id de una carpeta antigua: sale del proyecto y del nombre, no es aleatorio.

    Así dos instalaciones que migren el mismo archivo antiguo obtienen los mismos ids.
    """
    base = hashlib.sha1(f"{project_id}/{name}".encode("utf-8")).hexdigest()[:8]
    n = seen.get(base, 0)
    seen[base] = n + 1
    return f"fold_{base}" if n == 0 else f"fold_{base}{n}"


def _migrate_1_to_2(data):
    """1 -> 2 (sincronización, ADR 0010): lista de borrados e `id` en las carpetas de los álbumes."""
    data.setdefault("deleted", [])
    projects = data.get("projects")
    for proj in projects if isinstance(projects, list) else []:
        subs = proj.get("subfolders") if isinstance(proj, dict) else None
        seen = {}
        for sub in subs if isinstance(subs, list) else []:
            if isinstance(sub, dict) and "id" not in sub:
                sub["id"] = _folder_id(proj.get("id", ""), sub.get("name", ""), seen)


# Migraciones: versión de origen -> función que deja los datos en la versión siguiente.
# De 0 a 1 no hay nada que transformar: solo se añadió el campo schema_version.
_MIGRATIONS = {1: _migrate_1_to_2}


def _default():
    return {"schema_version": SCHEMA_VERSION, "theme_mode": "Oscuro",
            "projects": [], "events": [], "contacts": [], "finances": [], "deleted": []}


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


# ----------------------------------------------------------------- datos
def get_data():
    global _cache, _baseline
    if _cache is None:
        os.makedirs(BASE_DIR, exist_ok=True)
        # Primera ejecución en Android: sembrar con el JSON empaquetado
        if not os.path.exists(DATA_FILE) and os.path.exists(BUNDLED_FILE) and BUNDLED_FILE != DATA_FILE:
            try:
                shutil.copy2(BUNDLED_FILE, DATA_FILE)
            except OSError:
                _log.warning("No se pudo copiar la semilla de datos a %s", DATA_FILE, exc_info=True)
        from_file = False
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                _cache = json.load(f)
            if not isinstance(_cache, dict):
                raise ValueError("JSON raíz inválido")
            from_file = True
        except FileNotFoundError:
            _cache = _default()
        except (OSError, ValueError):
            _log.warning("No se pudo leer %s: se guarda una copia .bak y se empieza con datos vacíos", DATA_FILE, exc_info=True)
            # JSON corrupto: guardar copia de seguridad antes de empezar de cero
            try:
                shutil.copy2(DATA_FILE, DATA_FILE + ".bak")
            except OSError:
                _log.warning("No se pudo guardar la copia .bak de %s", DATA_FILE, exc_info=True)
            _cache = _default()
        try:
            migrated = _migrate(_cache)
        except Exception:
            # Una migración a medias no debe quedar en memoria: un guardado posterior
            # la escribiría encima del archivo bueno.
            _log.error("Falló la migración del JSON; no se carga nada", exc_info=True)
            _cache = None
            raise
        _normalize(_cache)
        _baseline = _snapshot(_cache)
        if migrated and from_file:
            # Que los ids asignados al migrar queden en el disco desde ya: otro dispositivo los verá iguales
            try:
                _write_json_atomic(DATA_FILE, _cache)
            except OSError:
                _log.warning("No se pudo guardar el archivo migrado %s", DATA_FILE, exc_info=True)
    return _cache


def _migrate(data):
    """Lleva los datos recién leídos a SCHEMA_VERSION aplicando las migraciones en orden.

    Devuelve True si ha aplicado alguna migración.
    """
    version = data.get("schema_version", 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        _log.warning("schema_version no válido (%r): se trata como 0", version)
        version = 0
    if version > SCHEMA_VERSION:
        # Archivo escrito por una app más nueva: no se toca el número ni se transforma nada.
        _log.warning("El JSON es de la versión de esquema %s y esta app solo conoce la %s",
                     version, SCHEMA_VERSION)
        return False
    pending = [v for v in range(version, SCHEMA_VERSION) if v in _MIGRATIONS]
    if pending:
        # Copia del archivo tal como estaba antes de transformarlo
        backup = f"{DATA_FILE}.v{version}.bak"
        try:
            shutil.copy2(DATA_FILE, backup)
        except OSError:
            _log.warning("No se pudo guardar la copia previa a la migración en %s", backup, exc_info=True)
    for v in pending:
        _MIGRATIONS[v](data)
        _log.info("Datos migrados de la versión de esquema %s a la %s", v, v + 1)
    data["schema_version"] = SCHEMA_VERSION
    return bool(pending)


def _write_json_atomic(path, obj):
    """Escribe 'obj' en 'path' sin dejar nunca el archivo a medias."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=4)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def save_data():
    global _baseline
    data = get_data()
    snapshot = _track_changes(data)
    _write_json_atomic(DATA_FILE, data)
    _baseline = snapshot  # solo si la escritura ha ido bien


# ----------------------------------------------------------------- cambios por registro
# Para sincronizar (ADR 0010) cada registro lleva `updated_at` (cuándo cambió por última vez, en UTC) y
# lo que se borra deja una marca en data["deleted"]. Los módulos no se enteran: save_data compara con
# lo último cargado o guardado y lo anota. Un registro sin `updated_at` es anterior a la sincronización:
# su fecha es desconocida y cuenta como la más antigua posible.
def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _ensure_ids(data):
    """Da un id a todo registro que no lo tenga (los módulos nuevos ya lo ponen al crear)."""
    for key, prefix in (("contacts", "cont"), ("events", "evt"), ("finances", "fin")):
        for rec in _dicts(data.get(key)):
            rec.setdefault("id", new_id(prefix))
    for fin in _dicts(data.get("finances")):
        for exp in _dicts(fin.get("expenses")):
            exp.setdefault("id", new_id("exp"))
    for proj in _dicts(data.get("projects")):
        proj.setdefault("id", new_id("proj"))
        groups = [proj.get("tracks")]
        for sub in _dicts(proj.get("subfolders")):
            sub.setdefault("id", new_id("fold"))
            groups.append(sub.get("tracks"))
        for group in groups:
            for trk in _dicts(group):
                trk.setdefault("id", new_id("track"))


def _iter_records(data):
    """(id, tipo, padre, registro, claves que no son suyas) de todo lo que se sincroniza.

    El padre forma parte de lo que cambia: mover un tema de carpeta es modificarlo.
    """
    for rec in _dicts(data.get("contacts")):
        yield rec.get("id"), "contact", "", rec, ()
    for rec in _dicts(data.get("events")):
        yield rec.get("id"), "event", "", rec, ()
    for fin in _dicts(data.get("finances")):
        yield fin.get("id"), "finance", "", fin, ("expenses",)
        for exp in _dicts(fin.get("expenses")):
            yield exp.get("id"), "expense", fin.get("id"), exp, ()
    for proj in _dicts(data.get("projects")):
        pid = proj.get("id")
        yield pid, "project", "", proj, ("tracks", "subfolders")
        for trk in _dicts(proj.get("tracks")):
            yield trk.get("id"), "track", f"{pid}/", trk, ()
        for sub in _dicts(proj.get("subfolders")):
            yield sub.get("id"), "folder", pid, sub, ("tracks",)
            for trk in _dicts(sub.get("tracks")):
                yield trk.get("id"), "track", f"{pid}/{sub.get('id')}", trk, ()


def _signature(rec, parent, skip):
    own = {k: v for k, v in rec.items() if k != "updated_at" and k not in skip}
    return json.dumps([parent, own], sort_keys=True, ensure_ascii=False, default=str)


def _snapshot(data):
    return {rid: (kind, _signature(rec, parent, skip))
            for rid, kind, parent, rec, skip in _iter_records(data) if rid}


def _track_changes(data):
    """Antes de guardar: anota `updated_at` en lo nuevo o cambiado y una marca por cada registro borrado.

    Devuelve la nueva «foto» de los datos, que pasa a ser la base cuando la escritura va bien.
    """
    _ensure_ids(data)
    base = _baseline or {}
    current = _snapshot(data)
    now = _now()
    for rid, _kind, _parent, rec, _skip in _iter_records(data):
        if rid and base.get(rid) != current[rid]:
            rec["updated_at"] = now
    deleted = data.get("deleted")
    if not isinstance(deleted, list):
        deleted = data["deleted"] = []
    known = {t.get("id") for t in deleted if isinstance(t, dict)}
    for rid, (kind, _sig) in base.items():
        if rid not in current and rid not in known:
            deleted.append({"id": rid, "kind": kind, "deleted_at": now})
    # Si un registro vuelve a existir (mismo id), su marca de borrado ya no vale
    deleted[:] = [t for t in deleted if not (isinstance(t, dict) and t.get("id") in current)]
    return current


def _normalize(data):
    for key, val in _default().items():
        if key not in data or (isinstance(val, list) and not isinstance(data[key], list)):
            data[key] = val
    for p in data["projects"]:
        p.setdefault("id", new_id("proj"))
        p.setdefault("name", "Sin título")
        p.setdefault("folder", safe_name(p["name"]))
        p.setdefault("module", "LyriCraft")
        p.setdefault("status", "Activo")
        p.setdefault("subfolders", [])
        p.setdefault("tracks", [])
        # Ficha del proyecto (ControlRoom › Producer). Claves nuevas con valor por defecto:
        # no exigen subir SCHEMA_VERSION.
        p.setdefault("target_date", "")  # "AAAA-MM-DD" o ""
        p.setdefault("notes", "")
        p.setdefault("team", [])  # [{"contact_id": ..., "role": ...}]
        for sub in p["subfolders"]:
            sub.setdefault("name", "Carpeta")
            sub.setdefault("tracks", [])
        # Los temas antiguos no siempre tienen id; otros módulos los enlazarán por id.
        for trk in p["tracks"] + [t for sub in p["subfolders"] for t in sub["tracks"]]:
            trk.setdefault("id", new_id("track"))
    for e in data["events"]:
        e.setdefault("id", new_id("evt"))
        e.setdefault("contacts_linked", [])
        e.setdefault("cache", 0.0)
        e.setdefault("status", "Confirmado")
    for e in data["events"]:
        get_finance(e)
    # Contactos, carpetas y gastos antiguos tampoco tenían id: se asigna ya, al cargar, para que
    # la migración los guarde y no aparezcan después como «cambiados» en el primer guardado.
    _ensure_ids(data)


# ----------------------------------------------------------------- datos que viajan
# Claves de primer nivel que son de este dispositivo y nunca salen de él (ADR 0010):
# el tema visual, el volumen y la repetición, todo LaSelecta (carpetas, caché de
# análisis y tracklists, que apuntan a archivos de la biblioteca de este equipo) y
# `sync`, lo que este dispositivo recuerda de su última sincronización (sync_merge.py).
LOCAL_KEYS = ("theme_mode", "player", "laselecta", "sync")


def shared_data():
    """Copia de los datos que se exportan o sincronizan: todo menos LOCAL_KEYS."""
    return {k: copy.deepcopy(v) for k, v in get_data().items() if k not in LOCAL_KEYS}


def apply_shared(incoming):
    """Sustituye en memoria los datos compartidos por 'incoming' y conserva LOCAL_KEYS.

    No guarda en disco: quien llama decide cuándo (y hace antes su copia de seguridad).
    Lanza ValueError, sin cambiar nada, si 'incoming' no es de esta versión de esquema
    o está mal formado.
    """
    global _baseline
    data = get_data()
    if not isinstance(incoming, dict):
        raise ValueError("Los datos recibidos no son un objeto JSON")
    version = incoming.get("schema_version")
    if isinstance(version, bool) or version != SCHEMA_VERSION or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Versión de esquema distinta: recibida {version!r}, "
                         f"local {data.get('schema_version')!r}, esta app usa la {SCHEMA_VERSION}")
    previous = dict(data)  # copia superficial: basta para volver atrás
    try:
        # Se cambia el contenido del mismo diccionario: los módulos guardan referencias a la caché.
        for key in [k for k in data if k not in LOCAL_KEYS]:
            del data[key]
        for key, val in incoming.items():
            if key not in LOCAL_KEYS:
                data[key] = copy.deepcopy(val)
        _normalize(data)
        snapshot = _snapshot(data)
    except Exception as ex:
        data.clear()
        data.update(previous)
        _log.warning("Datos recibidos mal formados: no se aplica nada", exc_info=True)
        raise ValueError("Los datos recibidos están mal formados") from ex
    # Lo recibido ya trae sus fechas: que el próximo guardado no lo dé por cambiado
    _baseline = snapshot
    return data


# Exportar e importar a mano (ADR 0010, tarea 3). El sobre identifica el archivo: sin él,
# cualquier JSON con el número de versión correcto pasaría por una exportación y vaciaría los datos.
EXPORT_FORMAT = "artistos-datos"
MAX_IMPORT_BYTES = 64 * 1024 * 1024


def export_shared(path):
    """Escribe en 'path' los datos que viajan, dentro de un sobre con formato y fecha."""
    if os.path.abspath(path) == os.path.abspath(DATA_FILE):
        raise ValueError("No se puede exportar encima del archivo de datos de la app")
    _write_json_atomic(path, {
        "formato": EXPORT_FORMAT,
        "exportado": datetime.datetime.now().isoformat(timespec="seconds"),
        "datos": shared_data(),
    })


def read_export(path):
    """Lee y comprueba un archivo exportado, sin tocar los datos de la app.

    Devuelve el sobre ya validado, listo para import_shared. Lanza ValueError con un
    mensaje para el usuario si no se puede leer, no es una exportación de ArtistOS o es
    de otra versión de esquema.
    """
    try:
        size = os.path.getsize(path)
    except OSError as ex:
        raise ValueError("No se pudo leer el archivo") from ex
    if size > MAX_IMPORT_BYTES:
        raise ValueError("El archivo es demasiado grande para ser una exportación de ArtistOS")
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError, RecursionError) as ex:
        raise ValueError("El archivo no se puede leer o no es un JSON válido") from ex
    if (not isinstance(payload, dict) or payload.get("formato") != EXPORT_FORMAT
            or not isinstance(payload.get("datos"), dict)):
        raise ValueError("El archivo no es una exportación de datos de ArtistOS")
    version = payload["datos"].get("schema_version")
    if isinstance(version, bool) or version != SCHEMA_VERSION:
        raise ValueError(f"El archivo es de la versión de datos {version!r} y esta app usa la {SCHEMA_VERSION}. "
                         "Actualiza la app que tenga la versión más antigua")
    return payload


def shared_summary(data):
    """Cuántos proyectos, temas, bolos y contactos hay en unos datos (tolera datos mal formados)."""
    def items(key):
        value = data.get(key) if isinstance(data, dict) else None
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    projects = items("projects")
    return {"projects": len(projects), "tracks": sum(count_tracks(p) for p in projects),
            "events": len(items("events")), "contacts": len(items("contacts"))}


def import_shared(payload):
    """Sustituye los datos compartidos por los de un sobre devuelto por read_export y los guarda.

    Antes deja una copia de los datos actuales en 'artist_os_data.json.import-AAAAMMDD-HHMMSS.bak'
    y devuelve su ruta. Si algo falla (datos mal formados, disco), la memoria y el archivo
    quedan como estaban y se relanza el error.
    """
    global _baseline
    incoming = payload.get("datos") if isinstance(payload, dict) else None
    data = get_data()
    before = copy.deepcopy(data)
    baseline_before = _baseline
    apply_shared(incoming)  # ValueError sin cambiar nada si no encaja
    backup = f"{DATA_FILE}.import-{datetime.datetime.now():%Y%m%d-%H%M%S}.bak"
    try:
        _write_json_atomic(backup, before)
        save_data()
    except Exception:
        # Mismo diccionario de siempre: los módulos guardan referencias a la caché
        data.clear()
        data.update(before)
        _baseline = baseline_before
        _log.warning("No se pudo guardar la importación: se deja todo como estaba", exc_info=True)
        raise
    _log.info("Datos importados; copia previa en %s", backup)
    _prune_import_backups()
    return backup


# Cada importación (también cada sincronización) deja una copia de lo que había: se guardan las últimas.
IMPORT_BACKUPS_KEPT = 5


def _prune_import_backups():
    folder, prefix = os.path.dirname(DATA_FILE), os.path.basename(DATA_FILE) + ".import-"
    try:
        names = sorted(f for f in os.listdir(folder) if f.startswith(prefix) and f.endswith(".bak"))
        for name in names[:-IMPORT_BACKUPS_KEPT]:   # el nombre lleva la fecha: las primeras son las más viejas
            os.remove(os.path.join(folder, name))
    except OSError:
        _log.warning("No se pudieron limpiar las copias antiguas de importación", exc_info=True)


# ----------------------------------------------------------------- finanzas
def get_finance(evt):
    """Devuelve (y crea si falta) el expediente financiero de un evento."""
    data = get_data()
    for f in data["finances"]:
        if f.get("event_id") == evt["id"]:
            f.setdefault("expenses", [])
            return f
    fin = {
        "id": new_id("fin"),
        "event_id": evt["id"],
        "title": f"Finanzas: {evt.get('title', '')}",
        "income": evt.get("cache", 0.0),
        "expenses": [],
    }
    data["finances"].append(fin)
    return fin


def finance_totals(fin):
    """(ingresos, gastos, neto). El ingreso sale del caché del evento para no desincronizar."""
    evt = next((e for e in get_data()["events"] if e.get("id") == fin.get("event_id")), None)
    income = float(evt.get("cache", 0.0)) if evt else float(fin.get("income", 0.0))
    total = sum(float(x.get("amount", 0)) for x in fin.get("expenses", []))
    return income, total, income - total


CONFIRMED, PENDING, CANCELLED = EVENT_STATUSES = ("Confirmado", "Pendiente", "Cancelado")


def finance_status(fin):
    """El estado del bolo de un expediente. Uno sin bolo (o sin estado) cuenta como confirmado, como hasta ahora."""
    evt = next((e for e in get_data()["events"] if e.get("id") == fin.get("event_id")), None)
    return (evt or {}).get("status") or CONFIRMED


def balance_totals():
    """Cuentas de todos los bolos, separadas por estado (ADR 0030).

    Los ingresos, los gastos y el neto son solo de los confirmados; el caché de los pendientes va aparte y los
    cancelados no suman. Antes se sumaba todo y el beneficio salía inflado.
    """
    out = {"income": 0.0, "expenses": 0.0, "confirmed": 0, "pending_income": 0.0, "pending": 0}
    for fin in get_data()["finances"]:
        income, spent, _net = finance_totals(fin)
        status = finance_status(fin)
        if status == CONFIRMED:
            out["income"] += income
            out["expenses"] += spent
            out["confirmed"] += 1
        elif status == PENDING:
            out["pending_income"] += income
            out["pending"] += 1
    out["net"] = out["income"] - out["expenses"]
    return out


def split_events(events, today=None):
    """(próximos, pasados) por fecha «AAAA-MM-DD»: los próximos del más cercano al más lejano, los pasados al revés.
    Un bolo de hoy, o sin una fecha válida, es próximo: así no desaparece de la vista."""
    today = today or datetime.date.today()

    def is_past(evt):
        try:
            return datetime.date.fromisoformat(str(evt.get("date") or "")) < today
        except ValueError:
            return False

    ordered = sorted(events, key=lambda e: str(e.get("date") or ""))
    return [e for e in ordered if not is_past(e)], [e for e in reversed(ordered) if is_past(e)]


# ----------------------------------------------------------------- proyectos
def count_tracks(proj):
    n = len(proj.get("tracks", []))
    for sub in proj.get("subfolders", []):
        n += len(sub.get("tracks", []))
    return n


# ----------------------------------------------------------------- archivos / rutas
def safe_name(name):
    clean = re.sub(r'[\\/:*?"<>|]', "", str(name or "")).strip().replace(" ", "_")
    return clean or "Sin_titulo"


def ensure_folder(path):
    try:
        if path:
            os.makedirs(path, exist_ok=True)
        return True
    except OSError:
        return False


def _is_inside(path, root):
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) == os.path.abspath(root)
    except ValueError:  # discos distintos en Windows
        return False


def is_inside(path, root):
    """True si 'path' está dentro de la carpeta 'root'."""
    return _is_inside(path, root)


def to_stored_path(abs_path):
    """Ruta a guardar en el JSON: relativa a MUSIC_DIR si es posible (con '/')."""
    if not abs_path:
        return ""
    if _is_inside(abs_path, MUSIC_DIR):
        return os.path.relpath(abs_path, MUSIC_DIR).replace("\\", "/")
    return abs_path.replace("\\", "/")


def resolve_path(stored, by_name=True):
    """Convierte la ruta guardada en una ruta real existente (o '' si no se encuentra).

    Con `by_name`, como último recurso vale otro archivo que se llame igual dentro de Proyectos/.
    """
    if not stored:
        return ""
    p = str(stored).replace("\\", "/")
    if os.path.isabs(p) or re.match(r"^[A-Za-z]:/", p):
        if os.path.isfile(p):
            return p
    else:
        for base in (MUSIC_DIR, *EXTRA_MUSIC_DIRS):
            cand = os.path.join(base, *p.split("/"))
            if os.path.isfile(cand):
                return cand
    # Rutas heredadas (p. ej. C:/Users/x/Documents/ArtistOS/Proyectos/Album/...)
    if "/Proyectos/" in p:
        rel = p.split("/Proyectos/", 1)[1]
        for base in (MUSIC_DIR, *EXTRA_MUSIC_DIRS):
            cand = os.path.join(base, *rel.split("/"))
            if os.path.isfile(cand):
                return cand
    # Último recurso: buscar por nombre de archivo dentro de la carpeta de proyectos
    name = os.path.basename(p)
    if by_name and name and os.path.isdir(MUSIC_DIR):
        for root, _dirs, files in os.walk(MUSIC_DIR):
            if name in files:
                return os.path.join(root, name)
    return ""


def expected_path(stored):
    """Dónde tiene que estar exactamente lo guardado en `stored`, exista o no ('' si no hay nada).

    Nunca devuelve otro archivo por llamarse igual: sirve cuando copiar el que no es sería peor
    que decir que falta.
    """
    if not stored:
        return ""
    p = str(stored).replace("\\", "/")
    found = resolve_path(p, by_name=False)
    if found:
        return found
    if os.path.isabs(p) or re.match(r"^[A-Za-z]:/", p):
        return p
    return os.path.join(MUSIC_DIR, *p.split("/"))


def project_folder(project):
    """Carpeta de un álbum en disco: Proyectos/<carpeta del álbum>. No la crea."""
    if not project:
        return MUSIC_DIR
    return os.path.join(MUSIC_DIR, project.get("folder") or safe_name(project.get("name")))


def track_folder(project, track):
    """Carpeta de un tema en disco: Proyectos/<álbum>/<tema>, también si el tema está en una subcarpeta. No la crea.

    La primera vez fija `track["folder"]`, para que no cambie aunque se renombre el tema.
    """
    track.setdefault("folder", safe_name(track.get("title")))
    return os.path.join(project_folder(project), track["folder"])


def import_file(src, dest_folder):
    """Copia un archivo elegido (p. ej. caché del selector en Android) a la carpeta del tema."""
    ensure_folder(dest_folder)
    if _is_inside(src, MUSIC_DIR):
        return to_stored_path(src)
    dest = os.path.join(dest_folder, os.path.basename(src))
    if os.path.abspath(src) != os.path.abspath(dest):
        shutil.copy2(src, dest)
    return to_stored_path(dest)
