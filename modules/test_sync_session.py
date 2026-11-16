"""Pruebas de una sincronización completa (ADR 0010, tarea 6): dos dispositivos simulados que se hablan por
127.0.0.1 con el protocolo real (sync_net + sync_session + sync_merge).

Que pasen NO prueba que el PC y el móvil se sincronicen: falta la pantalla (tarea 7) y probarlo con los dos.
Nunca se lee ni se escribe el artist_os_data.json real.
"""
import copy
import glob
import json
import os
import socket
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402
from modules import sync_net as net  # noqa: E402
from modules import sync_session as ss  # noqa: E402
from modules.test_sync_merge import start, track, ids  # noqa: E402

LO = "127.0.0.1"
CODE = "123456"


class MemoryStore:
    """Un dispositivo simulado: sus datos compartidos, su identificador y lo que recuerda de los otros."""

    def __init__(self, name, shared):
        self.id = f"dev_{name}"
        self.data = shared
        self.peers = {}
        self.applies = 0
        self.fail_apply = None

    def device_id(self):
        return self.id

    def shared(self):
        return copy.deepcopy(self.data)

    def apply(self, merged):
        if self.fail_apply:
            raise self.fail_apply
        self.data = copy.deepcopy(merged)
        self.applies += 1

    def get_peer(self, peer_id):
        return copy.deepcopy(self.peers.get(peer_id))

    def set_peer(self, peer_id, sync_id, base):
        self.peers[peer_id] = {"id": sync_id, "base": copy.deepcopy(base)}


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((LO, 0))
    port = s.getsockname()[1]
    s.close()
    return port


class SessionBase(unittest.TestCase):
    """A es el que busca (cliente) y B el que espera (servidor)."""

    def setUp(self):
        self.a = MemoryStore("A", start())
        self.b = MemoryStore("B", start())
        self.events = []
        self.open_host(self.b)

    def open_host(self, store):
        self.host = ss.HostSession(store, label="PC", port=0, discovery_port=free_udp_port(), bind=LO, code=CODE,
                                   on_event=lambda name, info: self.events.append(name)).start()
        self.addCleanup(self.host.stop)

    def client(self, store=None, code=CODE):
        return ss.ClientSession(store or self.a, LO, self.host.port, code)

    def baseline(self):
        """Una primera sincronización sin cambios: los dos recuerdan el mismo punto de partida."""
        self.sync()
        self.a.applies = self.b.applies = 0

    def sync(self, resolutions=None):
        session = self.client()
        result = session.connect()
        if resolutions is not None:
            result = session.resolve(resolutions)
        return session, result, session.commit()


class SyncCompletaTest(SessionBase):
    def test_dos_dispositivos_con_cambios_distintos_acaban_con_los_mismos_datos(self):
        self.baseline()
        track(self.a.data, "track_1")["lyrics"] = "desde A"
        self.a.data["contacts"].append({"id": "cont_a", "name": "Luis"})
        self.b.data["contacts"][0]["phone"] = "600"
        del self.b.data["projects"][0]["tracks"][1]
        session = self.client()
        result = session.connect()
        self.assertEqual(session.remote_label, "PC")
        self.assertEqual(sorted((c.id, c.action) for c in result.changes),
                         [("cont_1", "update_local"), ("cont_a", "add_remote"), ("track_1", "update_remote"),
                          ("track_2", "delete_local")])
        outcome = session.commit()
        self.assertEqual(outcome, ss.Outcome(True, True, True, True))
        for store in (self.a, self.b):
            self.assertEqual(ss.revision(store.data), ss.revision(result.merged))
            self.assertEqual(store.data["contacts"][0]["phone"], "600")
            self.assertEqual(track(store.data, "track_1")["lyrics"], "desde A")
            self.assertNotIn("track_2", ids(store.data, "track"))
        # Los dos recuerdan la misma sincronización
        self.assertEqual(self.a.peers["dev_B"], self.b.peers["dev_A"])
        self.assertEqual(self.a.peers["dev_B"]["base"], result.base)
        self.assertEqual(self.events, ["paired", "synced"] * 2)       # la inicial y esta

    def test_la_siguiente_sincronizacion_sin_cambios_no_toca_nada(self):
        self.sync()
        applies = (self.a.applies, self.b.applies)
        first_id = self.a.peers["dev_B"]["id"]
        session, result, outcome = self.sync()
        self.assertEqual((result.changes, result.conflicts), ([], []))
        self.assertEqual(outcome, ss.Outcome(False, False, True, True))
        self.assertEqual((self.a.applies, self.b.applies), applies)
        self.assertNotEqual(self.a.peers["dev_B"]["id"], first_id)       # cada sincronización tiene su id
        self.assertEqual(self.a.peers["dev_B"]["id"], self.b.peers["dev_A"]["id"])

    def test_un_cambio_hecho_despues_viaja_solo_en_un_sentido(self):
        self.sync()
        track(self.b.data, "track_2")["lyrics"] = "escrita en B"
        session, result, outcome = self.sync()
        self.assertEqual([(c.id, c.action) for c in result.changes], [("track_2", "update_local")])
        self.assertEqual(track(self.a.data, "track_2")["lyrics"], "escrita en B")
        self.assertEqual(outcome, ss.Outcome(True, False, True, True))

    def test_primera_sincronizacion_con_el_otro_lado_vacio(self):
        empty = {"schema_version": ds.SCHEMA_VERSION, "deleted": [], "projects": [], "contacts": [], "events": [],
                 "finances": []}
        self.b.data = empty
        session, result, outcome = self.sync()
        self.assertTrue(all(c.action == "add_remote" for c in result.changes))
        self.assertEqual(ids(self.b.data, "track"), ["track_1", "track_2", "track_3"])
        self.assertTrue(outcome.identical)


class ConflictosTest(SessionBase):
    def test_un_conflicto_no_se_aplica_hasta_resolverlo_y_ningun_lado_cambia(self):
        track(self.a.data, "track_1")["lyrics"] = "letra de A"
        track(self.b.data, "track_1")["lyrics"] = "letra de B"
        session = self.client()
        result = session.connect()
        self.assertFalse(result.ready)
        self.assertEqual([c.id for c in result.conflicts], ["track_1"])
        with self.assertRaises(RuntimeError):
            session.commit()
        self.assertEqual((self.a.applies, self.b.applies), (0, 0))
        self.assertEqual(track(self.b.data, "track_1")["lyrics"], "letra de B")
        # El usuario elige conservar las dos
        result = session.resolve({"track_1": "both"})
        outcome = session.commit()
        self.assertTrue(outcome.identical and outcome.confirmed)
        for store in (self.a, self.b):
            lyrics = sorted(t["lyrics"] for t in (track(store.data, i) for i in ids(store.data, "track"))
                            if t["title"].startswith("Intro"))
            self.assertEqual(lyrics, ["letra de A", "letra de B"])

    def test_resolver_antes_de_conectar_es_un_error(self):
        with self.assertRaises(RuntimeError):
            self.client().resolve({})

    def test_si_el_otro_lado_olvido_la_sincronizacion_lo_distinto_es_conflicto(self):
        self.sync()
        self.b.peers.clear()                                          # p. ej. reinstalada
        track(self.a.data, "track_1")["lyrics"] = "A"
        track(self.b.data, "track_1")["lyrics"] = "B"
        track(self.a.data, "track_2")["lyrics"] = "solo A"           # sin base no se sabe quién cambió
        result = self.client().connect()
        self.assertEqual(sorted(c.id for c in result.conflicts), ["track_1", "track_2"])


class ProteccionTest(SessionBase):
    def test_codigo_incorrecto_no_da_acceso_ni_toca_nada(self):
        before = (ss.revision(self.a.data), ss.revision(self.b.data))
        with self.assertRaises(net.SyncError) as ctx:
            self.client(code="000000").connect()
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual((ss.revision(self.a.data), ss.revision(self.b.data)), before)
        self.assertEqual(self.events, [])

    def test_bloqueado_tras_demasiados_intentos(self):
        for _ in range(net.MAX_PAIR_ATTEMPTS):
            with self.assertRaises(net.SyncError):
                self.client(code="000000").connect()
        self.assertTrue(self.host.locked)
        with self.assertRaises(net.SyncError) as ctx:
            self.client().connect()
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(self.events, ["locked"])

    def test_un_dispositivo_sin_emparejar_no_puede_llevarse_los_datos_ni_sobrescribirlos(self):
        for path, body in (("/data", {"peer": "dev_X"}),
                           ("/commit", {"peer": "dev_X", "sync_id": "s", "revision": "r", "merged": {}, "base": {}})):
            with self.assertRaises(net.SyncError) as ctx:
                net.request(LO, self.host.port, path, body)
            self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(self.b.applies, 0)

    def test_otra_version_de_datos_se_rechaza_antes_de_emparejar(self):
        self.host.handlers.hello = lambda: {"app": "ArtistOS", "protocol": ss.PROTOCOL, "schema_version": 99,
                                            "device_id": "dev_B", "label": ""}
        with self.assertRaises(net.SyncError) as ctx:
            self.client().connect()
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("99", ctx.exception.message)
        self.assertEqual(self.events, [])                              # ni siquiera se llegó a emparejar

    def test_otro_protocolo_o_otra_aplicacion_se_rechaza(self):
        for hello in ({"app": "ArtistOS", "protocol": 99, "schema_version": ds.SCHEMA_VERSION, "device_id": "d"},
                      {"app": "Otra", "protocol": ss.PROTOCOL, "schema_version": ds.SCHEMA_VERSION, "device_id": "d"}):
            self.host.handlers.hello = lambda hello=hello: hello
            with self.assertRaises(net.SyncError):
                self.client().connect()

    def test_un_otro_sin_identificador_se_rechaza(self):
        self.host.handlers.hello = lambda: {"app": "ArtistOS", "protocol": ss.PROTOCOL,
                                            "schema_version": ds.SCHEMA_VERSION, "device_id": ""}
        with self.assertRaises(net.SyncError):
            self.client().connect()

    def test_mensajes_mal_formados_al_que_espera(self):
        token = net.pair(LO, self.host.port, CODE)
        cases = [("/data", {}, 400), ("/data", {"peer": 5}, 400), ("/data", {"peer": "x" * 200}, 400),
                 ("/commit", {}, 400),
                 ("/commit", {"peer": "p", "sync_id": "s", "revision": "r", "merged": [], "base": {}}, 400),
                 ("/confirm", {"peer": "p", "sync_id": "s"}, 409)]       # nada pendiente
        for path, body, status in cases:
            with self.assertRaises(net.SyncError, msg=path) as ctx:
                net.request(LO, self.host.port, path, body, token=token)
            self.assertEqual(ctx.exception.status, status, (path, body))
        self.assertEqual(self.b.applies, 0)

    def test_si_el_almacen_rechaza_la_fusion_el_cliente_ve_un_400(self):
        class Strict(MemoryStore):
            def apply(self, merged):
                raise ValueError("versión distinta")

        self.host.stop()
        self.open_host(Strict("B", start()))
        session = self.client()
        session.connect()
        session.result.merged["projects"][0]["name"] = "forzado"     # fuerza que el host tenga que aplicar algo
        with self.assertRaises(net.SyncError) as ctx:
            session.commit()
        self.assertEqual(ctx.exception.status, 400)


class CarrerasTest(SessionBase):
    def test_si_el_otro_lado_cambia_mientras_se_decide_no_se_aplica_nada(self):
        self.baseline()
        track(self.a.data, "track_1")["lyrics"] = "desde A"
        session = self.client()
        session.connect()
        track(self.b.data, "track_2")["lyrics"] = "cambió B mientras tanto"
        with self.assertRaises(net.SyncError) as ctx:
            session.commit()
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual((self.a.applies, self.b.applies), (0, 0))
        # Reintentando sale bien
        self.sync()
        self.assertEqual(track(self.b.data, "track_1")["lyrics"], "desde A")
        self.assertEqual(track(self.a.data, "track_2")["lyrics"], "cambió B mientras tanto")

    def test_si_los_datos_propios_cambian_mientras_se_decide_no_se_manda_nada(self):
        session = self.client()
        session.connect()
        track(self.a.data, "track_1")["lyrics"] = "escrito durante la sincronización"
        with self.assertRaises(net.SyncError) as ctx:
            session.commit()
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(self.b.applies, 0)
        self.assertEqual(self.host.handlers._pending, None)

    def test_confirmar_algo_que_no_se_pidio_se_rechaza(self):
        session = self.client()
        session.connect()
        session.commit()
        token = session._token
        for body in ({"peer": "dev_A", "sync_id": "otra"}, {"peer": "dev_Z", "sync_id": "otra"}):
            with self.assertRaises(net.SyncError) as ctx:
                net.request(LO, self.host.port, "/confirm", body, token=token)
            self.assertEqual(ctx.exception.status, 409)


class FallosAMedias(SessionBase):
    def test_si_se_pierde_la_confirmacion_los_datos_quedan_igual_y_la_siguiente_vez_se_recupera(self):
        self.baseline()
        track(self.a.data, "track_1")["lyrics"] = "desde A"
        real = self.host.handlers.confirm
        self.host.handlers.confirm = lambda body: (_ for _ in ()).throw(net.SyncError(500, "se cortó"))
        session, _result, outcome = self.sync()
        self.assertEqual((outcome.identical, outcome.confirmed), (True, False))
        self.assertEqual(ss.revision(self.a.data), ss.revision(self.b.data))
        self.assertNotEqual(self.a.peers["dev_B"]["id"], self.b.peers["dev_A"]["id"])   # el servidor no guardó su base
        self.host.handlers.confirm = real
        session, result, outcome = self.sync()                       # sin base común, pero los datos ya coinciden
        self.assertEqual((result.changes, result.conflicts), ([], []))
        self.assertTrue(outcome.confirmed)
        self.assertEqual(self.a.peers["dev_B"]["id"], self.b.peers["dev_A"]["id"])

    def test_si_falla_al_aplicar_en_el_cliente_no_se_guarda_ninguna_base_y_se_arregla_despues(self):
        self.sync()                                                    # ya hay una base común
        old_a, old_b = copy.deepcopy(self.a.peers), copy.deepcopy(self.b.peers)
        track(self.b.data, "track_1")["lyrics"] = "cambio de B"
        track(self.a.data, "track_2")["lyrics"] = "cambio de A"
        self.a.fail_apply = OSError("disco lleno")
        session = self.client()
        session.connect()
        with self.assertRaises(OSError):
            session.commit()
        self.assertEqual((self.a.peers, self.b.peers), (old_a, old_b))   # nadie guardó la base nueva
        self.assertEqual(track(self.b.data, "track_2")["lyrics"], "cambio de A")   # el servidor sí aplicó
        self.a.fail_apply = None
        session, result, outcome = self.sync()                       # con la base vieja, sin conflictos
        self.assertEqual(result.conflicts, [])
        self.assertEqual(ss.revision(self.a.data), ss.revision(self.b.data))
        self.assertEqual(track(self.a.data, "track_1")["lyrics"], "cambio de B")
        self.assertEqual(track(self.a.data, "track_2")["lyrics"], "cambio de A")

    def test_si_el_servidor_no_responde_el_cliente_lo_cuenta_y_no_cambia_nada(self):
        session = self.client()
        session.connect()
        self.host.stop()
        with self.assertRaises(OSError):
            session.commit()
        self.assertEqual((self.a.applies, self.a.peers), (0, {}))


class VariosDispositivosTest(SessionBase):
    def test_cada_dispositivo_tiene_su_propia_base(self):
        self.sync()                                                    # A con B
        c = MemoryStore("C", start())
        self.host.stop()
        self.open_host(c)
        self.sync()                                                    # A con C: otro punto de partida
        track(c.data, "track_3")["lyrics"] = "desde C"
        session = self.client()
        result = session.connect()
        self.assertEqual([(x.id, x.action) for x in result.changes], [("track_3", "update_local")])
        session.commit()
        self.assertEqual(sorted(self.a.peers), ["dev_B", "dev_C"])
        self.assertEqual(sorted(c.peers), ["dev_A"])


class RevisionTest(unittest.TestCase):
    def test_no_depende_del_orden_de_las_claves_pero_si_de_los_datos(self):
        a = {"x": 1, "y": [1, 2], "z": {"a": 1, "b": 2}}
        b = {"z": {"b": 2, "a": 1}, "y": [1, 2], "x": 1}
        self.assertEqual(ss.revision(a), ss.revision(b))
        self.assertNotEqual(ss.revision(a), ss.revision({**a, "x": 2}))
        self.assertNotEqual(ss.revision(a), ss.revision({**a, "y": [2, 1]}))


class ConDataStoreTest(unittest.TestCase):
    """El lado cliente con la instalación real (data_store) y el servidor simulado."""

    def setUp(self):
        self._saved = (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR)
        self.dir = tempfile.mkdtemp(dir=TMP)
        ds.BASE_DIR = self.dir
        ds.DATA_FILE = os.path.join(self.dir, "artist_os_data.json")
        ds.BUNDLED_FILE = ds.DATA_FILE
        ds.MUSIC_DIR = os.path.join(self.dir, "Proyectos")
        ds._cache = None
        self.addCleanup(self.restore)
        phone = start()
        phone["theme_mode"] = "Vintage"
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(phone, f)
        self.local = ss.DataStoreAdapter()
        self.remote = MemoryStore("PC", ds.shared_data())     # los mismos datos, ya normalizados
        self.host = ss.HostSession(self.remote, port=0, discovery_port=free_udp_port(), bind=LO, code=CODE).start()
        self.addCleanup(self.host.stop)
        first = self.session()                                # primera sincronización: fija la base y no cambia nada
        first.connect()
        self.assertEqual(first.commit(), ss.Outcome(False, False, True, True))

    def restore(self):
        ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR = self._saved
        ds._cache = None

    def session(self):
        return ss.ClientSession(self.local, LO, self.host.port, CODE)

    def backups(self):
        return glob.glob(ds.DATA_FILE + ".import-*.bak")

    def test_sincronizar_con_la_instalacion_real(self):
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        track(ds.get_data(), "track_1")["lyrics"] = "escrita en el móvil"
        ds.save_data()
        session = self.session()
        result = session.connect()
        self.assertEqual(result.conflicts, [])
        outcome = session.commit()
        self.assertEqual(outcome, ss.Outcome(True, True, True, True))
        data = ds.get_data()
        self.assertIn("cont_pc", [c["id"] for c in data["contacts"]])
        self.assertEqual(track(self.remote.data, "track_1")["lyrics"], "escrita en el móvil")
        self.assertEqual(data["theme_mode"], "Vintage")                       # lo del dispositivo no se toca
        self.assertEqual(len(self.backups()), 1)                              # copia previa de lo que había
        with open(ds.DATA_FILE, encoding="utf-8") as f:                       # y quedó guardado en el disco
            self.assertIn("cont_pc", [c["id"] for c in json.load(f)["contacts"]])

    def test_lo_recordado_vive_en_la_clave_local_y_no_viaja(self):
        self.session().connect()
        device = self.local.device_id()
        self.session().connect()
        self.assertEqual(self.local.device_id(), device)                      # no cambia
        session = self.session()
        session.connect()
        session.commit()
        self.assertNotIn("sync", ds.shared_data())
        ds._cache = None                                                      # tras reiniciar sigue ahí
        state = ds.get_data()["sync"]
        self.assertEqual(state["device_id"], device)
        peer = state["peers"]["dev_PC"]
        self.assertEqual(peer["base"], session.result.base)
        self.assertEqual(peer["id"], self.remote.peers[device]["id"])

    def test_sincronizar_dos_veces_no_acumula_copias_si_no_hay_cambios(self):
        self.remote.data["contacts"].append({"id": "cont_pc", "name": "Del PC"})
        for _ in range(3):
            session = self.session()
            session.connect()
            session.commit()
        self.assertEqual(len(self.backups()), 1)

    def test_datos_de_otra_version_del_otro_lado_no_estropean_la_instalacion(self):
        before = ss.revision(ds.shared_data())
        self.remote.data["schema_version"] = 99               # el saludo dice una cosa y los datos otra
        with self.assertRaises(net.SyncError) as ctx:
            self.session().connect()
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ss.revision(ds.shared_data()), before)
        self.assertEqual(self.backups(), [])


if __name__ == "__main__":
    unittest.main()
