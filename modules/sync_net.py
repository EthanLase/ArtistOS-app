"""Red local para sincronizar PC <-> móvil (ADR 0010, tarea 6). Solo librería estándar; sin interfaz ni datos de la app.

Un dispositivo **espera** (`HostServer`: HTTP en el puerto 8765 y un aviso UDP en el 8766) y el otro **busca**
(`discover`) y le habla (`request`). Reglas de seguridad, todas pensadas para una wifi de casa:

- Solo se acepta y solo se contacta con direcciones de la red local (privadas, de bucle o de enlace local).
- El que espera enseña un **código de 6 cifras**. Quien lo presenta en `/pair` recibe un token para esa sesión; sin
  token no se puede pedir ni enviar datos. Tras 5 códigos incorrectos se bloquea hasta abrir otra sesión.
- El tráfico va **sin cifrar** (ADR 0010): el código protege contra dispositivos que no lo conocen, no contra
  alguien que esté espiando la wifi. No usar en redes públicas.
- El que espera solo existe mientras alguien lo mantenga abierto: `stop()` lo apaga (idempotente).
- Las respuestas de error no cuentan detalles internos y nada de lo secreto (código, token) se anota en el log.
"""
import hmac
import http.client
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from modules import applog

_log = applog.get_logger("sync_net")

HTTP_PORT = 8765
DISCOVERY_PORT = 8766
DISCOVERY_PROBE = b"ARTISTOS-SYNC-DISCOVER 1"
TOKEN_HEADER = "X-ArtistOS-Token"
MAX_BODY = 64 * 1024 * 1024         # igual que el tope de importar un archivo
MAX_FILE = 1024 ** 3                # tope de un archivo de audio (igual que sync_files.MAX_FILE)
FILE_CHUNK = 256 * 1024
REL_HEADER = "X-ArtistOS-Rel"
SHA_HEADER = "X-ArtistOS-Sha256"
MAX_PAIR_ATTEMPTS = 5
REQUEST_TIMEOUT = 30                # segundos por petición, para que un cliente colgado no ocupe un hilo
_ROUTES = ("data", "commit", "confirm", "files")


class SyncError(Exception):
    """Un error que se le cuenta al otro dispositivo (y al usuario) con su código HTTP."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def new_code():
    return f"{secrets.randbelow(10 ** 6):06d}"


def is_lan(ip):
    """True si es una dirección de la red local, de este mismo equipo o de enlace local."""
    try:
        addr = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    return addr.is_loopback or addr.is_private or addr.is_link_local


def local_ips():
    """Direcciones IPv4 de este dispositivo en redes locales (la de la wifi primero)."""
    found = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))     # con UDP no se envía nada: solo elige la interfaz de salida
        found.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    ips = []
    for ip in found:
        if ip not in ips and not ip.startswith("127.") and not ip.startswith("169.254.") and is_lan(ip):
            ips.append(ip)
    ips.sort(key=lambda ip: not ip.startswith("192.168."))   # estable: la wifi doméstica delante de VPN y demás
    return ips


# ----------------------------------------------------------------- el que espera
class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # En Windows, SO_REUSEADDR deja que dos programas escuchen a la vez en el mismo puerto.
    allow_reuse_address = os.name != "nt"


class HostServer:
    """Espera a otro dispositivo. `handlers` ofrece hello(), data(body), commit(body) y confirm(body)."""

    def __init__(self, handlers, code=None, port=HTTP_PORT, discovery_port=DISCOVERY_PORT, bind="0.0.0.0",
                 on_event=None):
        self.handlers = handlers
        self.code = code or new_code()
        self.port = port
        self.discovery_port = discovery_port
        self.discovery = False           # True si el aviso UDP está funcionando
        self._bind = bind
        self._on_event = on_event
        self._failures = 0
        self._tokens = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._http = None
        self._udp = None
        self._threads = []

    @property
    def locked(self):
        return self._failures >= MAX_PAIR_ATTEMPTS

    def _event(self, name, **info):
        if self._on_event:
            try:
                self._on_event(name, info)
            except Exception:
                _log.warning("Falló el aviso de «%s» a la pantalla", name, exc_info=True)

    # -- emparejado
    def _pair(self, body):
        with self._lock:
            if self.locked:
                raise SyncError(429, "Demasiados intentos: cierra y vuelve a abrir la sincronización para tener otro código")
            code = body.get("code")
            if not isinstance(code, str) or not hmac.compare_digest(code.encode("utf-8"), self.code.encode("utf-8")):
                self._failures += 1
                locked = self.locked
                error = SyncError(403, "Código incorrecto")
            else:
                error = None
                token = secrets.token_hex(16)
                self._tokens = {token}       # un solo dispositivo emparejado a la vez
        if error:
            if locked:
                self._event("locked")
            raise error
        self._event("paired")
        return {"token": token}

    def _check_token(self, token):
        token = (token or "").encode("utf-8")
        with self._lock:
            ok = any(hmac.compare_digest(token, t.encode("utf-8")) for t in self._tokens)
        if not ok:
            raise SyncError(401, "Sin emparejar")

    # -- arranque y parada
    def start(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            timeout = REQUEST_TIMEOUT
            pending = 0                         # bytes del mensaje que quedan por leer

            def log_message(self, *args):       # nada de trazas con direcciones ni cabeceras
                pass

            def _read(self, n):
                chunk = self.rfile.read(min(n, self.pending))
                self.pending -= len(chunk)
                return chunk

            def _discard_pending(self):
                """Lee y tira lo que falte del mensaje antes de contestar un rechazo. Cerrar una conexión con
                datos sin leer hace que el sistema la corte, y el otro puede quedarse sin la respuesta (en
                Windows, WinError 10053). Más de MAX_BODY no se lee."""
                if self.pending > MAX_BODY:
                    self.close_connection = True
                    return
                try:
                    while self.pending and self._read(FILE_CHUNK):
                        pass
                except OSError:
                    self.close_connection = True

            def _send(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    # El otro dispositivo cortó antes de que le contestáramos (p. ej. canceló una copia)
                    self.close_connection = True

            def _json(self):
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    raise SyncError(411, "Falta la longitud del mensaje") from None
                if length < 0 or length > MAX_BODY:
                    self.close_connection = True
                    raise SyncError(413, "Mensaje demasiado grande")
                try:
                    body = json.loads(self._read(length).decode("utf-8"))
                except (ValueError, RecursionError):
                    raise SyncError(400, "El mensaje no es un JSON válido") from None
                if not isinstance(body, dict):
                    raise SyncError(400, "El mensaje debe ser un objeto JSON")
                return body

            def _send_file(self, opened):
                f, size = opened
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(size))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    sent = 0
                    while sent < size:
                        chunk = f.read(min(FILE_CHUNK, size - sent))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        sent += len(chunk)
                except OSError:
                    self.close_connection = True      # el otro cortó la descarga (cancelar, wifi): nada más que hacer
                finally:
                    f.close()

            def _receive_file(self):
                try:
                    size = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    raise SyncError(411, "Falta la longitud del archivo") from None
                if not 0 < size <= MAX_FILE:
                    self.close_connection = True
                    raise SyncError(413, "Archivo demasiado grande")
                rel = urllib.parse.unquote(self.headers.get(REL_HEADER, ""))
                return outer.handlers.file_receive(rel, self.headers.get(SHA_HEADER, ""), size, self._read)

            def _route(self, method):
                try:
                    self.pending = max(int(self.headers.get("Content-Length", "")), 0)
                except ValueError:
                    self.pending = 0
                try:
                    if not is_lan(self.client_address[0]):
                        raise SyncError(403, "Solo se acepta la red local")
                    path = self.path.split("?", 1)[0]
                    name = path.strip("/")
                    if method == "GET" and name == "hello":
                        result = outer.handlers.hello()
                    elif method == "POST" and name == "pair":
                        result = outer._pair(self._json())
                    elif method == "POST" and name in _ROUTES:
                        outer._check_token(self.headers.get(TOKEN_HEADER))
                        result = getattr(outer.handlers, name)(self._json())
                    elif method == "POST" and name == "file/get":
                        outer._check_token(self.headers.get(TOKEN_HEADER))
                        self._send_file(outer.handlers.file_open(self._json()))
                        return
                    elif method == "POST" and name == "file/put":
                        outer._check_token(self.headers.get(TOKEN_HEADER))
                        result = self._receive_file()
                    else:
                        raise SyncError(404, "No existe")
                    self._send(200, result)
                except SyncError as ex:
                    self._discard_pending()
                    self._send(ex.status, {"error": ex.message})
                except Exception:
                    _log.warning("Falló una petición de sincronización", exc_info=True)
                    self._send(500, {"error": "Error interno"})

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

        self._http = _Server((self._bind, self.port), Handler)
        self.port = self._http.server_address[1]
        # poll_interval corto: shutdown() espera un turno del bucle y parar no debe tardar medio segundo
        self._threads.append(threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.05},
                                              daemon=True))
        self._start_discovery()
        for t in self._threads:
            t.start()
        return self

    def _start_discovery(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((self._bind, self.discovery_port))
        except OSError:
            # Puerto ocupado (otra instancia, cortafuegos): se puede sincronizar igual escribiendo la dirección
            sock.close()
            _log.warning("No se pudo abrir el aviso de descubrimiento en el puerto %s", self.discovery_port,
                         exc_info=True)
            return
        sock.settimeout(0.1)
        self._udp = sock
        self.discovery = True
        self._threads.append(threading.Thread(target=self._serve_discovery, args=(sock,), daemon=True))

    def _serve_discovery(self, sock):
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                break
            if data != DISCOVERY_PROBE or not is_lan(addr[0]):
                continue
            try:
                info = dict(self.handlers.hello())
                info["port"] = self.port
                sock.sendto(json.dumps(info, ensure_ascii=False).encode("utf-8"), addr)
            except Exception:
                _log.debug("No se pudo responder a un aviso de descubrimiento", exc_info=True)

    def stop(self):
        """Apaga el servidor y libera los puertos. Se puede llamar varias veces."""
        self._stop.set()
        http, self._http = self._http, None
        udp, self._udp = self._udp, None
        self.discovery = False
        with self._lock:
            self._tokens = set()
        if http:
            http.shutdown()
            http.server_close()
        if udp:
            try:
                udp.close()
            except OSError:
                pass
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2)
        self._threads.clear()


# ----------------------------------------------------------------- el que busca
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):     # no seguir redirecciones: se llevarían el token a otro sitio
        return None


def check_target(host, port):
    """Devuelve (IP, puerto) o lanza ValueError si no es una dirección de la red local."""
    try:
        ip = ipaddress.ip_address(str(host).strip())
    except ValueError:
        raise ValueError("La dirección no es una IP válida") from None
    if not is_lan(ip):
        raise ValueError("Solo se puede sincronizar con dispositivos de la red local")
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise ValueError("Puerto no válido") from None
    if not 1 <= port <= 65535:
        raise ValueError("Puerto fuera de rango")
    return ip, port


def request(host, port, path, body=None, token=None, timeout=REQUEST_TIMEOUT):
    """GET (sin cuerpo) o POST (con `body`, un dict) al otro dispositivo. Devuelve la respuesta como dict.

    Lanza SyncError si el otro lado responde con un error, ValueError si la dirección no es de la red local y
    OSError si no se puede conectar.
    """
    ip, port = check_target(host, port)
    addr = f"[{ip}]" if ip.version == 6 else str(ip)
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers[TOKEN_HEADER] = token
    req = urllib.request.Request(f"http://{addr}:{port}{path}", data=data, headers=headers,
                                 method="POST" if body is not None else "GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_BODY + 1)
    except urllib.error.HTTPError as ex:
        try:
            message = json.loads(ex.read(10000).decode("utf-8"))["error"]
        except Exception:
            message = f"Error {ex.code}"
        finally:
            ex.close()      # si no, la conexión queda abierta hasta que el recolector la limpie
        raise SyncError(ex.code, str(message)) from None
    if len(raw) > MAX_BODY:
        raise SyncError(502, "Respuesta demasiado grande")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise SyncError(502, "El otro dispositivo no ha respondido como ArtistOS") from None
    if not isinstance(result, dict):
        raise SyncError(502, "El otro dispositivo no ha respondido como ArtistOS")
    return result


def pair(host, port, code):
    """Presenta el código y devuelve el token de la sesión."""
    token = request(host, port, "/pair", {"code": str(code).strip()}).get("token")
    if not isinstance(token, str) or not token:
        raise SyncError(502, "El otro dispositivo no ha dado un token")
    return token


def discover(timeout=2.0, port=DISCOVERY_PORT, targets=None):
    """Busca dispositivos ArtistOS que estén esperando. Devuelve [{ip, port, device_id, label, schema_version}].

    Manda un aviso UDP a la red local (por difusión general y a la difusión de cada red /24 de este
    dispositivo) y recoge las respuestas durante `timeout` segundos. No guarda nada: la dirección se
    vuelve a buscar cada vez, porque la del otro dispositivo cambia.
    """
    if targets is None:
        targets = ["255.255.255.255"]
        for ip in local_ips():
            targets.append(ip.rsplit(".", 1)[0] + ".255")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.3)
    found = {}
    try:
        sock.bind(("", 0))
        for target in targets:
            try:
                sock.sendto(DISCOVERY_PROBE, (target, port))
            except OSError:
                _log.debug("No se pudo avisar a %s", target, exc_info=True)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not is_lan(addr[0]):
                continue
            try:
                info = json.loads(data.decode("utf-8"))
                if info.get("app") != "ArtistOS" or not isinstance(info.get("device_id"), str):
                    continue
                entry = {"ip": addr[0], "port": int(info["port"]), "device_id": info["device_id"][:64],
                         "label": str(info.get("label", ""))[:40], "schema_version": info.get("schema_version")}
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if 1 <= entry["port"] <= 65535:
                found[(entry["ip"], entry["device_id"])] = entry
    finally:
        sock.close()
    return list(found.values())


def _connect(host, port, timeout):
    ip, port = check_target(host, port)
    return http.client.HTTPConnection(str(ip), port, timeout=timeout)


def _fail(resp):
    """SyncError con el mensaje que mandó el otro lado a partir de una respuesta de error."""
    try:
        message = json.loads(resp.read(10000).decode("utf-8"))["error"]
    except Exception:
        message = f"Error {resp.status}"
    return SyncError(resp.status, str(message))


class Download:
    """Un archivo que se está recibiendo: `read(n)` como un archivo y `size`. Cerrar al terminar."""

    def __init__(self, conn, resp, size):
        self._conn, self._resp, self.size = conn, resp, size

    def read(self, n):
        return self._resp.read(n)

    def close(self):
        self._conn.close()


def open_download(host, port, rel, token, timeout=REQUEST_TIMEOUT):
    """Pide un archivo al otro dispositivo. Devuelve un Download; SyncError si no lo da."""
    conn = _connect(host, port, timeout)
    try:
        body = json.dumps({"rel": rel}, ensure_ascii=False).encode("utf-8")
        conn.request("POST", "/file/get", body, {"Content-Type": "application/json; charset=utf-8",
                                                 TOKEN_HEADER: token})
        resp = conn.getresponse()
        if resp.status != 200:
            raise _fail(resp)
        try:
            size = int(resp.getheader("Content-Length", ""))
        except ValueError:
            raise SyncError(502, "El otro dispositivo no ha dicho el tamaño del archivo") from None
        if not 0 < size <= MAX_FILE:
            raise SyncError(502, "Tamaño de archivo no válido")
        return Download(conn, resp, size)
    except BaseException:
        conn.close()
        raise


def upload(host, port, rel, sha256, size, read, token, timeout=REQUEST_TIMEOUT, cancel=None):
    """Manda un archivo al otro dispositivo leyéndolo con `read(n)`. Devuelve su respuesta (un dict).

    `cancel()` se consulta entre trozos: si devuelve True se corta la conexión y el otro lado descarta lo recibido.
    """
    conn = _connect(host, port, timeout)
    try:
        conn.putrequest("POST", "/file/put")
        conn.putheader(TOKEN_HEADER, token)
        conn.putheader(REL_HEADER, urllib.parse.quote(rel))
        conn.putheader(SHA_HEADER, sha256)
        conn.putheader("Content-Type", "application/octet-stream")
        conn.putheader("Content-Length", str(size))
        conn.endheaders()
        sent = 0
        while sent < size:
            if cancel and cancel():
                raise InterruptedError("cancelado")
            chunk = read(min(FILE_CHUNK, size - sent))
            if not chunk:
                raise SyncError(500, "El archivo cambió mientras se mandaba")
            conn.send(chunk)
            sent += len(chunk)
        resp = conn.getresponse()
        if resp.status != 200:
            raise _fail(resp)
        result = json.loads(resp.read(MAX_BODY).decode("utf-8"))
        return result if isinstance(result, dict) else {}
    finally:
        conn.close()
