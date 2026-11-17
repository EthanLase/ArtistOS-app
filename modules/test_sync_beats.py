"""Pruebas de la copia de beats entre dos dispositivos (ADR 0010, tarea 8): servidor de verdad en 127.0.0.1 y
dos carpetas temporales como «carpeta de proyectos» de cada uno. Nunca se toca la carpeta ni el JSON reales.

Que pasen NO prueba que un beat copiado entre el PC y el móvil suene en LyriCraft.
"""
import hashlib
import io
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import sync_files as sf  # noqa: E402
from modules import sync_net as net  # noqa: E402
from modules import sync_session as ss  # noqa: E402
from modules.test_sync_merge import start, track  # noqa: E402
from modules.test_sync_session import MemoryStore, free_udp_port, LO, CODE  # noqa: E402

BEATS = {"track_1": "Album/Intro/beat1.mp3", "track_2": "Album/Outro/beat2.wav", "track_3": "Album/Demos/beat3.flac"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


class BeatsBase(unittest.TestCase):
    def setUp(self):
        self.root_a, self.root_b = tempfile.mkdtemp(dir=TMP), tempfile.mkdtemp(dir=TMP)
        self.a, self.b = MemoryStore("A", start()), MemoryStore("B", start())
        for store, root in ((self.a, self.root_a), (self.b, self.root_b)):
            store.files = sf.DiskFiles(root)
            for tid, rel in BEATS.items():
                track(store.data, tid)["beat_path"] = rel
        self.events = []
        self.host = ss.HostSession(self.b, label="PC", port=0, discovery_port=free_udp_port(), bind=LO, code=CODE,
                                   on_event=lambda name, info: self.events.append(name)).start()
        self.addCleanup(self.host.stop)

    def put(self, root, rel, data):
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def read(self, root, rel):
        with open(os.path.join(root, *rel.split("/")), "rb") as f:
            return f.read()

    def exists(self, root, rel):
        return os.path.exists(os.path.join(root, *rel.split("/")))

    def leftovers(self, *roots):
        return [f for root in roots for _d, _s, fs in os.walk(root) for f in fs if ".part" in f]

    def connect(self, store=None):
        """Sincroniza los datos (iguales) y deja la sesión lista para comparar los beats."""
        session = ss.ClientSession(store or self.a, LO, self.host.port, CODE)
        session.connect()
        session.commit()
        return session


class CopiaTest(BeatsBase):
    def test_trae_lo_que_solo_tiene_el_otro(self):
        data = os.urandom(300_000)
        self.put(self.root_b, BEATS["track_1"], data)
        session = self.connect()
        plan = session.plan_files()
        self.assertEqual(plan.pull, [(BEATS["track_1"], len(data), sha(data))])
        self.assertEqual((plan.push, plan.same, plan.conflicts, plan.missing), ([], 0, [], ["Album/Outro/beat2.wav",
                                                                                             "Album/Demos/beat3.flac"]))
        seen = []
        result = session.copy_files(plan, progress=lambda done, total, name: seen.append((done, total, name)))
        self.assertEqual((result.pulled, result.pushed, result.bytes, result.failed, result.cancelled),
                         (1, 0, len(data), [], False))
        self.assertEqual(self.read(self.root_a, BEATS["track_1"]), data)
        self.assertEqual((seen[-1][0], seen[-1][1], seen[-1][2]), (len(data), len(data), BEATS["track_1"]))
        self.assertEqual([d for d, _t, _n in seen], sorted(d for d, _t, _n in seen))      # nunca va hacia atrás
        self.assertEqual(self.leftovers(self.root_a, self.root_b), [])

    def test_manda_lo_que_solo_tiene_este_dispositivo(self):
        data = os.urandom(300_000)
        self.put(self.root_a, BEATS["track_2"], data)
        session = self.connect()
        plan = session.plan_files()
        self.assertEqual(plan.push, [(BEATS["track_2"], len(data), sha(data))])
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, result.pushed, result.failed), (0, 1, []))
        self.assertEqual(self.read(self.root_b, BEATS["track_2"]), data)
        self.assertEqual(self.events.count("file"), 1)
        self.assertEqual(self.leftovers(self.root_a, self.root_b), [])

    def test_los_dos_sentidos_en_la_misma_pasada(self):
        d1, d2 = os.urandom(100_000), os.urandom(200_000)
        self.put(self.root_b, BEATS["track_1"], d1)
        self.put(self.root_a, BEATS["track_3"], d2)
        session = self.connect()
        result = session.copy_files(session.plan_files())
        self.assertEqual((result.pulled, result.pushed, result.bytes), (1, 1, len(d1) + len(d2)))
        self.assertEqual(self.read(self.root_a, BEATS["track_1"]), d1)
        self.assertEqual(self.read(self.root_b, BEATS["track_3"]), d2)

    def test_lo_que_ya_esta_en_los_dos_no_se_copia(self):
        data = os.urandom(5000)
        for root in (self.root_a, self.root_b):
            for rel in BEATS.values():
                self.put(root, rel, data)
        session = self.connect()
        plan = session.plan_files()
        self.assertEqual((plan.same, plan.pending, plan.conflicts, plan.missing), (3, False, [], []))
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, result.pushed, result.bytes), (0, 0, 0))

    def test_mismo_nombre_y_contenido_distinto_no_se_pisa_y_se_avisa(self):
        mine, theirs = os.urandom(4000), os.urandom(4000)
        self.put(self.root_a, BEATS["track_1"], mine)
        self.put(self.root_b, BEATS["track_1"], theirs)
        session = self.connect()
        plan = session.plan_files()
        self.assertEqual(plan.conflicts, [BEATS["track_1"]])
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, result.pushed, result.conflicts), (0, 0, [BEATS["track_1"]]))
        self.assertEqual(self.read(self.root_a, BEATS["track_1"]), mine)
        self.assertEqual(self.read(self.root_b, BEATS["track_1"]), theirs)

    def test_rutas_que_no_se_pueden_copiar_se_cuentan_y_se_dejan(self):
        for store in (self.a, self.b):
            track(store.data, "track_2")["beat_path"] = "C:/Users/otro/Documents/ArtistOS/Proyectos/beat2.wav"
            track(store.data, "track_3")["beat_path"] = "Album/Demos/notas.txt"
        plan = self.connect().plan_files()
        self.assertEqual((plan.skipped, plan.pull, plan.push, plan.missing), (2, [], [], ["Album/Intro/beat1.mp3"]))

    def test_sin_beats_no_se_pregunta_nada_al_otro(self):
        for store in (self.a, self.b):
            for tid in BEATS:
                track(store.data, tid)["beat_path"] = ""
        session = self.connect()
        self.host.handlers.files = lambda body: (_ for _ in ()).throw(AssertionError("no debía preguntar"))
        plan = session.plan_files()
        self.assertEqual((plan.pull, plan.push, plan.same, plan.missing, plan.skipped), ([], [], 0, [], 0))

    def test_un_dispositivo_sin_archivos_no_da_error(self):
        self.a.files = None
        del self.a.files
        self.assertFalse(hasattr(self.a, "files"))
        plan = self.connect().plan_files()
        self.assertEqual((plan.pull, plan.push, plan.pending), ([], [], False))

    def test_si_el_otro_no_sincroniza_archivos_se_dice(self):
        del self.b.files
        session = self.connect()
        with self.assertRaises(net.SyncError) as ctx:
            session.plan_files()
        self.assertEqual(ctx.exception.status, 501)


class CancelarYCortesTest(BeatsBase):
    def watch_receiving(self):
        """Un Event que se activa cuando el servidor termina de atender una recepción de archivo (bien o mal).

        Esperar a «que no queden temporales» no vale: si el servidor aún no ha empezado, tampoco hay ninguno
        y la prueba seguiría antes de tiempo (falló una vez en Ubuntu por eso).
        """
        done, real = threading.Event(), self.host.handlers.file_receive

        def wrapped(rel, sha256, size, read):
            try:
                return real(rel, sha256, size, read)
            finally:
                done.set()

        self.host.handlers.file_receive = wrapped
        return done

    def test_cancelar_al_traer_no_deja_archivos_a_medias(self):
        data = os.urandom(sf.CHUNK * 6)
        self.put(self.root_b, BEATS["track_1"], data)
        session = self.connect()
        seen = []
        result = session.copy_files(session.plan_files(), progress=lambda d, t, n: seen.append(d),
                                    cancel=lambda: len(seen) >= 1)
        self.assertTrue(result.cancelled)
        self.assertEqual((result.pulled, result.bytes), (0, 0))
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))
        self.assertEqual(self.leftovers(self.root_a, self.root_b), [])

    def test_cancelar_al_mandar_no_deja_archivos_a_medias_en_el_otro(self):
        data = os.urandom(sf.CHUNK * 6)
        self.put(self.root_a, BEATS["track_2"], data)
        session = self.connect()
        received = self.watch_receiving()
        seen = []
        result = session.copy_files(session.plan_files(), progress=lambda d, t, n: seen.append(d),
                                    cancel=lambda: len(seen) >= 1)
        self.assertTrue(result.cancelled)
        self.assertTrue(received.wait(10), "el servidor no terminó de atender la recepción cortada")
        self.assertFalse(self.exists(self.root_b, BEATS["track_2"]))
        self.assertEqual(self.leftovers(self.root_a, self.root_b), [])
        # y el otro sigue funcionando: se puede volver a intentar
        result = session.copy_files(session.plan_files())
        self.assertEqual(result.pushed, 1)
        self.assertEqual(self.read(self.root_b, BEATS["track_2"]), data)

    def test_cancelar_antes_de_empezar(self):
        self.put(self.root_b, BEATS["track_1"], b"datos del beat")
        session = self.connect()
        result = session.copy_files(session.plan_files(), cancel=lambda: True)
        self.assertTrue(result.cancelled)
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))

    def test_si_el_otro_corta_a_mitad_no_se_guarda_nada_y_se_sigue_con_el_resto(self):
        d1, d2 = os.urandom(50_000), os.urandom(60_000)
        self.put(self.root_b, BEATS["track_1"], d1)
        self.put(self.root_b, BEATS["track_2"], d2)
        session = self.connect()
        plan = session.plan_files()
        real = self.host.handlers.file_open

        def cortado(body):
            f, size = real(body)
            if body["rel"] == BEATS["track_1"]:
                f.close()
                return io.BytesIO(d1[:1000]), size            # promete todo y manda solo un poco
            return f, size

        self.host.handlers.file_open = cortado
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, [r for r, _m in result.failed]), (1, [BEATS["track_1"]]))
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))
        self.assertEqual(self.read(self.root_a, BEATS["track_2"]), d2)
        self.assertEqual(self.leftovers(self.root_a), [])

    def test_un_archivo_que_llega_danado_no_se_guarda(self):
        data = os.urandom(20_000)
        self.put(self.root_b, BEATS["track_1"], data)
        session = self.connect()
        plan = session.plan_files()
        real = self.host.handlers.file_open
        self.host.handlers.file_open = lambda body: (lambda f_size: (f_size[0].close(), (
            io.BytesIO(bytes([data[0] ^ 1]) + data[1:]), f_size[1]))[1])(real(body))
        result = session.copy_files(plan)
        self.assertEqual(len(result.failed), 1)
        self.assertIn("dañado", result.failed[0][1])
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))
        self.assertEqual(self.leftovers(self.root_a), [])

    def test_si_el_archivo_cambia_despues_de_comparar_no_se_copia(self):
        self.put(self.root_b, BEATS["track_1"], os.urandom(10_000))
        session = self.connect()
        plan = session.plan_files()
        self.put(self.root_b, BEATS["track_1"], os.urandom(12_345))        # otro tamaño
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, len(result.failed)), (0, 1))
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))

    def test_si_aparece_en_el_destino_despues_de_comparar_no_se_pisa(self):
        self.put(self.root_b, BEATS["track_1"], os.urandom(10_000))
        session = self.connect()
        plan = session.plan_files()
        self.put(self.root_a, BEATS["track_1"], b"el mio")
        result = session.copy_files(plan)
        self.assertEqual((result.pulled, len(result.failed)), (0, 1))
        self.assertEqual(self.read(self.root_a, BEATS["track_1"]), b"el mio")

    def test_si_el_servidor_cae_se_avisa_y_se_para(self):
        self.put(self.root_b, BEATS["track_1"], os.urandom(10_000))
        self.put(self.root_b, BEATS["track_2"], os.urandom(10_000))
        session = self.connect()
        plan = session.plan_files()
        self.host.stop()
        result = session.copy_files(plan)
        self.assertTrue(result.interrupted)
        self.assertEqual(len(result.failed), 1)                           # no sigue insistiendo con el resto
        self.assertEqual(self.leftovers(self.root_a), [])

    def test_sin_espacio_aqui_no_se_descarga_nada(self):
        self.put(self.root_b, BEATS["track_1"], os.urandom(10_000))
        session = self.connect()
        plan = session.plan_files()
        self.a.files.has_space = lambda needed: False
        with self.assertRaises(net.SyncError) as ctx:
            session.copy_files(plan)
        self.assertEqual(ctx.exception.status, 507)
        self.assertFalse(self.exists(self.root_a, BEATS["track_1"]))

    def test_sin_espacio_en_el_otro_se_cuenta_como_error_de_ese_archivo(self):
        self.put(self.root_a, BEATS["track_2"], os.urandom(10_000))
        session = self.connect()
        plan = session.plan_files()
        self.b.files.has_space = lambda needed: False
        result = session.copy_files(plan)
        self.assertEqual(len(result.failed), 1)
        self.assertIn("espacio", result.failed[0][1])
        self.assertFalse(self.exists(self.root_b, BEATS["track_2"]))


class ServidorSeguroTest(BeatsBase):
    """Lo que un cliente emparejado malintencionado no puede conseguir."""

    def setUp(self):
        super().setUp()
        self.token = net.pair(LO, self.host.port, CODE)
        self.outside = os.path.dirname(self.root_b)

    def up(self, rel, data=b"contenido", digest=None, token="usar"):
        return net.upload(LO, self.host.port, rel, digest or sha(data), len(data), io.BytesIO(data).read,
                          self.token if token == "usar" else token)

    def test_no_se_puede_escribir_fuera_de_la_carpeta_ni_lo_que_no_es_audio(self):
        before = set(os.listdir(self.outside))
        for rel in ("../evil.mp3", "a/../../evil.mp3", "/evil.mp3", "C:/evil.mp3", "..\\evil.mp3", "A/evil.exe",
                    "A/evil.bat", "A/evil", "A/con.mp3", "A/b:c.mp3", ""):
            with self.subTest(rel=rel), self.assertRaises(net.SyncError) as ctx:
                self.up(rel)
            self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(set(os.listdir(self.outside)), before)
        self.assertEqual(os.listdir(self.root_b), [])

    def test_no_pisa_lo_que_ya_hay(self):
        self.put(self.root_b, "A/b.mp3", b"original")
        with self.assertRaises(net.SyncError) as ctx:
            self.up("A/b.mp3", b"otro contenido")
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(self.read(self.root_b, "A/b.mp3"), b"original")

    def test_un_archivo_que_no_coincide_con_su_huella_no_se_guarda(self):
        with self.assertRaises(net.SyncError) as ctx:
            self.up("A/b.mp3", b"contenido", digest=sha(b"otra cosa"))
        self.assertEqual(ctx.exception.status, 400)
        self.assertFalse(self.exists(self.root_b, "A/b.mp3"))
        self.assertEqual(self.leftovers(self.root_b), [])

    def test_sin_permiso_no_se_sube_ni_se_baja_nada(self):
        self.put(self.root_b, "A/b.mp3", b"secreto")
        for token in ("", "inventado"):
            with self.assertRaises(net.SyncError) as ctx:
                self.up("A/nuevo.mp3", token=token)
            self.assertEqual(ctx.exception.status, 401)
            with self.assertRaises(net.SyncError) as ctx:
                net.open_download(LO, self.host.port, "A/b.mp3", token)
            self.assertEqual(ctx.exception.status, 401)
        self.assertFalse(self.exists(self.root_b, "A/nuevo.mp3"))

    def test_no_se_puede_leer_fuera_de_la_carpeta(self):
        with open(os.path.join(self.outside, "secreto.mp3"), "wb") as f:
            f.write(b"fuera")
        self.addCleanup(os.remove, os.path.join(self.outside, "secreto.mp3"))
        for rel in ("../secreto.mp3", "/secreto.mp3", "A/../../secreto.mp3", "A/clave.txt"):
            with self.assertRaises(net.SyncError, msg=rel) as ctx:
                net.open_download(LO, self.host.port, rel, self.token)
            self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(net.SyncError) as ctx:
            net.open_download(LO, self.host.port, "A/no_esta.mp3", self.token)
        self.assertEqual(ctx.exception.status, 404)

    def test_descarga_correcta(self):
        data = os.urandom(70_000)
        self.put(self.root_b, "A/b.mp3", data)
        download = net.open_download(LO, self.host.port, "A/b.mp3", self.token)
        try:
            got = b""
            while True:
                chunk = download.read(sf.CHUNK)
                if not chunk:
                    break
                got += chunk
        finally:
            download.close()
        self.assertEqual((download.size, got), (len(data), data))

    def test_tamano_absurdo(self):
        for size in (0, -5, net.MAX_FILE + 1):
            with self.subTest(size=size), self.assertRaises((net.SyncError, ValueError, OSError)):
                net.upload(LO, self.host.port, "A/b.mp3", sha(b"x"), size, io.BytesIO(b"x").read, self.token)
        self.assertEqual(os.listdir(self.root_b), [])

    def test_lista_de_archivos_mal_formada(self):
        for body in ({}, {"rels": "A/b.mp3"}, {"rels": [1, 2]}, {"rels": ["a.mp3"] * (ss.MAX_FILES + 1)}):
            with self.subTest(body=str(body)[:40]), self.assertRaises(net.SyncError) as ctx:
                net.request(LO, self.host.port, "/files", body, token=self.token)
            self.assertEqual(ctx.exception.status, 400)

    def test_la_lista_ignora_rutas_peligrosas_sin_romper_nada(self):
        self.put(self.root_b, "A/b.mp3", b"hola")
        reply = net.request(LO, self.host.port, "/files", {"rels": ["A/b.mp3", "../x.mp3", "A/x.exe", "A/falta.mp3"]},
                            token=self.token)["files"]
        self.assertEqual(reply["A/b.mp3"], {"size": 4, "sha256": sha(b"hola")})
        self.assertEqual((reply["../x.mp3"], reply["A/x.exe"], reply["A/falta.mp3"]), (None, None, None))


if __name__ == "__main__":
    unittest.main()
