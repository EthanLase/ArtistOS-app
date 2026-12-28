"""Pruebas de la pantalla «Sincronizar» (ADR 0010, tarea 7) con Flet simulado.

La interfaz es la de `fake_flet`, no la de Flet real; el resto es de verdad: el servidor (HostSession) escucha en
127.0.0.1 y el lado cliente usa `data_store` en una carpeta temporal. Nunca se lee ni se escribe el
artist_os_data.json real. Que pasen NO prueba cómo se ve ni cómo se maneja en el PC o el móvil.
"""
import json
import os
import socket
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()
ft.PagePlatform = ft.FilePickerFileType = fake_flet._Names()  # enums que fake_flet no trae

from modules import data_store as ds  # noqa: E402
from modules import sync_net as net  # noqa: E402
from modules import sync_session as ss  # noqa: E402
from modules import sync_ui  # noqa: E402
from modules.test_sync_merge import start, track  # noqa: E402
from modules.test_sync_session import MemoryStore, free_udp_port  # noqa: E402

LO = "127.0.0.1"
CODE = "123456"


class Page:
    def __init__(self, platform="WINDOWS"):
        self.overlay, self.opened, self.routes = [], [], []
        self.data = {"cleanups": []}
        self.width, self.height = 360, 800
        self.route, self.platform, self.on_resized = "/sync", platform, None

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        pass

    def go(self, route):
        self.routes.append(route)


def walk(ctl):
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    for attr in ("content", "title", "leading", "label"):
        yield from walk(ctl.__dict__.get(attr))
    for attr in ("controls", "actions"):
        for child in ctl.__dict__.get(attr) or []:
            yield from walk(child)


class UiBase(unittest.TestCase):
    def setUp(self):
        self._saved = (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR, sync_ui._spawn,
                       ss.HostSession, net.discover)
        self.dir = tempfile.mkdtemp(dir=TMP)
        ds.BASE_DIR = self.dir
        ds.DATA_FILE = os.path.join(self.dir, "artist_os_data.json")
        ds.BUNDLED_FILE = ds.DATA_FILE
        ds.MUSIC_DIR = os.path.join(self.dir, "Proyectos")
        ds._cache = None
        ds.STATE.clear()
        ds.STATE["project_id"] = None
        sync_ui._spawn = lambda fn: fn()                 # sin hilos: la prueba es determinista
        self.addCleanup(self.restore)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(start(), f)
        ds.get_data()
        self.remote = MemoryStore("PC", ds.shared_data())       # los mismos datos, ya normalizados
        self.host = None
        self.events = []

    def restore(self):
        (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR, sync_ui._spawn,
         ss.HostSession, net.discover) = self._saved
        ds._cache = None
        if self.host:
            self.host.stop()

    # -- el otro dispositivo
    def open_host(self, store=None):
        self.host = self._saved[5](store or self.remote, label="PC", port=0, discovery_port=free_udp_port(),
                                   bind=LO, code=CODE).start()
        return self.host

    def baseline(self):
        """Primera sincronización sin cambios, hecha directamente: los dos recuerdan el mismo punto de partida."""
        session = ss.ClientSession(ss.DataStoreAdapter(), LO, self.host.port, CODE)
        session.connect()
        session.commit()

    # -- la pantalla
    def build(self, platform="WINDOWS"):
        self.page = Page(platform)
        self.view = sync_ui.build_sync_view(self.page)
        return self.view

    def controls(self):
        return list(walk(self.view))

    def kind(self, name):
        return [c for c in self.controls() if type(c).__name__ == name]

    def texts(self):
        return [c.value for c in self.kind("Text")]

    def has_text(self, fragment):
        return any(fragment in (t or "") for t in self.texts())

    def button(self, label):
        for c in self.controls():
            if type(c).__name__ in ("ElevatedButton", "OutlinedButton", "TextButton") and c.args and c.args[0] == label:
                return c
        raise AssertionError(f"No hay botón «{label}»: {[c.args[0] for c in self.controls() if c.args and isinstance(c.args[0], str) and 'Button' in type(c).__name__]}")

    def fields(self):
        return {c.hint_text: c for c in self.kind("TextField")}

    def connect(self, address=LO, code=CODE, port=None):
        """Busca (sin red), elige el dispositivo encontrado y conecta."""
        found = [{"ip": address, "port": port or self.host.port, "device_id": "dev_PC", "label": "PC",
                  "schema_version": ds.SCHEMA_VERSION}]
        net.discover = lambda timeout=2.5: found
        labels = [c.args[0] for c in self.controls() if c.args and isinstance(c.args[0], str)]
        self.button("Buscar el otro dispositivo" if "Buscar el otro dispositivo" in labels else "Volver a buscar")             .on_click(None)
        self.button(f"PC · {address}").on_click(None)
        self.fields()["Código de 6 cifras"].value = code
        self.button("Conectar").on_click(None)


class KeepAwakeTest(UiBase):
    def test_the_screen_stays_on_while_the_view_is_open(self):
        """Tarea 5 del móvil: con la pantalla apagada Android corta la red y la copia de audios falla."""
        calls = []
        page = Page("android")
        page.data["native_audio"] = type("A", (), {"keep_awake": lambda self, on: calls.append(on)})()
        sync_ui.build_sync_view(page)
        self.assertEqual(calls, [True])
        for fn in page.data["cleanups"]:
            fn()
        self.assertEqual(calls, [True, False])

    def test_on_the_pc_nothing_is_asked(self):
        self.build()                                     # sin audio nativo: no falla
        for fn in self.page.data["cleanups"]:
            fn()


class MenuYEsperaTest(UiBase):
    def use_factory(self, cls=None):
        """Que la pantalla abra servidores en 127.0.0.1 y con puertos libres, y anotarlos."""
        real = cls or self._saved[5]

        def factory(store, label="", on_event=None):
            host = real(store, label=label, port=0, discovery_port=free_udp_port(), bind=LO, code=CODE,
                        on_event=on_event)
            self.created.append(host)
            self.events.append(on_event)
            return host

        ss.HostSession = factory

    def setUp(self):
        super().setUp()
        self.created = []
        self.addCleanup(lambda: [h.stop() for h in self.created])

    def test_el_menu_ofrece_los_dos_papeles_y_avisa_de_que_no_va_cifrado(self):
        self.build()
        self.assertTrue(self.has_text("Este dispositivo espera"))
        self.assertTrue(self.has_text("Este dispositivo busca"))
        self.assertTrue(self.has_text("sin cifrar"))
        self.button("Esperar al otro dispositivo")
        self.button("Buscar el otro dispositivo")

    def test_esperar_ensena_el_codigo_la_direccion_y_el_estado(self):
        self.use_factory()
        real_ips, net.local_ips = net.local_ips, lambda: ["192.168.1.20"]
        self.addCleanup(setattr, net, "local_ips", real_ips)
        self.build()
        self.button("Esperar al otro dispositivo").on_click(None)
        host = self.created[-1]
        self.assertIn("123 456", self.texts())
        self.assertTrue(self.has_text(f"192.168.1.20   (puerto {host.port})"))
        self.assertTrue(self.has_text("Esperando al otro dispositivo"))
        self.assertTrue(self.has_text("red Privada"))          # el aviso del cortafuegos de Windows
        on_event = self.events[-1]
        on_event("paired", {})
        self.assertTrue(self.has_text("emparejado"))
        on_event("locked", {})
        self.assertTrue(self.has_text("bloqueada"))
        on_event("synced", {})
        self.assertTrue(self.has_text("Sincronizado. Si el otro dispositivo va a copiar audios"))
        # Parar vuelve al menú y apaga el servidor
        self.button("Parar").on_click(None)
        self.button("Esperar al otro dispositivo")
        with self.assertRaises(OSError):
            net.request(LO, host.port, "/hello", timeout=2)

    def test_si_otro_dispositivo_sincroniza_con_el_que_espera_sus_datos_cambian(self):
        self.use_factory()
        self.build()
        self.button("Esperar al otro dispositivo").on_click(None)
        host = self.created[-1]
        first = ss.ClientSession(self.remote, LO, host.port, CODE)         # primera vez: fija la base común
        first.connect()
        first.commit()
        track(ds.get_data(), "track_1")["lyrics"] = "escrita aquí"
        ds.save_data()
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        client = ss.ClientSession(self.remote, LO, host.port, CODE)       # el otro dispositivo busca
        client.connect()
        self.assertEqual(client.commit(), ss.Outcome(True, True, True, True))
        self.assertIn("cont_pc", [c["id"] for c in ds.get_data()["contacts"]])
        self.assertTrue(self.has_text("Sincronizado. Si el otro dispositivo va a copiar audios"))

    def test_al_salir_de_la_pantalla_el_servidor_se_apaga(self):
        self.use_factory()
        self.build()
        self.button("Esperar al otro dispositivo").on_click(None)
        port = self.created[-1].port
        for fn in self.page.data["cleanups"]:
            fn()
        with self.assertRaises(OSError):
            net.request(LO, port, "/hello", timeout=2)
        for fn in self.page.data["cleanups"]:       # repetirlo no da error
            fn()

    def test_si_no_se_puede_abrir_se_explica_y_se_vuelve_al_menu(self):
        def boom(store, label="", on_event=None):
            raise OSError("puerto ocupado")

        ss.HostSession = boom
        self.build()
        with self.assertLogs("artistos.sync_ui", level="WARNING"):
            self.button("Esperar al otro dispositivo").on_click(None)
        self.assertTrue(self.has_text("No se pudo abrir la sincronización"))
        self.button("Esperar al otro dispositivo")

    def test_el_aviso_automatico_ausente_se_dice(self):
        class NoDiscovery(self._saved[5]):
            def start(self):
                super().start()
                self.server.discovery = False
                return self

        self.use_factory(NoDiscovery)
        self.build()
        self.button("Esperar al otro dispositivo").on_click(None)
        self.assertTrue(self.has_text("aviso automático no está disponible"))

    def test_en_el_movil_el_servidor_se_presenta_como_movil(self):
        self.use_factory()
        self.build(platform="ANDROID")
        self.button("Esperar al otro dispositivo").on_click(None)
        self.assertEqual(self.created[-1].handlers.hello()["label"], "Móvil")
        self.assertFalse(self.has_text("red Privada"))         # eso es cosa de Windows, no del móvil


class BuscarYConectarTest(UiBase):
    def setUp(self):
        super().setUp()
        self.open_host()

    def test_se_encuentra_al_otro_y_se_elige_de_la_lista(self):
        self.build()
        net.discover = lambda timeout=2.5: [{"ip": LO, "port": self.host.port, "device_id": "d", "label": "PC",
                                             "schema_version": 2}]
        self.button("Buscar el otro dispositivo").on_click(None)
        self.assertTrue(self.has_text("Encontrado"))
        self.button(f"PC · {LO}").on_click(None)
        self.assertEqual(self.fields()["Dirección del otro dispositivo"].value, LO)

    def test_si_no_se_encuentra_a_nadie_se_dice_y_se_puede_escribir_la_direccion(self):
        self.build()
        net.discover = lambda timeout=2.5: []
        self.button("Buscar el otro dispositivo").on_click(None)
        self.assertTrue(self.has_text("No se encontró ninguno"))
        self.fields()["Dirección del otro dispositivo"].value = LO
        self.fields()["Código de 6 cifras"].value = CODE
        # Al puerto «normal», que aquí es uno libre: no depende de que haya otra ArtistOS abierta en el equipo
        spare = socket.socket()
        spare.bind((LO, 0))
        free_port = spare.getsockname()[1]
        spare.close()
        real_port, net.HTTP_PORT = net.HTTP_PORT, free_port
        self.addCleanup(setattr, net, "HTTP_PORT", real_port)
        self.button("Conectar").on_click(None)
        self.assertTrue(self.has_text(f"No se pudo conectar con {LO}"))

    def test_sin_direccion_o_con_un_codigo_que_no_son_seis_cifras_no_se_conecta(self):
        self.build()
        net.discover = lambda timeout=2.5: []
        self.button("Buscar el otro dispositivo").on_click(None)
        for address, code in (("", CODE), (LO, ""), (LO, "123"), (LO, "abcdef"), (LO, "1234567")):
            self.fields()["Dirección del otro dispositivo"].value = address
            self.fields()["Código de 6 cifras"].value = code
            self.button("Conectar").on_click(None)
            self.assertTrue(self.has_text("código de 6 cifras"), (address, code))
        self.assertEqual(self.events, [])

    def test_un_codigo_incorrecto_se_explica_y_se_conservan_los_campos(self):
        self.build()
        self.connect(code="000000")
        self.assertTrue(self.has_text("Código incorrecto"))
        self.assertEqual(self.fields()["Dirección del otro dispositivo"].value, LO)
        self.assertEqual(self.fields()["Código de 6 cifras"].value, "000000")
        self.button("Conectar")

    def test_tras_demasiados_intentos_se_explica_el_bloqueo(self):
        self.build()
        for _ in range(net.MAX_PAIR_ATTEMPTS):
            self.connect(code="000000")
        self.connect(code=CODE)
        self.assertTrue(self.has_text("Demasiados intentos"))

    def test_otro_dispositivo_apagado(self):
        port = self.host.port
        self.host.stop()
        self.build()
        self.connect(port=port)
        self.assertTrue(self.has_text(f"No se pudo conectar con {LO}"))
        self.assertTrue(self.has_text("misma wifi"))

    def test_otra_version_de_datos_se_rechaza_con_un_mensaje(self):
        self.host.handlers.hello = lambda: {"app": "ArtistOS", "protocol": ss.PROTOCOL, "schema_version": 99,
                                            "device_id": "dev_PC", "label": "PC"}
        self.build()
        self.connect()
        self.assertTrue(self.has_text("versión de datos 99"))
        self.assertEqual(self.button("Conectar").args[0], "Conectar")

    def test_cancelar_vuelve_al_menu(self):
        self.build()
        net.discover = lambda timeout=2.5: []
        self.button("Buscar el otro dispositivo").on_click(None)
        self.button("Cancelar").on_click(None)
        self.button("Esperar al otro dispositivo")


class VistaPreviaTest(UiBase):
    def setUp(self):
        super().setUp()
        self.open_host()
        self.baseline()

    def test_sin_cambios_se_dice_y_se_puede_dejar_anotado(self):
        self.build()
        self.connect()
        self.assertTrue(self.has_text("Conectado con PC"))
        self.assertTrue(self.has_text("ya tienen los mismos datos"))
        self.button("Sincronizar").on_click(None)
        self.assertTrue(self.has_text("Los dos dispositivos tienen ahora los mismos datos."))

    def test_resumen_de_lo_que_recibe_cada_dispositivo_y_lista_de_cambios(self):
        track(self.remote.data, "track_1")["lyrics"] = "escrita en el PC"
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        data = ds.get_data()
        data["projects"][0]["tracks"].pop(1)                       # borrado aquí
        ds.save_data()
        self.build()
        self.connect()
        self.assertTrue(self.has_text("Este dispositivo: 1 nuevos, 1 cambiados, 0 borrados."))
        self.assertTrue(self.has_text("El otro dispositivo: 0 nuevos, 0 cambiados, 1 borrados."))
        lines = [t for c in self.kind("ExpansionTile") for t in [x.value for x in c.controls]]
        self.assertIn("Este dispositivo actualiza tema «Intro»", lines)
        self.assertIn("Este dispositivo recibe contacto «Del PC»", lines)
        self.assertIn("El otro dispositivo borra tema «Outro»", lines)
        self.assertFalse(self.button("Sincronizar").disabled)

    def test_sincronizar_aplica_en_los_dos_lados_y_enseña_el_resultado(self):
        track(self.remote.data, "track_1")["lyrics"] = "escrita en el PC"
        ds.get_data()["contacts"].append({"id": "cont_mov", "name": "Del móvil"})
        ds.save_data()
        ds.STATE["project_id"] = "proj_a"
        self.build()
        self.connect()
        self.button("Sincronizar").on_click(None)
        self.assertTrue(self.has_text("Los dos dispositivos tienen ahora los mismos datos."))
        self.assertTrue(self.has_text("datos de este dispositivo"))
        self.assertTrue(self.has_text("datos del otro dispositivo"))
        self.assertEqual(track(ds.get_data(), "track_1")["lyrics"], "escrita en el PC")
        self.assertIn("cont_mov", [c["id"] for c in self.remote.data["contacts"]])
        self.button("Volver al inicio").on_click(None)
        self.assertEqual(self.page.routes, ["/"])
        self.assertEqual(ds.STATE["project_id"], "proj_a")           # sigue existiendo

    def test_si_el_proyecto_seleccionado_desaparece_se_olvida(self):
        self.remote.data["projects"].clear()                           # el otro lo borró
        ds.STATE["project_id"] = "proj_a"
        self.build()
        self.connect()
        self.button("Sincronizar").on_click(None)
        self.assertIsNone(ds.STATE["project_id"])

    def test_si_el_otro_no_confirma_se_cuenta_sin_alarmar(self):
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        self.host.handlers.confirm = lambda body: (_ for _ in ()).throw(net.SyncError(500, "se cortó"))
        self.build()
        self.connect()
        self.button("Sincronizar").on_click(None)
        self.assertTrue(self.has_text("no llegó a confirmar"))
        self.assertTrue(self.has_text("Los dos dispositivos tienen ahora los mismos datos."))

    def test_si_los_datos_cambian_mientras_se_decide_se_avisa_y_se_puede_reintentar(self):
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        self.build()
        self.connect()
        track(self.remote.data, "track_2")["lyrics"] = "cambió el PC mientras tanto"
        self.button("Sincronizar").on_click(None)
        self.assertTrue(self.has_text("han cambiado mientras sincronizabas"))
        self.button("Conectar").on_click(None)                         # reintento con los mismos campos
        self.assertTrue(self.has_text("Conectado con PC"))
        self.button("Sincronizar").on_click(None)
        self.assertEqual(track(ds.get_data(), "track_2")["lyrics"], "cambió el PC mientras tanto")

    def test_cancelar_en_la_vista_previa_no_cambia_nada(self):
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        before = json.dumps(ds.shared_data(), sort_keys=True)
        self.build()
        self.connect()
        self.button("Cancelar").on_click(None)
        self.assertEqual(json.dumps(ds.shared_data(), sort_keys=True), before)
        self.button("Esperar al otro dispositivo")


class ConflictosUiTest(UiBase):
    def setUp(self):
        super().setUp()
        self.open_host()
        self.baseline()
        track(self.remote.data, "track_1")["lyrics"] = "letra del PC"
        track(ds.get_data(), "track_1")["lyrics"] = "letra del móvil"
        ds.save_data()

    def groups(self):
        return self.kind("RadioGroup")

    def pick(self, group, value):
        group.value = value
        group.on_change(None)

    def test_el_conflicto_enseña_las_dos_versiones_y_no_deja_sincronizar_sin_elegir(self):
        self.build()
        self.connect()
        self.assertTrue(self.has_text("Hay 1 conflictos"))
        self.assertTrue(self.has_text("Tema «Intro»"))
        self.assertTrue(self.has_text("Se ha cambiado en los dos dispositivos."))
        self.assertTrue(self.has_text("aquí «letra del móvil» · otro «letra del PC»"))
        (group,) = self.groups()
        self.assertEqual([r.value for r in group.content.controls], ["local", "remote", "both"])
        self.assertTrue(self.button("Sincronizar").disabled)

    def test_elegir_la_version_de_este_dispositivo(self):
        self.build()
        self.connect()
        self.pick(self.groups()[0], "local")
        self.assertFalse(self.button("Sincronizar").disabled)
        self.button("Sincronizar").on_click(None)
        self.assertEqual(track(self.remote.data, "track_1")["lyrics"], "letra del móvil")
        self.assertEqual(track(ds.get_data(), "track_1")["lyrics"], "letra del móvil")

    def test_elegir_la_del_otro_y_guardar_las_dos(self):
        self.build()
        self.connect()
        self.pick(self.groups()[0], "remote")
        self.button("Sincronizar").on_click(None)
        self.assertEqual(track(ds.get_data(), "track_1")["lyrics"], "letra del PC")
        # Otra pasada: ahora las dos
        track(self.remote.data, "track_2")["lyrics"] = "otra del PC"
        track(ds.get_data(), "track_2")["lyrics"] = "otra del móvil"
        ds.save_data()
        self.build()
        self.connect()
        self.pick(self.groups()[0], "both")
        self.button("Sincronizar").on_click(None)
        lyrics = sorted(t["lyrics"] for p in ds.get_data()["projects"] for t in p["tracks"]
                        if t["title"].startswith("Outro"))
        self.assertEqual(lyrics, ["otra del PC", "otra del móvil"])

    def test_borrado_contra_edicion_ofrece_dos_opciones_con_su_texto(self):
        ds.get_data()["projects"][0]["tracks"].pop(0)                 # el móvil borra «Intro»
        ds.save_data()
        self.build()
        self.connect()
        self.assertTrue(self.has_text("Lo has borrado aquí y en el otro dispositivo se ha cambiado."))
        (group,) = self.groups()
        self.assertEqual([(r.value, r.label) for r in group.content.controls],
                         [("local", "Dejarlo borrado (también en el otro)"),
                          ("remote", "Recuperarlo con los cambios del otro")])
        self.assertTrue(self.has_text("Aquí está borrado."))
        self.pick(group, "remote")
        self.button("Sincronizar").on_click(None)
        self.assertEqual(track(ds.get_data(), "track_1")["lyrics"], "letra del PC")

    def test_con_varios_conflictos_hay_que_elegir_todos(self):
        track(self.remote.data, "track_2")["lyrics"] = "otra del PC"
        track(ds.get_data(), "track_2")["lyrics"] = "otra del móvil"
        ds.save_data()
        self.build()
        self.connect()
        g1, g2 = self.groups()
        self.pick(g1, "local")
        self.assertTrue(self.button("Sincronizar").disabled)
        self.pick(g2, "remote")
        self.assertFalse(self.button("Sincronizar").disabled)

    def test_nada_cambia_hasta_pulsar_sincronizar(self):
        before = (json.dumps(self.remote.data, sort_keys=True), json.dumps(ds.shared_data(), sort_keys=True))
        self.build()
        self.connect()
        self.pick(self.groups()[0], "remote")
        self.assertEqual((json.dumps(self.remote.data, sort_keys=True), json.dumps(ds.shared_data(), sort_keys=True)),
                         before)


class BeatsUiTest(UiBase):
    """Tras sincronizar los datos, la pantalla ofrece copiar los audios que faltan (tarea 8)."""

    BEAT = "Album/Intro/beat1.mp3"

    def setUp(self):
        super().setUp()
        from modules import sync_files
        self.sf = sync_files
        self.remote_root = tempfile.mkdtemp(dir=TMP)
        self.remote.files = sync_files.DiskFiles(self.remote_root)
        track(ds.get_data(), "track_1")["beat_path"] = self.BEAT
        ds.save_data()
        track(self.remote.data, "track_1")["beat_path"] = self.BEAT
        self.open_host()
        self.baseline()

    def put(self, root, data, rel=None):
        path = os.path.join(root, *(rel or self.BEAT).split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def local_path(self):
        return os.path.join(ds.MUSIC_DIR, *self.BEAT.split("/"))

    def sync_data(self):
        self.build()
        self.connect()
        self.button("Sincronizar").on_click(None)

    def test_ofrece_copiar_los_beats_que_faltan_y_los_copia(self):
        data = os.urandom(100_000)
        self.put(self.remote_root, data)
        self.sync_data()
        self.assertTrue(self.has_text("Audios: 1 para traer del otro dispositivo"))
        self.assertTrue(self.has_text("Los dos dispositivos tienen ahora los mismos datos."))
        self.button("Copiar audios").on_click(None)
        self.assertTrue(self.has_text("Audios copiados: 1"))
        with open(self.local_path(), "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(ds.resolve_path(self.BEAT), self.local_path())     # y LyriCraft lo encuentra
        self.button("Volver al inicio").on_click(None)
        self.assertEqual(self.page.routes, ["/"])

    def test_tambien_manda_los_que_solo_tiene_este_dispositivo(self):
        data = os.urandom(50_000)
        self.put(ds.MUSIC_DIR, data)
        self.sync_data()
        self.assertTrue(self.has_text("1 para mandarle"))
        self.button("Copiar audios").on_click(None)
        with open(os.path.join(self.remote_root, *self.BEAT.split("/")), "rb") as f:
            self.assertEqual(f.read(), data)

    def test_si_ya_estan_en_los_dos_no_hay_boton(self):
        for root in (ds.MUSIC_DIR, self.remote_root):
            self.put(root, b"el mismo beat")
        self.sync_data()
        self.assertTrue(self.has_text("ya están en los dos dispositivos"))
        with self.assertRaises(AssertionError):
            self.button("Copiar audios")

    def test_avisa_de_los_que_no_se_pueden_copiar(self):
        self.put(ds.MUSIC_DIR, b"mio")
        self.put(self.remote_root, b"del otro, distinto")
        self.sync_data()
        self.assertTrue(self.has_text("tienen el mismo nombre pero son distintos y no se tocan: beat1.mp3"))
        with self.assertRaises(AssertionError):
            self.button("Copiar audios")
        with open(self.local_path(), "rb") as f:
            self.assertEqual(f.read(), b"mio")

    def test_cancelar_en_mitad_de_la_copia_no_deja_nada_a_medias(self):
        self.put(self.remote_root, os.urandom(self.sf.CHUNK * 4))
        self.sync_data()
        spawned = []
        sync_ui._spawn = spawned.append                         # el trabajo queda pendiente: se ve la pantalla de progreso
        self.button("Copiar audios").on_click(None)
        self.assertTrue(self.has_text("Copiando audios"))
        self.assertEqual(len(self.kind("ProgressBar")), 1)
        self.button("Cancelar").on_click(None)
        self.assertTrue(self.has_text("Cancelando"))
        spawned[0]()                                            # ahora el trabajo arranca y ve la cancelación
        self.assertTrue(self.has_text("Cancelado"))
        self.assertFalse(os.path.exists(self.local_path()))
        self.assertEqual([f for _d, _s, fs in os.walk(ds.MUSIC_DIR) for f in fs if ".part" in f], [])

    def test_si_falla_la_comparacion_de_beats_los_datos_ya_sincronizados_se_ven(self):
        self.put(self.remote_root, b"beat")
        self.host.handlers.files = lambda body: (_ for _ in ()).throw(net.SyncError(500, "fallo"))
        with self.assertLogs("artistos.sync_ui", level="WARNING"):
            self.sync_data()
        self.assertTrue(self.has_text("Los dos dispositivos tienen ahora los mismos datos."))
        self.assertFalse(self.has_text("Audios"))

    def test_si_no_hay_espacio_se_explica(self):
        self.put(self.remote_root, b"beat")
        self.sync_data()
        real = self.sf.DiskFiles.has_space
        self.sf.DiskFiles.has_space = lambda self_, needed: False
        self.addCleanup(setattr, self.sf.DiskFiles, "has_space", real)
        with self.assertLogs("artistos.sync_ui", level="WARNING"):
            self.button("Copiar audios").on_click(None)
        self.assertTrue(self.has_text("No se pudieron copiar los audios"))
        self.assertTrue(self.has_text("No hay espacio suficiente"))
        self.assertFalse(os.path.exists(self.local_path()))

    def test_el_que_espera_ensena_que_esta_recibiendo_beats(self):
        real = self._saved[5]
        events = []
        created = []

        def factory(store, label="", on_event=None):
            events.append(on_event)
            host = real(store, label=label, port=0, discovery_port=free_udp_port(), bind=LO, code=CODE,
                        on_event=on_event)
            created.append(host)
            return host

        ss.HostSession = factory
        self.addCleanup(lambda: [h.stop() for h in created])
        self.build()
        self.button("Esperar al otro dispositivo").on_click(None)
        events[-1]("file", {"rel": self.BEAT})
        events[-1]("file", {"rel": self.BEAT})
        self.assertTrue(self.has_text("Recibiendo audios del otro dispositivo… (2 copiados)"))


class TextosBeatsTest(unittest.TestCase):
    def test_tamanos(self):
        self.assertEqual([sync_ui.fmt_size(n) for n in (0, 999, 1024, 1536, 5 * 1024 ** 2, 3 * 1024 ** 3 // 2)],
                         ["0 B", "999 B", "1,0 KB", "1,5 KB", "5,0 MB", "1,5 GB"])

    def test_lineas_de_beats(self):
        from modules.sync_files import FilesPlan
        self.assertEqual(sync_ui.files_lines(FilesPlan()), [])
        plan = FilesPlan(pull=[("A/b.mp3", 2048, "x")], push=[("A/c.mp3", 1024, "y")], same=2,
                         conflicts=[f"A/{i}.mp3" for i in range(7)], missing=["A/m.mp3"], skipped=3)
        lines = dict((k, t) for t, k in sync_ui.files_lines(plan))
        self.assertIn("1 para traer del otro dispositivo y 1 para mandarle (3,0 KB)", lines["info"])
        text = " ".join(t for t, _k in sync_ui.files_lines(plan))
        self.assertIn("7 audios tienen el mismo nombre", text)
        self.assertIn("…", text)                                  # solo se nombran los 5 primeros
        self.assertIn("1 audios no están en ninguno", text)
        self.assertIn("3 archivos están fuera de la carpeta", text)
        self.assertEqual(sync_ui.files_lines(FilesPlan(same=1)), [("Los audios de tus temas ya están en los dos "
                                                                    "dispositivos.", "ok")])

    def test_lineas_del_resultado(self):
        result = ss.FilesResult(pulled=2, pushed=1, bytes=3 * 1024 ** 2, cancelled=True, interrupted=True,
                                failed=[(f"A/{i}.mp3", "dañado") for i in range(7)])
        text = [t for t, _k in sync_ui.files_result_lines(result)]
        self.assertEqual(text[0], "Audios copiados: 3 (3,0 MB).")
        self.assertTrue(any("Cancelado" in t for t in text))
        self.assertTrue(any("Se cortó la conexión" in t for t in text))
        self.assertIn("0.mp3: dañado", text)
        self.assertIn("… y 2 más con error.", text)
        self.assertEqual(sync_ui.files_result_lines(ss.FilesResult())[0][0], "No se ha copiado ningún audio.")


class TextosTest(unittest.TestCase):
    def test_lineas_de_cambios_y_resumen(self):
        from modules.sync_merge import Change, MergeResult
        changes = [Change("a", "track", "Intro", "update_local"), Change("b", "contact", "Ana", "add_remote"),
                   Change("c", "project", "Álbum", "delete_local"), Change("d", "event", "Bolo", "add_local")]
        self.assertEqual([sync_ui.change_line(c) for c in changes],
                         ["Este dispositivo actualiza tema «Intro»", "El otro dispositivo recibe contacto «Ana»",
                          "Este dispositivo borra álbum «Álbum»", "Este dispositivo recibe bolo «Bolo»"])
        self.assertEqual(sync_ui.summarize(MergeResult(changes=changes)),
                         {"local": {"add": 1, "update": 1, "delete": 1}, "remote": {"add": 1, "update": 0, "delete": 0}})

    def test_diferencias_de_un_conflicto_acortadas_y_sin_ids_ni_fechas(self):
        from modules.sync_merge import Conflict
        local = {"id": "x", "updated_at": "1", "lyrics": "a" * 200, "title": "Igual", "solo_aqui": 1}
        remote = {"id": "x", "updated_at": "2", "lyrics": "b\nc", "title": "Igual"}
        c = Conflict("x", "track", "Igual", "edit_edit", local, remote, None, ("local", "remote"))
        lines = sync_ui.conflict_lines(c)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("lyrics: aquí «aaa"))
        self.assertIn("…", lines[0])
        self.assertIn("«b ⏎ c»", lines[0])
        self.assertEqual(lines[1], "solo_aqui: aquí «1» · otro «—»")

    def test_muchas_diferencias_se_recortan(self):
        from modules.sync_merge import Conflict
        local = {f"k{i}": 1 for i in range(10)}
        remote = {f"k{i}": 2 for i in range(10)}
        lines = sync_ui.conflict_lines(Conflict("x", "contact", "X", "edit_edit", local, remote, None, ("local",)))
        self.assertEqual((len(lines), lines[-1]), (7, "…"))


class DisposicionTest(UiBase):
    def test_ninguna_fila_con_wrap_tiene_hijos_con_expand(self):
        """Regla del proyecto: no poner hijos con expand=True dentro de Row(wrap=True) (se desborda en el móvil)."""
        self.open_host()
        self.baseline()
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        track(self.remote.data, "track_1")["lyrics"] = "a"
        track(ds.get_data(), "track_1")["lyrics"] = "b"
        ds.save_data()
        self.build()
        for step in ("menu", "busqueda", "vista"):
            if step == "busqueda":
                net.discover = lambda timeout=2.5: [{"ip": LO, "port": self.host.port, "device_id": "d",
                                                     "label": "PC", "schema_version": 2}]
                self.button("Buscar el otro dispositivo").on_click(None)
            elif step == "vista":
                self.connect()
            for row in self.kind("Row"):
                if row.wrap:
                    self.assertFalse([c for c in row.controls if getattr(c, "expand", None)], step)

    def test_despues_de_salir_los_hilos_que_terminan_no_rompen_nada(self):
        self.build()
        search = self.button("Buscar el otro dispositivo")
        for fn in self.page.data["cleanups"]:
            fn()
        net.discover = lambda timeout=2.5: []
        search.on_click(None)                  # el hilo de búsqueda termina con la pantalla ya cerrada
        self.assertEqual(self.page.routes, [])


if __name__ == "__main__":
    unittest.main()
