"""Pruebas de los archivos de audio de la sincronización (ADR 0010, tarea 8): solo disco, en carpetas temporales.

Nunca se lee ni se escribe la carpeta de proyectos real ni el artist_os_data.json real.
"""
import errno
import hashlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import sync_files as sf  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RutasTest(unittest.TestCase):
    def test_rutas_correctas(self):
        self.assertEqual(sf.clean_rel("Álbum/Tema 1/beat (v2).mp3"), "Álbum/Tema 1/beat (v2).mp3")
        self.assertEqual(sf.clean_rel("Album\\Tema\\x.WAV"), "Album/Tema/x.WAV")       # barras de Windows
        for ext in sf.AUDIO_EXT:
            self.assertEqual(sf.clean_rel(f"a/b{ext}"), f"a/b{ext}")

    def test_rutas_que_se_rechazan(self):
        bad = ["", None, 5, [], "/etc/beat.mp3", "\\beat.mp3", "C:/beat.mp3", "C:\\beat.mp3", "../beat.mp3",
               "a/../../beat.mp3", "a/..", "a/./beat.mp3", "./beat.mp3", "a//beat.mp3", "a/beat.mp3/",
               "a/beat.exe", "a/beat", "a/beat.mp3.txt", "a/beat.txt", "a/beat.flp", "a/script.bat",
               "a/con.mp3", "a/NUL.wav", "a/com1.mp3", "con/beat.mp3", "a/beat.mp3 ", "a/ beat.mp3", "a/beat.mp3.",
               "a/b:c.mp3", "a/b?c.mp3", "a/b*c.mp3", 'a/b"c.mp3', "a/b|c.mp3", "a/b<c.mp3", "a\x00b/c.mp3",
               "a\nb/c.mp3", "a/\tb.mp3", "x" * 121 + "/b.mp3", "a/" + "x" * 121 + ".mp3", "a/" * 160 + "b.mp3"]
        for rel in bad:
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                sf.clean_rel(rel)

    def test_full_path_queda_dentro_de_la_carpeta(self):
        root = tempfile.mkdtemp(dir=TMP)
        rel, path = sf.full_path(root, "Album/Tema/beat.mp3")
        self.assertEqual(rel, "Album/Tema/beat.mp3")
        self.assertTrue(path.startswith(os.path.realpath(root) + os.sep))
        self.assertTrue(path.endswith(os.path.join("Album", "Tema", "beat.mp3")))

    def test_un_enlace_simbolico_no_puede_sacarla_de_la_carpeta(self):
        root, outside = tempfile.mkdtemp(dir=TMP), tempfile.mkdtemp(dir=TMP)
        link = os.path.join(root, "Album")
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("No se pueden crear enlaces simbólicos aquí")
        with self.assertRaises(ValueError):
            sf.full_path(root, "Album/beat.mp3")


class ReferenciadosTest(unittest.TestCase):
    def test_recoge_los_beats_de_la_raiz_y_de_las_carpetas_sin_repetir(self):
        data = {"projects": [
            {"tracks": [{"beat_path": "A/T1/b1.mp3"}, {"beat_path": ""}, {"title": "sin beat"},
                        {"beat_path": "A\\T2\\b2.wav"}],
             "subfolders": [{"tracks": [{"beat_path": "A/T3/b3.flac"}, {"beat_path": "A/T1/b1.mp3"}]}]},
            {"tracks": [{"beat_path": "B/T/x.m4a"}], "subfolders": []}]}
        rels, skipped = sf.referenced(data)
        self.assertEqual(rels, ["A/T1/b1.mp3", "A/T2/b2.wav", "A/T3/b3.flac", "B/T/x.m4a"])
        self.assertEqual(skipped, 0)

    def test_recoge_tambien_la_mezcla_de_cada_tema(self):
        data = {"projects": [{"tracks": [{"beat_path": "A/T/base.mp3", "mix_path": "A/T/mezcla.wav"},
                                         {"mix_path": "A/T2/mezcla.wav"}, {"mix_path": "C:/fuera/mezcla.wav"}]}]}
        self.assertEqual(sf.referenced(data), (["A/T/base.mp3", "A/T/mezcla.wav", "A/T2/mezcla.wav"], 1))

    def test_las_rutas_que_no_se_pueden_copiar_se_cuentan_aparte(self):
        data = {"projects": [{"tracks": [{"beat_path": "C:/Users/x/Documents/beat.mp3"}, {"beat_path": "A/b.txt"},
                                         {"beat_path": "../fuera.mp3"}, {"beat_path": "A/ok.mp3"}]}]}
        self.assertEqual(sf.referenced(data), (["A/ok.mp3"], 3))

    def test_tolera_datos_raros(self):
        for data in (None, [], {}, {"projects": None}, {"projects": ["x", {"tracks": "no"}, {"tracks": [None, 3]}]},
                     {"projects": [{"subfolders": ["x", {"tracks": None}]}]}):
            self.assertEqual(sf.referenced(data), ([], 0))


class PlanTest(unittest.TestCase):
    def test_cada_caso(self):
        a, b, c = {"size": 10, "sha256": "a"}, {"size": 20, "sha256": "b"}, {"size": 20, "sha256": "otro"}
        local = {"solo_local.mp3": a, "igual.mp3": b, "distinto.mp3": b, "falta.mp3": None, "solo_remoto.mp3": None}
        remote = {"igual.mp3": b, "distinto.mp3": c, "solo_remoto.mp3": a, "falta.mp3": None,
                  "solo_local.mp3": None}
        plan = sf.make_plan(list(local), local, remote, skipped=2)
        self.assertEqual(plan.push, [("solo_local.mp3", 10, "a")])
        self.assertEqual(plan.pull, [("solo_remoto.mp3", 10, "a")])
        self.assertEqual((plan.same, plan.conflicts, plan.missing, plan.skipped),
                         (1, ["distinto.mp3"], ["falta.mp3"], 2))
        self.assertEqual((plan.pull_bytes, plan.push_bytes, plan.pending), (10, 10, True))

    def test_mismo_hash_pero_distinto_tamano_es_conflicto_y_lo_raro_del_otro_lado_cuenta_como_ausente(self):
        mine = {"size": 5, "sha256": "x"}
        plan = sf.make_plan(["a.mp3", "b.mp3"], {"a.mp3": mine, "b.mp3": None},
                            {"a.mp3": {"size": 6, "sha256": "x"}, "b.mp3": {"error": "ruta no válida"}})
        self.assertEqual((plan.conflicts, plan.missing, plan.pending), (["a.mp3"], ["b.mp3"], False))


class DiscoTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=TMP)
        self.files = sf.DiskFiles(self.root)

    def put(self, rel, data):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def leftovers(self):
        return [os.path.join(d, f) for d, _s, fs in os.walk(self.root) for f in fs if ".part" in f]

    def receive(self, rel, data, **kw):
        stream = io.BytesIO(data)
        return self.files.receive(rel, len(data), sha(data), stream.read, **kw)

    # -- describe y open_read
    def test_describe(self):
        self.assertIsNone(self.files.describe("A/no_esta.mp3"))
        self.put("A/b.mp3", b"hola")
        self.assertEqual(self.files.describe("A/b.mp3"), {"size": 4, "sha256": sha(b"hola")})
        with self.assertRaises(ValueError):
            self.files.describe("../b.mp3")

    def test_describe_vuelve_a_leer_si_el_archivo_cambia(self):
        self.put("A/b.mp3", b"uno")
        first = self.files.describe("A/b.mp3")
        self.put("A/b.mp3", b"dos y mas")
        self.assertNotEqual(self.files.describe("A/b.mp3")["sha256"], first["sha256"])

    def test_una_carpeta_con_nombre_de_audio_no_es_un_archivo(self):
        os.makedirs(os.path.join(self.root, "A", "falso.mp3"))
        self.assertIsNone(self.files.describe("A/falso.mp3"))

    def test_archivo_demasiado_grande(self):
        self.put("A/b.mp3", b"x" * 100)
        original, sf.MAX_FILE = sf.MAX_FILE, 50
        self.addCleanup(setattr, sf, "MAX_FILE", original)
        with self.assertRaises(ValueError):
            self.files.describe("A/b.mp3")

    def test_open_read(self):
        self.put("A/b.mp3", b"datos")
        f, size = self.files.open_read("A/b.mp3")
        with f:
            self.assertEqual((size, f.read()), (5, b"datos"))
        with self.assertRaises(FileNotFoundError):
            self.files.open_read("A/otro.mp3")
        with self.assertRaises(ValueError):
            self.files.open_read("../b.mp3")

    # -- receive
    def test_recibir_guarda_el_archivo_completo_y_crea_las_carpetas(self):
        data = os.urandom(sf.CHUNK * 2 + 123)
        seen = []
        self.receive("Album/Tema/beat.mp3", data, progress=seen.append)
        with open(os.path.join(self.root, "Album", "Tema", "beat.mp3"), "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual((sum(seen), len(seen)), (len(data), 3))
        self.assertEqual(self.leftovers(), [])

    def test_no_pisa_un_archivo_que_ya_existe(self):
        path = self.put("A/b.mp3", b"original")
        with self.assertRaises(FileExistsError):
            self.receive("A/b.mp3", b"nuevo y distinto")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"original")
        self.assertEqual(self.leftovers(), [])

    def test_si_el_archivo_aparece_mientras_se_recibe_no_se_pisa(self):
        data = os.urandom(sf.CHUNK * 2)
        stream = io.BytesIO(data)
        path = os.path.join(self.root, "A", "b.mp3")

        def read(n):
            if not os.path.exists(path):                       # alguien lo crea a mitad de la copia
                with open(path, "wb") as f:
                    f.write(b"llego antes")
            return stream.read(n)

        with self.assertRaises(FileExistsError):
            self.files.receive("A/b.mp3", len(data), sha(data), read)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"llego antes")
        self.assertEqual(self.leftovers(), [])

    def test_una_copia_cortada_no_deja_nada(self):
        data = os.urandom(sf.CHUNK * 2)
        with self.assertRaises(ValueError):
            self.files.receive("A/b.mp3", len(data), sha(data), io.BytesIO(data[:sf.CHUNK + 5]).read)
        self.assertFalse(os.path.exists(os.path.join(self.root, "A", "b.mp3")))
        self.assertEqual(self.leftovers(), [])

    def test_un_archivo_danado_no_se_guarda(self):
        data = os.urandom(1000)
        bad = bytes([data[0] ^ 1]) + data[1:]
        with self.assertRaises(ValueError):
            self.files.receive("A/b.mp3", len(data), sha(data), io.BytesIO(bad).read)
        self.assertFalse(os.path.exists(os.path.join(self.root, "A", "b.mp3")))
        self.assertEqual(self.leftovers(), [])

    def test_cancelar_no_deja_nada_a_medias(self):
        data = os.urandom(sf.CHUNK * 4)
        calls = []
        with self.assertRaises(sf.Cancelled):
            self.receive("A/b.mp3", data, progress=calls.append, cancel=lambda: len(calls) >= 1)
        self.assertFalse(os.path.exists(os.path.join(self.root, "A", "b.mp3")))
        self.assertEqual(self.leftovers(), [])

    def test_si_la_lectura_falla_no_deja_nada(self):
        def read(n):
            raise ConnectionResetError("se cayó la wifi")

        with self.assertRaises(ConnectionResetError):
            self.files.receive("A/b.mp3", 100, sha(b"x" * 100), read)
        self.assertEqual(self.leftovers(), [])

    def test_argumentos_no_validos(self):
        data = b"abc"
        for rel, size, digest in (("../b.mp3", 3, sha(data)), ("/b.mp3", 3, sha(data)), ("A/b.exe", 3, sha(data)),
                                  ("A/b.mp3", 0, sha(data)), ("A/b.mp3", -1, sha(data)), ("A/b.mp3", True, sha(data)),
                                  ("A/b.mp3", "3", sha(data)), ("A/b.mp3", sf.MAX_FILE + 1, sha(data)),
                                  ("A/b.mp3", 3, "corto"), ("A/b.mp3", 3, None)):
            with self.subTest(rel=rel, size=size, digest=digest), self.assertRaises(ValueError):
                self.files.receive(rel, size, digest, io.BytesIO(data).read)
        self.assertEqual(os.listdir(self.root), [])               # ni siquiera se crearon carpetas

    def test_sin_espacio_no_se_crea_nada(self):
        self.files.has_space = lambda needed: False
        with self.assertRaises(OSError) as ctx:
            self.receive("A/b.mp3", b"datos")
        self.assertEqual(ctx.exception.errno, errno.ENOSPC)
        self.assertEqual(os.listdir(self.root), [])

    def test_espacio(self):
        self.assertTrue(self.files.has_space(1))
        self.assertFalse(self.files.has_space(1 << 60))
        sf.DiskFiles(os.path.join(self.root, "aun", "no", "existe")).has_space(1)    # sube hasta una carpeta real


class FormatoTest(unittest.TestCase):
    def test_el_tope_de_archivo_es_el_mismo_en_la_red_y_en_el_disco(self):
        from modules import sync_net
        self.assertEqual(sync_net.MAX_FILE, sf.MAX_FILE)


if __name__ == "__main__":
    unittest.main()
