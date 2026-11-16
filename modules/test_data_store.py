"""Pruebas de la capa de datos. Todo ocurre en carpetas temporales: nunca se lee ni se
escribe el artist_os_data.json real."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402

LOGGER = "artistos.data_store"


class Base(unittest.TestCase):
    """Cada prueba trabaja con su propia carpeta y con la caché vacía."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self._saved = (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR,
                       ds.SCHEMA_VERSION, dict(ds._MIGRATIONS))
        ds.BASE_DIR = self.dir
        ds.DATA_FILE = os.path.join(self.dir, "artist_os_data.json")
        ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
        ds.MUSIC_DIR = os.path.join(self.dir, "Proyectos")
        ds._cache = None

    def tearDown(self):
        (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR,
         ds.SCHEMA_VERSION, migrations) = self._saved
        ds._MIGRATIONS.clear()
        ds._MIGRATIONS.update(migrations)
        ds._cache = None

    def write(self, content):
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def on_disk(self):
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            return json.load(f)


class CargaTest(Base):
    def test_sin_archivo_devuelve_datos_por_defecto_y_no_escribe(self):
        data = ds.get_data()
        self.assertEqual(data["schema_version"], ds.SCHEMA_VERSION)
        self.assertEqual(data["projects"], [])
        self.assertFalse(os.path.exists(ds.DATA_FILE))

    def test_la_cache_es_compartida(self):
        self.assertIs(ds.get_data(), ds.get_data())

    def test_json_corrupto_se_guarda_como_bak_y_se_empieza_de_cero(self):
        self.write("{esto no es json")
        with self.assertLogs(LOGGER, level="WARNING"):
            data = ds.get_data()
        self.assertEqual(data["projects"], [])
        with open(ds.DATA_FILE + ".bak", encoding="utf-8") as f:
            self.assertEqual(f.read(), "{esto no es json")

    def test_raiz_que_no_es_un_objeto_se_trata_como_corrupto(self):
        self.write([1, 2, 3])
        with self.assertLogs(LOGGER, level="WARNING"):
            data = ds.get_data()
        self.assertIsInstance(data, dict)
        self.assertTrue(os.path.exists(ds.DATA_FILE + ".bak"))

    def test_primera_ejecucion_copia_la_semilla(self):
        seed = os.path.join(self.dir, "semilla.json")
        with open(seed, "w", encoding="utf-8") as f:
            json.dump({"projects": [{"name": "Demo"}]}, f)
        ds.BUNDLED_FILE = seed
        data = ds.get_data()
        self.assertEqual(data["projects"][0]["name"], "Demo")
        self.assertTrue(os.path.exists(ds.DATA_FILE))

    def test_normalize_rellena_lo_que_falta(self):
        self.write({"projects": [{"name": "Mi disco"}], "events": "no es una lista",
                    "contacts": [{"name": "Ana"}]})
        data = ds.get_data()
        proj = data["projects"][0]
        self.assertTrue(proj["id"].startswith("proj_"))
        self.assertEqual(proj["folder"], "Mi_disco")
        self.assertEqual(proj["tracks"], [])
        self.assertEqual(data["events"], [])
        self.assertEqual(data["theme_mode"], "Oscuro")
        self.assertEqual(data["contacts"], [{"name": "Ana"}])

    def test_cada_evento_recibe_su_expediente_financiero(self):
        self.write({"events": [{"title": "Bolo", "cache": 300}]})
        data = ds.get_data()
        fin = data["finances"][0]
        self.assertEqual(fin["event_id"], data["events"][0]["id"])
        self.assertEqual(ds.finance_totals(fin), (300.0, 0, 300.0))


class FichaProyectoTest(Base):
    """Claves de ControlRoom › Producer: se añaden con valor por defecto, sin migración."""

    def proyecto_antiguo(self):
        return {"schema_version": 1, "projects": [
            {"id": "proj_a", "name": "Álbum", "tracks": [{"title": "Intro"}, {"title": "Outro"}],
             "subfolders": [{"name": "Demos", "tracks": [{"title": "Demo 1"}]}]},
            {"id": "proj_b", "name": "Single", "tracks": [{"title": "Single"}]},
        ]}

    def todos_los_temas(self, data):
        return [t for p in data["projects"]
                for t in p["tracks"] + [t for s in p["subfolders"] for t in s["tracks"]]]

    def test_proyecto_antiguo_recibe_la_ficha_vacia(self):
        self.write(self.proyecto_antiguo())
        proj = ds.get_data()["projects"][0]
        self.assertEqual(proj["target_date"], "")
        self.assertEqual(proj["notes"], "")
        self.assertEqual(proj["team"], [])

    def test_temas_sin_id_reciben_uno_unico_en_raiz_y_subcarpetas(self):
        self.write(self.proyecto_antiguo())
        ids = [t["id"] for t in self.todos_los_temas(ds.get_data())]
        self.assertEqual(len(ids), 4)
        self.assertTrue(all(i.startswith("track_") for i in ids))
        self.assertEqual(len(set(ids)), 4)

    def test_no_se_pisan_los_valores_existentes(self):
        team = [{"contact_id": "c_1", "role": "Mezcla"}]
        self.write({"projects": [{
            "name": "Álbum", "target_date": "2027-03-01", "notes": "Hablar con el manager", "team": team,
            "tracks": [{"id": "track_fijo", "title": "Intro"}],
            "subfolders": [{"name": "Demos", "tracks": [{"id": "track_demo", "title": "Demo"}]}],
        }]})
        proj = ds.get_data()["projects"][0]
        self.assertEqual(proj["target_date"], "2027-03-01")
        self.assertEqual(proj["notes"], "Hablar con el manager")
        self.assertEqual(proj["team"], team)
        self.assertEqual(proj["tracks"][0]["id"], "track_fijo")
        self.assertEqual(proj["subfolders"][0]["tracks"][0]["id"], "track_demo")

    def test_no_sube_la_version_ni_migra_y_los_ids_se_conservan_al_guardar(self):
        self.write(self.proyecto_antiguo())
        ids = [t["id"] for t in self.todos_los_temas(ds.get_data())]
        ds.save_data()
        disco = self.on_disk()
        self.assertEqual(disco["schema_version"], 1)
        self.assertFalse(os.path.exists(ds.DATA_FILE + ".v1.bak"))
        self.assertEqual(disco["projects"][0]["team"], [])
        ds._cache = None  # recarga: los ids guardados no cambian
        self.assertEqual([t["id"] for t in self.todos_los_temas(ds.get_data())], ids)


class EsquemaTest(Base):
    def test_json_antiguo_sin_version_pasa_a_la_actual_sin_perder_datos(self):
        self.write({"theme_mode": "Vintage", "contacts": [{"name": "Ana"}], "player": {"volume": 0.5}})
        data = ds.get_data()
        self.assertEqual(data["schema_version"], ds.SCHEMA_VERSION)
        self.assertEqual(data["theme_mode"], "Vintage")
        self.assertEqual(data["player"], {"volume": 0.5})
        self.assertFalse(os.path.exists(ds.DATA_FILE + ".v0.bak"))  # sin migración no hay copia
        ds.save_data()
        self.assertEqual(self.on_disk()["schema_version"], ds.SCHEMA_VERSION)

    def test_version_mas_nueva_se_respeta_y_se_avisa(self):
        self.write({"schema_version": 99, "contacts": [{"name": "Ana"}], "campo_futuro": 1})
        with self.assertLogs(LOGGER, level="WARNING") as logs:
            data = ds.get_data()
        self.assertIn("99", logs.output[0])
        self.assertEqual(data["schema_version"], 99)
        self.assertEqual(data["campo_futuro"], 1)
        ds.save_data()
        self.assertEqual(self.on_disk()["schema_version"], 99)

    def test_version_no_valida_se_trata_como_cero(self):
        for bad in ("uno", None, True, -3, 1.5):
            with self.subTest(bad=bad):
                ds._cache = None
                self.write({"schema_version": bad})
                with self.assertLogs(LOGGER, level="WARNING"):
                    self.assertEqual(ds.get_data()["schema_version"], ds.SCHEMA_VERSION)

    def test_las_migraciones_se_aplican_en_orden_y_dejan_copia(self):
        ds.SCHEMA_VERSION = 3
        steps = []

        def uno_a_dos(data):
            steps.append("1->2")
            data["contactos"] = data.pop("contacts")

        def dos_a_tres(data):
            steps.append("2->3")
            data["contacts"] = [{"name": c} for c in data.pop("contactos")]

        ds._MIGRATIONS.update({1: uno_a_dos, 2: dos_a_tres})
        self.write({"schema_version": 1, "contacts": ["Ana", "Luis"]})
        data = ds.get_data()
        self.assertEqual(steps, ["1->2", "2->3"])
        self.assertEqual(data["schema_version"], 3)
        self.assertEqual(data["contacts"], [{"name": "Ana"}, {"name": "Luis"}])
        with open(ds.DATA_FILE + ".v1.bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["contacts"], ["Ana", "Luis"])

    def test_solo_se_aplican_las_migraciones_que_faltan(self):
        ds.SCHEMA_VERSION = 3
        steps = []
        ds._MIGRATIONS.update({1: lambda d: steps.append(1), 2: lambda d: steps.append(2)})
        self.write({"schema_version": 2})
        ds.get_data()
        self.assertEqual(steps, [2])

    def test_una_migracion_que_falla_no_deja_datos_a_medias(self):
        ds.SCHEMA_VERSION = 2

        def rota(data):
            data["contacts"] = "a medias"
            raise RuntimeError("migración rota")

        ds._MIGRATIONS[1] = rota
        original = {"schema_version": 1, "contacts": [{"name": "Ana"}]}
        self.write(original)
        with self.assertLogs(LOGGER, level="ERROR"), self.assertRaises(RuntimeError):
            ds.get_data()
        self.assertIsNone(ds._cache)
        self.assertEqual(self.on_disk(), original)  # el archivo sigue intacto


class GuardadoTest(Base):
    def test_guardar_y_volver_a_cargar_conserva_los_datos(self):
        ds.get_data()["contacts"].append({"name": "Íñigo Muñoz"})
        ds.save_data()
        ds._cache = None
        self.assertEqual(ds.get_data()["contacts"], [{"name": "Íñigo Muñoz"}])
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertIn("Íñigo Muñoz", f.read())  # sin \\u escapes

    def test_si_falla_la_escritura_el_archivo_anterior_queda_intacto(self):
        ds.get_data()["contacts"].append({"name": "Ana"})
        ds.save_data()
        before = self.on_disk()
        ds.get_data()["contacts"].append({"no_serializable": object()})
        with self.assertRaises(TypeError):
            ds.save_data()
        self.assertEqual(self.on_disk(), before)
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])


class RutasTest(Base):
    def mk(self, *parts):
        path = os.path.join(ds.MUSIC_DIR, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("x")
        return path

    def test_safe_name(self):
        self.assertEqual(ds.safe_name('Mi tema: "final"?'), "Mi_tema_final")
        self.assertEqual(ds.safe_name(""), "Sin_titulo")
        self.assertEqual(ds.safe_name(None), "Sin_titulo")

    def test_dentro_de_la_carpeta_de_musica_se_guarda_relativa(self):
        path = self.mk("Album", "tema.mp3")
        self.assertEqual(ds.to_stored_path(path), "Album/tema.mp3")
        self.assertEqual(ds.resolve_path("Album/tema.mp3"), path)

    def test_fuera_de_la_carpeta_de_musica_se_guarda_absoluta(self):
        outside = os.path.join(self.dir, "fuera.mp3")
        self.assertEqual(ds.to_stored_path(outside), outside.replace("\\", "/"))
        self.assertEqual(ds.to_stored_path(""), "")

    def test_ruta_heredada_de_otro_equipo_se_resuelve(self):
        path = self.mk("Album", "tema.mp3")
        legacy = "C:/Users/otra_persona/Documents/ArtistOS/Proyectos/Album/tema.mp3"
        self.assertEqual(ds.resolve_path(legacy), path)

    def test_ultimo_recurso_busca_por_nombre(self):
        path = self.mk("Otra", "Carpeta", "suelto.mp3")
        self.assertEqual(ds.resolve_path("Album/suelto.mp3"), path)

    def test_ruta_inexistente_devuelve_cadena_vacia(self):
        self.assertEqual(ds.resolve_path("Album/no_existe.mp3"), "")
        self.assertEqual(ds.resolve_path(""), "")

    def test_import_file_copia_a_la_carpeta_del_tema(self):
        src = os.path.join(self.dir, "beat.mp3")
        with open(src, "w") as f:
            f.write("x")
        dest_folder = os.path.join(ds.MUSIC_DIR, "Album", "Tema")
        self.assertEqual(ds.import_file(src, dest_folder), "Album/Tema/beat.mp3")
        self.assertTrue(os.path.isfile(os.path.join(dest_folder, "beat.mp3")))


class DatosQueViajanTest(Base):
    """Claves del dispositivo (LOCAL_KEYS) frente a los datos que se exportan o sincronizan."""

    def local(self):
        return {"schema_version": ds.SCHEMA_VERSION, "theme_mode": "Vintage",
                "player": {"volume": 0.3, "last_volume": 0.3, "repeat": "one"},
                "laselecta": {"output_dir": "C:/aqui", "playlists": [{"id": "pl_1", "name": "warmup"}]},
                "projects": [{"id": "proj_a", "name": "Local", "tracks": [{"id": "track_a", "lyrics": "aquí"}]}],
                "contacts": [{"id": "cont_a", "name": "Ana"}], "events": [], "finances": []}

    def incoming(self):
        return {"schema_version": ds.SCHEMA_VERSION,
                "projects": [{"id": "proj_b", "name": "Del otro", "tracks": [{"lyrics": "allí"}]}],
                "contacts": [], "events": [{"id": "evt_b", "title": "Bolo", "cache": 100.0}], "finances": []}

    def test_lo_que_viaja_no_lleva_claves_locales(self):
        self.write(self.local())
        shared = ds.shared_data()
        for key in ds.LOCAL_KEYS:
            self.assertNotIn(key, shared)
        self.assertEqual(shared["schema_version"], ds.SCHEMA_VERSION)
        self.assertEqual(shared["projects"][0]["id"], "proj_a")
        self.assertEqual(shared["contacts"][0]["name"], "Ana")

    def test_lo_que_viaja_es_una_copia(self):
        self.write(self.local())
        shared = ds.shared_data()
        shared["projects"][0]["tracks"][0]["lyrics"] = "cambiada"
        shared["projects"].clear()
        self.assertEqual(ds.get_data()["projects"][0]["tracks"][0]["lyrics"], "aquí")

    def test_aplicar_sustituye_lo_compartido_y_conserva_lo_local(self):
        self.write(self.local())
        data = ds.get_data()
        result = ds.apply_shared(self.incoming())
        self.assertIs(result, data)             # mismo diccionario: los módulos guardan referencias
        self.assertIs(ds.get_data(), data)
        self.assertEqual([p["id"] for p in data["projects"]], ["proj_b"])
        self.assertEqual(data["contacts"], [])
        self.assertEqual(data["theme_mode"], "Vintage")
        self.assertEqual(data["player"], {"volume": 0.3, "last_volume": 0.3, "repeat": "one"})
        self.assertEqual(data["laselecta"]["playlists"][0]["name"], "warmup")

    def test_aplicar_normaliza_lo_recibido(self):
        self.write(self.local())
        data = ds.apply_shared(self.incoming())
        proj = data["projects"][0]
        self.assertEqual(proj["team"], [])
        self.assertTrue(proj["tracks"][0]["id"].startswith("track_"))
        self.assertEqual([f["event_id"] for f in data["finances"]], ["evt_b"])

    def test_aplicar_ignora_las_claves_locales_recibidas(self):
        self.write(self.local())
        incoming = self.incoming()
        incoming.update(theme_mode="Clasico", player={"volume": 1.0}, laselecta={"output_dir": "/otro"})
        data = ds.apply_shared(incoming)
        self.assertEqual(data["theme_mode"], "Vintage")
        self.assertEqual(data["player"]["volume"], 0.3)
        self.assertEqual(data["laselecta"]["output_dir"], "C:/aqui")

    def test_aplicar_conserva_claves_desconocidas_y_quita_las_que_no_llegan(self):
        local = self.local()
        local["clave_vieja"] = [1]
        self.write(local)
        incoming = self.incoming()
        incoming["clave_futura"] = {"x": 1}
        del incoming["contacts"]
        data = ds.apply_shared(incoming)
        self.assertEqual(data["clave_futura"], {"x": 1})
        self.assertNotIn("clave_vieja", data)
        self.assertEqual(data["contacts"], [])   # la rellena _normalize

    def test_aplicar_no_comparte_objetos_con_lo_recibido(self):
        self.write(self.local())
        incoming = self.incoming()
        data = ds.apply_shared(incoming)
        incoming["projects"][0]["name"] = "tocado después"
        self.assertEqual(data["projects"][0]["name"], "Del otro")

    def test_aplicar_no_escribe_en_disco(self):
        self.write(self.local())
        ds.apply_shared(self.incoming())
        self.assertEqual(self.on_disk()["projects"][0]["id"], "proj_a")
        ds.save_data()
        saved = self.on_disk()
        self.assertEqual(saved["projects"][0]["id"], "proj_b")
        self.assertEqual(saved["theme_mode"], "Vintage")

    def test_otra_version_de_esquema_se_rechaza_sin_cambiar_nada(self):
        self.write(self.local())
        before = json.dumps(ds.get_data(), sort_keys=True)
        for version in (ds.SCHEMA_VERSION + 1, ds.SCHEMA_VERSION - 1, None, "1", True):
            incoming = self.incoming()
            incoming["schema_version"] = version
            with self.assertRaises(ValueError):
                ds.apply_shared(incoming)
        incoming = self.incoming()
        del incoming["schema_version"]
        with self.assertRaises(ValueError):
            ds.apply_shared(incoming)
        self.assertEqual(json.dumps(ds.get_data(), sort_keys=True), before)

    def test_si_el_archivo_local_es_de_otra_version_no_se_aplica(self):
        local = self.local()
        local["schema_version"] = ds.SCHEMA_VERSION + 1
        self.write(local)
        with self.assertLogs(LOGGER, level="WARNING"):
            ds.get_data()
        with self.assertRaises(ValueError):
            ds.apply_shared(self.incoming())
        self.assertEqual(ds.get_data()["projects"][0]["id"], "proj_a")

    def test_lo_que_no_es_un_objeto_se_rechaza(self):
        self.write(self.local())
        for bad in (None, [], "texto", 3):
            with self.assertRaises(ValueError):
                ds.apply_shared(bad)
        self.assertEqual(ds.get_data()["projects"][0]["id"], "proj_a")

    def test_datos_mal_formados_dejan_todo_como_estaba(self):
        self.write(self.local())
        data = ds.get_data()
        before = json.dumps(data, sort_keys=True)
        incoming = self.incoming()
        incoming["projects"] = [{"id": "proj_ok", "name": "Bien"}, "esto no es un proyecto"]
        with self.assertLogs(LOGGER, level="WARNING"):
            with self.assertRaises(ValueError):
                ds.apply_shared(incoming)
        self.assertIs(ds.get_data(), data)
        self.assertEqual(json.dumps(data, sort_keys=True), before)

    def test_ida_y_vuelta_entre_dos_dispositivos(self):
        self.write(self.local())
        shared = json.loads(json.dumps(ds.shared_data()))   # como si viajara por la red
        ds._cache = None
        self.write({"schema_version": ds.SCHEMA_VERSION, "theme_mode": "Oscuro", "projects": []})
        data = ds.apply_shared(shared)
        self.assertEqual(data["theme_mode"], "Oscuro")
        self.assertEqual(data["projects"][0]["tracks"][0]["lyrics"], "aquí")
        self.assertEqual(ds.shared_data(), shared)


if __name__ == "__main__":
    unittest.main()
