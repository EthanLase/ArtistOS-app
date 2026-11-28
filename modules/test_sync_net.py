"""Pruebas de la red de sincronización (ADR 0010, tarea 6). Todo ocurre en 127.0.0.1: no tocan la red real.

Que pasen NO prueba que el móvil y el PC se alcancen (eso se vio con el prototipo de la tarea 1) ni que el
aviso UDP de descubrimiento llegue entre dos equipos reales: eso solo se puede comprobar con los dos.
"""
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(tempfile.mkdtemp(), "store")

from modules import sync_net as net  # noqa: E402

LOGGER = "artistos.sync_net"
LO = "127.0.0.1"


class Handlers:
    """Lo que contesta el que espera, simplificado."""

    def __init__(self):
        self.calls = []

    def hello(self):
        return {"app": "ArtistOS", "device_id": "dev_host", "label": "PC", "schema_version": 2}

    def data(self, body):
        self.calls.append(("data", body))
        return {"hola": body.get("x")}

    def commit(self, body):
        raise RuntimeError("detalle interno secreto")

    def confirm(self, body):
        raise net.SyncError(409, "nada pendiente")


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((LO, 0))
    port = s.getsockname()[1]
    s.close()
    return port


class NetTest(unittest.TestCase):
    def setUp(self):
        self.handlers = Handlers()
        self.events = []
        self.dport = free_udp_port()
        self.host = net.HostServer(self.handlers, code="123456", port=0, discovery_port=self.dport, bind=LO,
                                   on_event=lambda name, info: self.events.append(name)).start()
        self.addCleanup(self.host.stop)

    def raw(self, path, data=b"", headers=None, method="POST"):
        """Petición sin pasar por `request`, para mandar cosas que el cliente nunca mandaría."""
        req = urllib.request.Request(f"http://{LO}:{self.host.port}{path}", data=data, headers=headers or {},
                                     method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            with ex:
                return ex.code, json.loads(ex.read())

    def status(self, fn, *args, **kw):
        with self.assertRaises(net.SyncError) as ctx:
            fn(*args, **kw)
        return ctx.exception.status

    # ---------------------------------------------------------------- acceso
    def test_hello_se_puede_pedir_sin_codigo_y_solo_dice_quien_es(self):
        info = net.request(LO, self.host.port, "/hello")
        self.assertEqual(info, {"app": "ArtistOS", "device_id": "dev_host", "label": "PC", "schema_version": 2})

    def test_sin_token_no_se_puede_pedir_ni_mandar_nada(self):
        for path in ("/data", "/commit", "/confirm"):
            self.assertEqual(self.status(net.request, LO, self.host.port, path, {"x": 1}), 401)
        self.assertEqual(self.status(net.request, LO, self.host.port, "/data", {"x": 1}, token="inventado"), 401)
        self.assertEqual(self.handlers.calls, [])

    def test_un_rechazo_espera_a_que_llegue_el_mensaje_antes_de_contestar(self):
        """Si el servidor contesta y cierra sin haber leído el mensaje, el sistema puede cortar la conexión y el
        que llama se queda sin el 401 (visto en Windows en el CI: WinError 10053). Aquí el mensaje sale tarde a
        propósito, para que no dependa de la suerte."""
        body = b'{"peer": "dev_X"}'
        for path, status in (("/data", 401), ("/commit", 401), ("/file/put", 401), ("/no_existe", 404)):
            with self.subTest(path=path), socket.create_connection((LO, self.host.port), timeout=5) as s:
                s.sendall(self.head(path, len(body)))
                s.settimeout(0.3)
                with self.assertRaises(socket.timeout):     # aún falta el mensaje: ni contesta ni cierra
                    s.recv(1)
                s.settimeout(5)
                s.sendall(body)
                self.assertEqual(self.reply_status(s), status)
        self.assertEqual(self.handlers.calls, [])

    def test_un_rechazo_no_espera_un_mensaje_mas_grande_que_el_limite(self):
        original, net.MAX_BODY = net.MAX_BODY, 100
        self.addCleanup(setattr, net, "MAX_BODY", original)
        with socket.create_connection((LO, self.host.port), timeout=5) as s:
            s.sendall(self.head("/data", 101))              # lo anuncia y no lo manda nunca
            self.assertEqual(self.reply_status(s), 401)

    @staticmethod
    def head(path, length):
        return f"POST {path} HTTP/1.1\r\nHost: {LO}\r\nContent-Length: {length}\r\n\r\n".encode("ascii")

    @staticmethod
    def reply_status(sock):
        reply = b""
        while chunk := sock.recv(4096):
            reply += chunk
        return int(reply.split(b" ", 2)[1])

    def test_con_el_codigo_correcto_se_obtiene_un_token_que_abre_las_rutas(self):
        token = net.pair(LO, self.host.port, "123456")
        self.assertRegex(token, r"^[0-9a-f]{32}$")
        self.assertEqual(net.request(LO, self.host.port, "/data", {"x": 7}, token=token), {"hola": 7})
        self.assertEqual(self.events, ["paired"])

    def test_el_codigo_se_acepta_con_espacios_y_el_incorrecto_se_rechaza(self):
        net.pair(LO, self.host.port, " 123456 ")
        for bad in ("000000", "12345", "1234567", "", "abcdef"):
            self.assertEqual(self.status(net.pair, LO, self.host.port, bad), 403)

    def test_codigo_que_no_es_texto_o_falta(self):
        for body in ({}, {"code": 123456}, {"code": None}, {"code": ["123456"]}):
            self.assertEqual(self.raw("/pair", json.dumps(body).encode(),
                                      {"Content-Length": str(len(json.dumps(body)))})[0], 403)

    def test_tras_cinco_fallos_se_bloquea_incluso_con_el_codigo_bueno(self):
        for _ in range(net.MAX_PAIR_ATTEMPTS):
            self.assertEqual(self.status(net.pair, LO, self.host.port, "000000"), 403)
        self.assertTrue(self.host.locked)
        self.assertEqual(self.events.count("locked"), 1)
        self.assertEqual(self.status(net.pair, LO, self.host.port, "123456"), 429)

    def test_un_nuevo_emparejado_invalida_el_token_anterior(self):
        first = net.pair(LO, self.host.port, "123456")
        second = net.pair(LO, self.host.port, "123456")
        self.assertEqual(self.status(net.request, LO, self.host.port, "/data", {}, token=first), 401)
        net.request(LO, self.host.port, "/data", {}, token=second)

    def test_el_codigo_nuevo_tiene_seis_cifras_y_no_se_repite_siempre(self):
        codes = {net.new_code() for _ in range(50)}
        self.assertTrue(all(len(c) == 6 and c.isdigit() for c in codes))
        self.assertGreater(len(codes), 40)

    # ---------------------------------------------------------------- mensajes
    def test_mensajes_mal_formados(self):
        token = net.pair(LO, self.host.port, "123456")
        auth = {net.TOKEN_HEADER: token}
        body = b"{no es json"
        self.assertEqual(self.raw("/data", body, {**auth, "Content-Length": str(len(body))})[0], 400)
        body = b"[1, 2]"
        self.assertEqual(self.raw("/data", body, {**auth, "Content-Length": str(len(body))})[0], 400)
        # Sin cuerpo: con una longitud ilegible no se sabe cuánto habría que leer antes de contestar
        self.assertEqual(self.raw("/data", b"", {**auth, "Content-Length": "abc"})[0], 411)
        self.assertEqual(self.raw("/no_existe", b"{}", {**auth, "Content-Length": "2"})[0], 404)
        self.assertEqual(self.raw("/data", method="GET")[0], 404)       # /data solo por POST

    def test_un_mensaje_demasiado_grande_se_rechaza_sin_leerlo(self):
        token = net.pair(LO, self.host.port, "123456")
        original, net.MAX_BODY = net.MAX_BODY, 100
        self.addCleanup(setattr, net, "MAX_BODY", original)
        status, _ = self.raw("/data", b"", {net.TOKEN_HEADER: token, "Content-Length": "101"})
        self.assertEqual(status, 413)

    def test_un_error_interno_no_cuenta_detalles(self):
        token = net.pair(LO, self.host.port, "123456")
        with self.assertLogs(LOGGER, level="WARNING"):
            with self.assertRaises(net.SyncError) as ctx:
                net.request(LO, self.host.port, "/commit", {}, token=token)
        self.assertEqual((ctx.exception.status, ctx.exception.message), (500, "Error interno"))

    def test_un_error_de_negocio_llega_con_su_codigo_y_su_mensaje(self):
        token = net.pair(LO, self.host.port, "123456")
        with self.assertRaises(net.SyncError) as ctx:
            net.request(LO, self.host.port, "/confirm", {}, token=token)
        self.assertEqual((ctx.exception.status, ctx.exception.message), (409, "nada pendiente"))

    def test_las_respuestas_no_se_guardan_en_cache(self):
        with urllib.request.urlopen(f"http://{LO}:{self.host.port}/hello", timeout=5) as resp:
            self.assertEqual(resp.headers["Cache-Control"], "no-store")

    # ---------------------------------------------------------------- red local
    def test_solo_direcciones_de_la_red_local(self):
        for ip in ("127.0.0.1", "192.168.1.20", "10.0.0.5", "172.16.4.2", "169.254.3.3", "::1", "fd00::1"):
            self.assertTrue(net.is_lan(ip), ip)
        for ip in ("8.8.8.8", "1.1.1.1", "100.64.0.1", "2a00:1450::1", "no es una ip", "", None):
            self.assertFalse(net.is_lan(ip), ip)

    def test_el_cliente_no_se_conecta_a_direcciones_que_no_son_de_la_red_local(self):
        for host in ("8.8.8.8", "ejemplo.com", "", None, "127.0.0.1/ruta", "192.168.1.1:80@otro"):
            with self.assertRaises(ValueError, msg=repr(host)):
                net.request(host, 8765, "/hello")
        for port in ("abc", 0, 70000, None):
            with self.assertRaises(ValueError, msg=repr(port)):
                net.request(LO, port, "/hello")

    def test_no_se_siguen_redirecciones(self):
        import http.server
        import threading

        class Redirect(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "http://8.8.8.8/")
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer((LO, 0), Redirect)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with self.assertRaises(net.SyncError) as ctx:
            net.request(LO, srv.server_address[1], "/hello", token="secreto")
        self.assertEqual(ctx.exception.status, 302)

    def test_una_respuesta_que_no_es_de_artistos_se_rechaza(self):
        import http.server
        import threading

        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b"<html>hola</html>"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer((LO, 0), Other)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertEqual(self.status(net.request, LO, srv.server_address[1], "/hello"), 502)

    # ---------------------------------------------------------------- parar
    def test_parar_libera_el_puerto_deja_de_contestar_y_se_puede_repetir(self):
        port = self.host.port
        self.host.stop()
        self.host.stop()                                   # idempotente
        with self.assertRaises(OSError):
            net.request(LO, port, "/hello", timeout=2)
        again = net.HostServer(Handlers(), port=port, discovery_port=self.dport, bind=LO).start()
        self.addCleanup(again.stop)
        self.assertEqual(again.port, port)
        self.assertTrue(again.discovery)

    def test_parar_borra_los_tokens(self):
        token = net.pair(LO, self.host.port, "123456")
        self.host.stop()
        self.assertEqual(self.host._tokens, set())
        self.assertTrue(token)

    def test_parar_un_servidor_que_no_llego_a_arrancar(self):
        net.HostServer(Handlers(), port=0, bind=LO).stop()

    def test_puerto_ocupado_lanza_oserror(self):
        with self.assertRaises(OSError):
            net.HostServer(Handlers(), port=self.host.port, discovery_port=free_udp_port(), bind=LO).start()

    # ---------------------------------------------------------------- descubrimiento
    def test_se_encuentra_al_que_espera_y_se_ve_quien_es(self):
        self.assertTrue(self.host.discovery)
        found = net.discover(timeout=1.0, port=self.dport, targets=[LO])
        self.assertEqual(found, [{"ip": LO, "port": self.host.port, "device_id": "dev_host", "label": "PC",
                                  "schema_version": 2}])

    def test_nada_que_encontrar_si_no_hay_nadie_esperando(self):
        self.host.stop()
        self.assertEqual(net.discover(timeout=0.6, port=self.dport, targets=[LO]), [])

    def test_el_aviso_solo_responde_a_la_contrasena_exacta(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.8)
        self.addCleanup(s.close)
        for junk in (b"hola", b"", net.DISCOVERY_PROBE + b"x", net.DISCOVERY_PROBE.lower()):
            s.sendto(junk, (LO, self.dport))
        with self.assertRaises(socket.timeout):
            s.recvfrom(4096)

    def test_si_el_puerto_de_aviso_esta_ocupado_se_puede_sincronizar_igual(self):
        busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        busy.bind((LO, 0))
        self.addCleanup(busy.close)
        with self.assertLogs(LOGGER, level="WARNING"):
            host = net.HostServer(Handlers(), port=0, discovery_port=busy.getsockname()[1], bind=LO).start()
        self.addCleanup(host.stop)
        self.assertFalse(host.discovery)
        self.assertEqual(net.request(LO, host.port, "/hello")["app"], "ArtistOS")

    def test_respuestas_de_descubrimiento_raras_se_ignoran(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind((LO, 0))
        self.addCleanup(probe.close)
        port = probe.getsockname()[1]
        import threading

        def liar():
            data, addr = probe.recvfrom(256)
            for reply in (b"no es json", b"[1]", b'{"app": "Otra"}', b'{"app": "ArtistOS"}',
                          b'{"app": "ArtistOS", "device_id": "d", "port": "x"}',
                          b'{"app": "ArtistOS", "device_id": "d", "port": 99999}',
                          b'{"app": "ArtistOS", "device_id": "bueno", "port": 8765, "label": "' + b"x" * 100 + b'"}'):
                probe.sendto(reply, addr)

        t = threading.Thread(target=liar, daemon=True)
        t.start()
        found = net.discover(timeout=1.0, port=port, targets=[LO])
        self.assertEqual([(f["device_id"], len(f["label"])) for f in found], [("bueno", 40)])

    def test_local_ips_solo_devuelve_direcciones_de_red_local(self):
        for ip in net.local_ips():
            socket.inet_aton(ip)
            self.assertTrue(net.is_lan(ip))
            self.assertFalse(ip.startswith(("127.", "169.254.")))


if __name__ == "__main__":
    unittest.main()
