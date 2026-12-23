"""Una sincronización entre dos dispositivos, de principio a fin (ADR 0010, tarea 6). Sin interfaz.

Une `sync_net` (la red) con `sync_merge` (la fusión) y con los datos de cada dispositivo, que se le pasan como
un «almacén» (`DataStoreAdapter` para la app; en las pruebas, uno en memoria). Reparto de papeles:

- **Quien espera** (`HostSession`) enseña el código y contesta: `hello`, `data` (sus datos), `commit` (aplica la
  fusión que le manda el otro) y `confirm` (guarda su base).
- **Quien busca** (`ClientSession`) empareja con el código, pide los datos, fusiona, deja resolver los conflictos
  y, ya sin conflictos, manda el resultado al otro y lo aplica en sí mismo.

Orden de un guardado, pensado para que un fallo a medias no estropee nada:

1. `commit`: el que espera comprueba que sus datos no han cambiado desde que los mandó (si no, 409) y aplica la
   fusión con copia previa y escritura atómica; todavía **no** guarda la base.
2. El que busca aplica la fusión en sí mismo y guarda la base.
3. `confirm`: el que espera guarda la base. Si esto último se pierde, cada lado se queda con un identificador de
   sincronización distinto, la siguiente vez se ignora la base y, como los datos ya son iguales, no hay conflictos.
"""
import errno
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field

from modules import applog
from modules import data_store as ds
from modules import sync_merge as sm
from modules import sync_files
from modules import sync_net
from modules.sync_net import SyncError

_log = applog.get_logger("sync_session")

PROTOCOL = 1
_MAX_ID = 64
MAX_FILES = 5000                  # audios que se pueden comparar de una vez


def revision(shared):
    """Huella de unos datos: cambia si cambia cualquier cosa, no depende del orden de las claves."""
    text = json.dumps(shared, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _text(body, key):
    value = body.get(key)
    if not isinstance(value, str) or not value or len(value) > _MAX_ID:
        raise SyncError(400, f"Falta «{key}» o no es válido")
    return value


class DataStoreAdapter:
    """Los datos de esta instalación (data_store), con lo que recuerda de cada dispositivo con el que sincronizó.

    Lo recordado vive en la clave local `sync` del JSON, que no viaja:
    {"device_id": ..., "peers": {id del otro dispositivo: {"id": id de la última sincronización, "base": {...}}}}
    """

    def __init__(self):
        self.files = sync_files.DiskFiles(lambda: ds.MUSIC_DIR)      # los audios, bajo la carpeta de proyectos

    def _state(self):
        state = ds.get_data().get("sync")
        if not isinstance(state, dict):
            state = ds.get_data()["sync"] = {}
        return state

    def device_id(self):
        state = self._state()
        if not isinstance(state.get("device_id"), str) or not state["device_id"]:
            state["device_id"] = ds.new_id("dev")
            ds.save_data()
        return state["device_id"]

    def shared(self):
        # Otro hilo (el servidor) puede leer mientras la pantalla toca los datos: se reintenta
        for _ in range(3):
            try:
                return ds.shared_data()
            except RuntimeError:
                time.sleep(0.05)
        return ds.shared_data()

    def apply(self, merged):
        """Sustituye los datos compartidos por `merged`, con copia previa y escritura atómica (data_store)."""
        ds.import_shared({"datos": merged})

    def get_peer(self, peer_id):
        peers = self._state().get("peers")
        peer = peers.get(peer_id) if isinstance(peers, dict) else None
        if isinstance(peer, dict) and isinstance(peer.get("id"), str) and isinstance(peer.get("base"), dict):
            return {"id": peer["id"], "base": peer["base"]}
        return None

    def set_peer(self, peer_id, sync_id, base):
        state = self._state()
        if not isinstance(state.get("peers"), dict):
            state["peers"] = {}
        state["peers"][peer_id] = {"id": sync_id, "base": base, "at": ds._now()}
        ds.save_data()


class HostHandlers:
    """Lo que contesta quien espera. Se pasa a sync_net.HostServer."""

    def __init__(self, store, label="", on_event=None):
        self.store = store
        self.label = label
        self._on_event = on_event
        self._lock = threading.Lock()
        self._pending = None

    def _event(self, name, **info):
        if self._on_event:
            try:
                self._on_event(name, info)
            except Exception:
                _log.warning("Falló el aviso de «%s» a la pantalla", name, exc_info=True)

    def hello(self):
        return {"app": "ArtistOS", "protocol": PROTOCOL, "schema_version": ds.SCHEMA_VERSION,
                "device_id": self.store.device_id(), "label": self.label[:40]}

    def data(self, body):
        peer = _text(body, "peer")
        base_id = body.get("base_id")
        with self._lock:
            shared = self.store.shared()
            mine = self.store.get_peer(peer)
            return {"datos": shared, "revision": revision(shared),
                    "base_ok": bool(mine and isinstance(base_id, str) and mine["id"] == base_id)}

    def commit(self, body):
        peer, sync_id, rev = _text(body, "peer"), _text(body, "sync_id"), _text(body, "revision")
        merged, base = body.get("merged"), body.get("base")
        if not isinstance(merged, dict) or not isinstance(base, dict):
            raise SyncError(400, "Faltan los datos de la fusión")
        with self._lock:
            current = self.store.shared()
            if revision(current) != rev:
                raise SyncError(409, "Los datos del otro dispositivo han cambiado mientras sincronizabas: "
                                     "vuelve a intentarlo")
            if revision(merged) != rev:                 # si la fusión no cambia nada aquí, no se toca el disco
                try:
                    self.store.apply(merged)
                except ValueError as ex:
                    raise SyncError(400, str(ex)) from None
            self._pending = {"peer": peer, "sync_id": sync_id, "base": base}
            return {"ok": True, "revision": revision(self.store.shared())}

    def confirm(self, body):
        peer, sync_id = _text(body, "peer"), _text(body, "sync_id")
        with self._lock:
            pending = self._pending
            if not pending or pending["peer"] != peer or pending["sync_id"] != sync_id:
                raise SyncError(409, "No hay ninguna sincronización pendiente de confirmar")
            self._pending = None
            self.store.set_peer(peer, sync_id, pending["base"])
        self._event("synced")
        return {"ok": True}


    # -- archivos de audio (tarea 8)
    def _files(self):
        files = getattr(self.store, "files", None)
        if files is None:
            raise SyncError(501, "Este dispositivo no sincroniza archivos")
        return files

    def files(self, body):
        """Qué hay aquí de los audios que pide el otro: {ruta: {size, sha256} o None si no está}."""
        rels = body.get("rels")
        if not isinstance(rels, list) or len(rels) > MAX_FILES or not all(isinstance(r, str) for r in rels):
            raise SyncError(400, "Lista de archivos no válida")
        files, out = self._files(), {}
        for rel in rels:
            try:
                out[rel] = files.describe(rel)
            except (ValueError, OSError):
                out[rel] = None
        return {"files": out}

    def file_open(self, body):
        """(archivo abierto, tamaño) para mandárselo al otro. Lo cierra quien lo manda."""
        try:
            return self._files().open_read(body.get("rel"))
        except FileNotFoundError:
            raise SyncError(404, "No tengo ese archivo") from None
        except ValueError:
            raise SyncError(400, "Ruta no válida") from None
        except OSError:
            _log.warning("No se pudo abrir un archivo para mandarlo", exc_info=True)
            raise SyncError(500, "No se pudo leer el archivo") from None

    def file_receive(self, rel, sha256, size, read):
        """Guarda un archivo que manda el otro, solo si llega completo y no pisa nada."""
        try:
            self._files().receive(rel, size, sha256, read)
        except FileExistsError:
            raise SyncError(409, "Ya existe un archivo con ese nombre") from None
        except ValueError as ex:
            raise SyncError(400, str(ex)) from None
        except OSError as ex:
            if ex.errno == errno.ENOSPC:
                raise SyncError(507, "No hay espacio suficiente en el otro dispositivo") from None
            raise
        self._event("file", rel=rel)
        return {"ok": True}


class HostSession:
    """El dispositivo que espera: `start()` lo abre, `.code` es lo que hay que enseñar y `stop()` lo apaga."""

    def __init__(self, store, label="", port=sync_net.HTTP_PORT, discovery_port=sync_net.DISCOVERY_PORT,
                 bind="0.0.0.0", code=None, on_event=None):
        self.store = store
        self.handlers = HostHandlers(store, label, on_event)
        self.server = sync_net.HostServer(self.handlers, code=code, port=port, discovery_port=discovery_port,
                                          bind=bind, on_event=on_event)

    def start(self):
        self.server.start()
        return self

    def stop(self):
        self.server.stop()

    @property
    def code(self):
        return self.server.code

    @property
    def port(self):
        return self.server.port

    @property
    def locked(self):
        return self.server.locked

    @property
    def discovery(self):
        return self.server.discovery


@dataclass
class Outcome:
    """Lo que ha pasado al terminar. `identical`: los dos dispositivos han quedado con exactamente los mismos
    datos; `confirmed`: el otro guardó su base (si no, la próxima vez se comparará sin base, sin riesgo)."""
    applied_local: bool
    applied_remote: bool
    identical: bool
    confirmed: bool


class ClientSession:
    """El dispositivo que busca. Uso: `connect()` -> (resolver conflictos con `resolve()`) -> `commit()`."""

    def __init__(self, store, address, port=sync_net.HTTP_PORT, code=""):
        self.store = store
        self.address, self.port, self.code = address, port, code
        self.result = None          # MergeResult de la última comparación
        self.remote_label = ""
        self._token = None
        self._remote_id = None
        self._local = self._remote = self._base = None
        self._local_rev = self._remote_rev = None

    def _post(self, path, body):
        return sync_net.request(self.address, self.port, path, body, token=self._token)

    def connect(self):
        """Empareja, pide los datos del otro lado y los compara. Devuelve el MergeResult (con `changes`,
        `conflicts` y, si no hay conflictos, `merged`)."""
        hello = sync_net.request(self.address, self.port, "/hello")
        if hello.get("app") != "ArtistOS" or hello.get("protocol") != PROTOCOL:
            raise SyncError(400, "El otro dispositivo no habla el mismo protocolo: actualiza ArtistOS en los dos")
        if hello.get("schema_version") != ds.SCHEMA_VERSION:
            raise SyncError(400, f"El otro dispositivo usa la versión de datos {hello.get('schema_version')!r} y "
                                 f"este la {ds.SCHEMA_VERSION}: actualiza la app que tenga la versión más antigua")
        self._remote_id = hello.get("device_id")
        if not isinstance(self._remote_id, str) or not self._remote_id or len(self._remote_id) > _MAX_ID:
            raise SyncError(502, "El otro dispositivo no tiene identificador")
        self.remote_label = str(hello.get("label", ""))[:40]
        self._token = sync_net.pair(self.address, self.port, self.code)

        mine = self.store.get_peer(self._remote_id)
        reply = self._post("/data", {"peer": self.store.device_id(), "base_id": mine["id"] if mine else None})
        remote, rev = reply.get("datos"), reply.get("revision")
        if not isinstance(remote, dict) or not isinstance(rev, str):
            raise SyncError(502, "El otro dispositivo no ha mandado sus datos")
        self._local = self.store.shared()
        self._local_rev, self._remote, self._remote_rev = revision(self._local), remote, rev
        # La base solo vale si los dos recuerdan la misma sincronización; si no, todo lo distinto es conflicto
        self._base = mine["base"] if mine and reply.get("base_ok") is True else None
        try:
            self.result = sm.merge(self._local, self._remote, self._base)
        except ValueError as ex:
            raise SyncError(400, str(ex)) from None
        return self.result

    def resolve(self, resolutions):
        """Vuelve a fusionar con las decisiones del usuario ({id: «local»|«remote»|«both»}). Devuelve el resultado."""
        if self._local is None:
            raise RuntimeError("Primero hay que llamar a connect()")
        self.result = sm.merge(self._local, self._remote, self._base, resolutions)
        return self.result

    def commit(self):
        """Aplica la fusión en los dos dispositivos. Solo si no queda ningún conflicto sin resolver."""
        if self.result is None or not self.result.ready:
            raise RuntimeError("Todavía hay conflictos sin resolver")
        merged, base = self.result.merged, self.result.base
        if revision(self.store.shared()) != self._local_rev:
            raise SyncError(409, "Tus datos han cambiado mientras sincronizabas: vuelve a intentarlo")
        sync_id = ds.new_id("sync")
        me = self.store.device_id()
        reply = self._post("/commit", {"peer": me, "sync_id": sync_id, "revision": self._remote_rev,
                                       "merged": merged, "base": base})
        applied_remote = revision(merged) != self._remote_rev
        applied_local = revision(merged) != self._local_rev
        # Si esto falla, el otro ya tiene la fusión pero ninguno ha guardado base: la próxima vez la fusión
        # vuelve a partir de la base vieja y le trae a este dispositivo lo que le falta.
        if applied_local:
            self.store.apply(merged)
        self.store.set_peer(self._remote_id, sync_id, base)
        identical = reply.get("revision") == revision(self.store.shared())
        if not identical:
            _log.warning("Los dos dispositivos han quedado con datos distintos tras sincronizar")
        try:
            self._post("/confirm", {"peer": me, "sync_id": sync_id})
            confirmed = True
        except (SyncError, OSError):
            _log.warning("El otro dispositivo no confirmó la sincronización", exc_info=True)
            confirmed = False
        return Outcome(applied_local, applied_remote, identical, confirmed)

    # -- archivos de audio (tarea 8)
    def plan_files(self):
        """Compara los audios de los temas en los dos dispositivos. Devuelve un sync_files.FilesPlan."""
        files = getattr(self.store, "files", None)
        if files is None:
            return sync_files.FilesPlan()
        rels, skipped = sync_files.referenced(self.store.shared())
        if not rels:
            return sync_files.FilesPlan(skipped=skipped)
        reply = self._post("/files", {"rels": rels})
        remote = reply.get("files")
        if not isinstance(remote, dict):
            raise SyncError(502, "El otro dispositivo no ha dicho qué audios tiene")
        local = {}
        for rel in rels:
            try:
                local[rel] = files.describe(rel)
            except (ValueError, OSError):
                local[rel] = None
        return sync_files.make_plan(rels, local, remote, skipped)

    def copy_files(self, plan, progress=None, cancel=None):
        """Copia los audios que faltan, en los dos sentidos. `progress(hecho, total, ruta)` y `cancel()` opcionales.

        Un archivo que falla (ya existe, llegó dañado…) no para a los demás; un fallo de red o de disco sí.
        Nunca deja un archivo a medias, ni al cancelar.
        """
        files = self.store.files
        result = FilesResult(conflicts=list(plan.conflicts), missing=list(plan.missing), skipped=plan.skipped)
        if plan.pull and not files.has_space(plan.pull_bytes):
            raise SyncError(507, "No hay espacio suficiente en este dispositivo para copiar los audios")
        total, done, current = plan.pull_bytes + plan.push_bytes, [0], [""]

        def step(n):
            done[0] += n
            if progress:
                progress(done[0], total, current[0])

        for rel, size, sha in plan.pull:
            if cancel and cancel():
                result.cancelled = True
                return result
            current[0] = rel
            try:
                download = sync_net.open_download(self.address, self.port, rel, self._token)
                try:
                    if download.size != size:
                        raise ValueError("El tamaño no coincide con el anunciado")
                    files.receive(rel, size, sha, download.read, progress=step, cancel=cancel)
                finally:
                    download.close()
                result.pulled += 1
                result.bytes += size
            except sync_files.Cancelled:
                result.cancelled = True
                return result
            except (SyncError, ValueError, FileExistsError) as ex:
                result.failed.append((rel, str(ex)))
            except OSError as ex:
                result.failed.append((rel, str(ex)))
                result.interrupted = True
                return result
        for rel, size, sha in plan.push:
            if cancel and cancel():
                result.cancelled = True
                return result
            current[0] = rel
            try:
                handle, real_size = files.open_read(rel)
                try:
                    if real_size != size:
                        raise ValueError("El archivo ha cambiado desde que se comparó")

                    def read(n, handle=handle):
                        chunk = handle.read(n)
                        step(len(chunk))
                        return chunk

                    sync_net.upload(self.address, self.port, rel, sha, size, read, self._token, cancel=cancel)
                finally:
                    handle.close()
                result.pushed += 1
                result.bytes += size
            except InterruptedError:
                result.cancelled = True
                return result
            except (SyncError, ValueError, FileExistsError, FileNotFoundError) as ex:
                result.failed.append((rel, str(ex)))
            except OSError as ex:
                result.failed.append((rel, str(ex)))
                result.interrupted = True
                return result
        return result


@dataclass
class FilesResult:
    """Lo que ha pasado al copiar los audios."""
    pulled: int = 0                 # traídos del otro dispositivo
    pushed: int = 0                 # mandados al otro dispositivo
    bytes: int = 0
    failed: list = field(default_factory=list)       # [(ruta, motivo)]
    conflicts: list = field(default_factory=list)    # en los dos lados con contenido distinto: no se tocaron
    missing: list = field(default_factory=list)      # en ninguno de los dos
    skipped: int = 0                # rutas que no se pueden sincronizar
    cancelled: bool = False
    interrupted: bool = False       # se cortó la red o falló el disco
