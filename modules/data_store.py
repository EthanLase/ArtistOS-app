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
import json
import datetime
import uuid
import shutil
import tempfile
from modules import applog

_log = applog.get_logger("data_store")

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STORAGE = os.getenv("FLET_APP_STORAGE_DATA")

if _STORAGE:
    # Android / APK (y flet build en general): almacenamiento privado y escribible
    BASE_DIR = _STORAGE
    MUSIC_DIR = os.path.join(BASE_DIR, "Proyectos")
else:
    # Escritorio: JSON junto al proyecto (independiente del cwd) y música en Documentos
    BASE_DIR = APP_DIR
    MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Documents", "ArtistOS", "Proyectos")

DATA_FILE = os.path.join(BASE_DIR, "artist_os_data.json")
BUNDLED_FILE = os.path.join(APP_DIR, "artist_os_data.json")

# Estado de UI compartido entre módulos (p. ej. proyecto seleccionado en el Hub)
STATE = {"project_id": None}

_cache = None

# Versión del formato del JSON. Se sube en 1 cada vez que cambia la forma de los datos
# de un modo que _normalize no puede arreglar solo (renombrar o reestructurar claves).
# Los archivos anteriores a este campo cuentan como versión 0.
SCHEMA_VERSION = 1

# Migraciones: versión de origen -> función que deja los datos en la versión siguiente.
# De 0 a 1 no hay nada que transformar: solo se añade el campo.
_MIGRATIONS = {}


def _default():
    return {"schema_version": SCHEMA_VERSION, "theme_mode": "Oscuro",
            "projects": [], "events": [], "contacts": [], "finances": []}


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


# ----------------------------------------------------------------- datos
def get_data():
    global _cache
    if _cache is None:
        os.makedirs(BASE_DIR, exist_ok=True)
        # Primera ejecución en Android: sembrar con el JSON empaquetado
        if not os.path.exists(DATA_FILE) and os.path.exists(BUNDLED_FILE) and BUNDLED_FILE != DATA_FILE:
            try:
                shutil.copy2(BUNDLED_FILE, DATA_FILE)
            except OSError:
                _log.warning("No se pudo copiar la semilla de datos a %s", DATA_FILE, exc_info=True)
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                _cache = json.load(f)
            if not isinstance(_cache, dict):
                raise ValueError("JSON raíz inválido")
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
            _migrate(_cache)
        except Exception:
            # Una migración a medias no debe quedar en memoria: un guardado posterior
            # la escribiría encima del archivo bueno.
            _log.error("Falló la migración del JSON; no se carga nada", exc_info=True)
            _cache = None
            raise
        _normalize(_cache)
    return _cache


def _migrate(data):
    """Lleva los datos recién leídos a SCHEMA_VERSION aplicando las migraciones en orden."""
    version = data.get("schema_version", 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        _log.warning("schema_version no válido (%r): se trata como 0", version)
        version = 0
    if version > SCHEMA_VERSION:
        # Archivo escrito por una app más nueva: no se toca el número ni se transforma nada.
        _log.warning("El JSON es de la versión de esquema %s y esta app solo conoce la %s",
                     version, SCHEMA_VERSION)
        return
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
    _write_json_atomic(DATA_FILE, get_data())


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


# ----------------------------------------------------------------- datos que viajan
# Claves de primer nivel que son de este dispositivo y nunca salen de él (ADR 0010):
# el tema visual, el volumen y la repetición, y todo LaSelecta (carpetas, caché de
# análisis y tracklists, que apuntan a archivos de la biblioteca de este equipo).
LOCAL_KEYS = ("theme_mode", "player", "laselecta")


def shared_data():
    """Copia de los datos que se exportan o sincronizan: todo menos LOCAL_KEYS."""
    return {k: copy.deepcopy(v) for k, v in get_data().items() if k not in LOCAL_KEYS}


def apply_shared(incoming):
    """Sustituye en memoria los datos compartidos por 'incoming' y conserva LOCAL_KEYS.

    No guarda en disco: quien llama decide cuándo (y hace antes su copia de seguridad).
    Lanza ValueError, sin cambiar nada, si 'incoming' no es de esta versión de esquema
    o está mal formado.
    """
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
    except Exception as ex:
        data.clear()
        data.update(previous)
        _log.warning("Datos recibidos mal formados: no se aplica nada", exc_info=True)
        raise ValueError("Los datos recibidos están mal formados") from ex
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
    incoming = payload.get("datos") if isinstance(payload, dict) else None
    data = get_data()
    before = copy.deepcopy(data)
    apply_shared(incoming)  # ValueError sin cambiar nada si no encaja
    backup = f"{DATA_FILE}.import-{datetime.datetime.now():%Y%m%d-%H%M%S}.bak"
    try:
        _write_json_atomic(backup, before)
        save_data()
    except Exception:
        # Mismo diccionario de siempre: los módulos guardan referencias a la caché
        data.clear()
        data.update(before)
        _log.warning("No se pudo guardar la importación: se deja todo como estaba", exc_info=True)
        raise
    _log.info("Datos importados; copia previa en %s", backup)
    return backup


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


def resolve_path(stored):
    """Convierte la ruta guardada en una ruta real existente (o '' si no se encuentra)."""
    if not stored:
        return ""
    p = str(stored).replace("\\", "/")
    if os.path.isabs(p) or re.match(r"^[A-Za-z]:/", p):
        if os.path.isfile(p):
            return p
    else:
        cand = os.path.join(MUSIC_DIR, *p.split("/"))
        if os.path.isfile(cand):
            return cand
    # Rutas heredadas (p. ej. C:/Users/x/Documents/ArtistOS/Proyectos/Album/...)
    if "/Proyectos/" in p:
        rel = p.split("/Proyectos/", 1)[1]
        cand = os.path.join(MUSIC_DIR, *rel.split("/"))
        if os.path.isfile(cand):
            return cand
    # Último recurso: buscar por nombre de archivo dentro de la carpeta de proyectos
    name = os.path.basename(p)
    if name and os.path.isdir(MUSIC_DIR):
        for root, _dirs, files in os.walk(MUSIC_DIR):
            if name in files:
                return os.path.join(root, name)
    return ""


def import_file(src, dest_folder):
    """Copia un archivo elegido (p. ej. caché del selector en Android) a la carpeta del tema."""
    ensure_folder(dest_folder)
    if _is_inside(src, MUSIC_DIR):
        return to_stored_path(src)
    dest = os.path.join(dest_folder, os.path.basename(src))
    if os.path.abspath(src) != os.path.abspath(dest):
        shutil.copy2(src, dest)
    return to_stored_path(dest)
