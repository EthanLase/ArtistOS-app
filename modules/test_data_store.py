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
        self.assertEqual([c["name"] for c in data["contacts"]], ["Ana"])
        self.assertTrue(data["contacts"][0]["id"].startswith("cont_"))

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

    def test_los_ids_se_conservan_al_guardar_y_recargar(self):
        self.write(self.proyecto_antiguo())
        ids = [t["id"] for t in self.todos_los_temas(ds.get_data())]
        ds.save_data()
        disco = self.on_disk()
        self.assertEqual(disco["schema_version"], ds.SCHEMA_VERSION)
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
        self.assertTrue(os.path.exists(ds.DATA_FILE + ".v0.bak"))  # un archivo sin versión se migra: hay copia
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
        self.assertEqual([c["name"] for c in data["contacts"]], ["Ana", "Luis"])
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
        contact = ds.get_data()["contacts"][0]
        self.assertEqual(contact["name"], "Íñigo Muñoz")
        self.assertTrue(contact["id"].startswith("cont_"))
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

    def test_sin_buscar_por_nombre_no_sirve_otro_archivo(self):
        self.mk("Otra", "Carpeta", "suelto.mp3")
        self.assertEqual(ds.resolve_path("Album/suelto.mp3", by_name=False), "")

    def test_la_ruta_esperada_no_se_sustituye_por_otra(self):
        self.mk("Otra", "suelto.mp3")
        self.assertEqual(ds.expected_path("Album/suelto.mp3"),
                         os.path.join(ds.MUSIC_DIR, "Album", "suelto.mp3"))
        outside = os.path.join(self.dir, "suelto.mp3").replace("\\", "/")
        self.assertEqual(ds.expected_path(outside), outside)
        self.assertEqual(ds.expected_path(""), "")

    def test_la_ruta_esperada_resuelve_las_heredadas(self):
        path = self.mk("Album", "tema.mp3")
        self.assertEqual(ds.expected_path("Album/tema.mp3"), path)
        legacy = "C:/Users/otra_persona/Documents/ArtistOS/Proyectos/Album/tema.mp3"
        self.assertEqual(ds.expected_path(legacy), path)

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


def load_data_store(env, home):
    """Carga una copia aparte de data_store con esas variables de entorno y ese «~», sin tocar la de las pruebas."""
    import importlib.util
    from unittest import mock
    spec = importlib.util.spec_from_file_location("ds_probe", os.path.join(HERE, "data_store.py"))
    probe = importlib.util.module_from_spec(spec)
    clean = {k: v for k, v in os.environ.items() if k not in ("FLET_APP_STORAGE_DATA", "FLET_PLATFORM")}
    with mock.patch.dict(os.environ, {**clean, **env}, clear=True), \
            mock.patch("os.path.expanduser", lambda p: p.replace("~", home, 1)):
        spec.loader.exec_module(probe)
    return probe


class CarpetaDeMusicaTest(unittest.TestCase):
    """Dónde busca la música cada forma de abrir la app (arreglo del .exe, 2026-12-06)."""

    def setUp(self):
        self.home = tempfile.mkdtemp(dir=TMP)
        self.store = os.path.join(self.home, "Documents", "flet", "artistos")
        self.documents = os.path.join(self.home, "Documents", "ArtistOS", "Proyectos")

    def put(self, *parts):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("x")
        return path

    def test_desde_vscode_la_musica_esta_en_documentos_y_los_datos_junto_al_codigo(self):
        probe = load_data_store({}, self.home)
        self.assertEqual(probe.MUSIC_DIR, self.documents)
        self.assertEqual(probe.BASE_DIR, os.path.dirname(HERE))
        self.assertEqual(probe.EXTRA_MUSIC_DIRS, ())

    def test_el_exe_busca_la_musica_en_documentos_como_vscode(self):
        probe = load_data_store({"FLET_APP_STORAGE_DATA": self.store, "FLET_PLATFORM": "windows"}, self.home)
        self.assertEqual(probe.MUSIC_DIR, self.documents)
        self.assertEqual(probe.BASE_DIR, self.store)                    # los datos, en su carpeta de siempre
        beat = self.put(self.documents, "Album Debut", "Tema", "beat.mp3")
        self.assertEqual(probe.resolve_path("Album Debut/Tema/beat.mp3"), beat)
        self.assertEqual(probe.to_stored_path(beat), "Album Debut/Tema/beat.mp3")

    def test_el_exe_sigue_encontrando_lo_que_quedo_en_su_carpeta_de_datos(self):
        probe = load_data_store({"FLET_APP_STORAGE_DATA": self.store, "FLET_PLATFORM": "windows"}, self.home)
        old = self.put(self.store, "Proyectos", "Album", "recibido.mp3")
        self.assertEqual(probe.resolve_path("Album/recibido.mp3", by_name=False), old)
        self.assertEqual(probe.resolve_path("C:/Users/x/Documents/ArtistOS/Proyectos/Album/recibido.mp3",
                                            by_name=False), old)
        self.assertEqual(probe.expected_path("Album/otro.mp3"),
                         os.path.join(self.documents, "Album", "otro.mp3"))      # lo nuevo va a Documentos

    def test_si_esta_en_los_dos_sitios_gana_documentos(self):
        probe = load_data_store({"FLET_APP_STORAGE_DATA": self.store, "FLET_PLATFORM": "macos"}, self.home)
        self.put(self.store, "Proyectos", "Album", "beat.mp3")
        beat = self.put(self.documents, "Album", "beat.mp3")
        self.assertEqual(probe.resolve_path("Album/beat.mp3"), beat)

    def test_android_no_cambia(self):
        probe = load_data_store({"FLET_APP_STORAGE_DATA": self.store, "FLET_PLATFORM": "android"}, self.home)
        self.assertEqual(probe.MUSIC_DIR, os.path.join(self.store, "Proyectos"))
        self.assertEqual(probe.EXTRA_MUSIC_DIRS, ())
        self.assertFalse(probe.PACKAGED_DESKTOP)

    def test_las_pruebas_sin_flet_platform_no_tocan_documentos(self):
        probe = load_data_store({"FLET_APP_STORAGE_DATA": self.store}, self.home)
        self.assertEqual(probe.MUSIC_DIR, os.path.join(self.store, "Proyectos"))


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


class ExportarImportarTest(Base):
    """Exportar e importar a mano (ADR 0010, tarea 3)."""

    def device_a(self):
        return {"schema_version": ds.SCHEMA_VERSION, "theme_mode": "Vintage",
                "player": {"volume": 0.3},
                "projects": [{"id": "proj_a", "name": "Del PC", "tracks": [{"id": "track_a", "lyrics": "aquí"}],
                              "subfolders": [{"name": "Demos", "tracks": [{"id": "track_b", "lyrics": "demo"}]}]}],
                "contacts": [{"id": "cont_a", "name": "Ana"}], "events": [], "finances": []}

    def device_b(self):
        return {"schema_version": ds.SCHEMA_VERSION, "theme_mode": "Oscuro",
                "projects": [{"id": "proj_b", "name": "Del móvil"}],
                "contacts": [], "events": [], "finances": []}

    def exported(self, name="datos.json"):
        """Exporta el dispositivo A a un archivo y deja cargado el B."""
        self.write(self.device_a())
        path = os.path.join(self.dir, name)
        ds.export_shared(path)
        ds._cache = None
        self.write(self.device_b())
        return path

    def backups(self):
        return [f for f in os.listdir(self.dir) if ".import-" in f and f.endswith(".bak")]

    def test_exportar_escribe_el_sobre_sin_claves_locales(self):
        self.write(self.device_a())
        path = os.path.join(self.dir, "datos.json")
        ds.export_shared(path)
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["formato"], ds.EXPORT_FORMAT)
        self.assertRegex(payload["exportado"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        self.assertEqual(payload["datos"]["schema_version"], ds.SCHEMA_VERSION)
        self.assertEqual(payload["datos"]["projects"][0]["id"], "proj_a")
        for key in ds.LOCAL_KEYS:
            self.assertNotIn(key, payload["datos"])

    def test_no_se_puede_exportar_encima_del_archivo_de_datos(self):
        self.write(self.device_a())
        before = self.on_disk()
        with self.assertRaises(ValueError):
            ds.export_shared(ds.DATA_FILE)
        self.assertEqual(self.on_disk(), before)

    def test_read_export_acepta_una_exportacion_y_no_toca_los_datos(self):
        path = self.exported()
        before = json.dumps(ds.get_data(), sort_keys=True)
        payload = ds.read_export(path)
        self.assertEqual(payload["datos"]["projects"][0]["id"], "proj_a")
        self.assertEqual(json.dumps(ds.get_data(), sort_keys=True), before)
        self.assertEqual(self.backups(), [])

    def test_read_export_rechaza_lo_que_no_es_una_exportacion(self):
        self.write(self.device_b())
        envelope = {"formato": ds.EXPORT_FORMAT, "datos": {"schema_version": ds.SCHEMA_VERSION}}
        cases = {
            "no existe": None,
            "no es json": "{esto no es json",
            "lista": "[1, 2]",
            "el json de datos de la app, sin sobre": json.dumps(self.device_a()),
            "otro formato": json.dumps({**envelope, "formato": "otra-cosa"}),
            "datos no es un objeto": json.dumps({**envelope, "datos": [1]}),
            "sin version": json.dumps({"formato": ds.EXPORT_FORMAT, "datos": {"projects": []}}),
            "version nueva": json.dumps({**envelope, "datos": {"schema_version": ds.SCHEMA_VERSION + 1}}),
            "version antigua": json.dumps({**envelope, "datos": {"schema_version": 0}}),
            "version booleana": json.dumps({**envelope, "datos": {"schema_version": True}}),
        }
        for name, content in cases.items():
            path = os.path.join(self.dir, "x.json")
            if content is None:
                path = os.path.join(self.dir, "no_existe.json")
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            with self.subTest(name), self.assertRaises(ValueError):
                ds.read_export(path)
        self.assertEqual(ds.get_data()["projects"][0]["id"], "proj_b")

    def test_read_export_rechaza_archivos_demasiado_grandes(self):
        path = self.exported()
        original = ds.MAX_IMPORT_BYTES
        ds.MAX_IMPORT_BYTES = 10
        try:
            with self.assertRaises(ValueError):
                ds.read_export(path)
        finally:
            ds.MAX_IMPORT_BYTES = original

    def test_ida_y_vuelta_sustituye_lo_compartido_guarda_y_deja_copia(self):
        path = self.exported()
        data = ds.get_data()
        backup = ds.import_shared(ds.read_export(path))
        self.assertIs(ds.get_data(), data)
        self.assertEqual([p["id"] for p in data["projects"]], ["proj_a"])
        self.assertEqual(data["contacts"][0]["name"], "Ana")
        self.assertEqual(data["theme_mode"], "Oscuro")  # lo local no cambia
        self.assertEqual(self.on_disk()["projects"][0]["id"], "proj_a")
        self.assertEqual(self.on_disk()["theme_mode"], "Oscuro")
        # la copia previa tiene lo que había antes de importar
        self.assertEqual(self.backups(), [os.path.basename(backup)])
        with open(backup, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["projects"][0]["id"], "proj_b")

    def test_importar_datos_mal_formados_no_cambia_nada_ni_deja_copia(self):
        path = self.exported()
        payload = ds.read_export(path)
        payload["datos"]["projects"] = [{"id": "proj_ok"}, "esto no es un proyecto"]
        before_mem = json.dumps(ds.get_data(), sort_keys=True)
        before_disk = self.on_disk()
        with self.assertLogs(LOGGER, level="WARNING"):
            with self.assertRaises(ValueError):
                ds.import_shared(payload)
        self.assertEqual(json.dumps(ds.get_data(), sort_keys=True), before_mem)
        self.assertEqual(self.on_disk(), before_disk)
        self.assertEqual(self.backups(), [])

    def test_solo_se_guardan_las_ultimas_copias_de_importacion(self):
        path = self.exported()
        old = [f"{ds.DATA_FILE}.import-2020010{i}-000000.bak" for i in range(1, 8)]
        keep = [ds.DATA_FILE + ".v1.bak", ds.DATA_FILE + ".bak", ds.DATA_FILE + ".import-sin-fecha.txt"]
        for name in old + keep:
            with open(name, "w", encoding="utf-8") as f:
                f.write("{}")
        ds.import_shared(ds.read_export(path))
        left = sorted(os.path.basename(f) for f in self.backups_all())
        self.assertEqual(len(left), ds.IMPORT_BACKUPS_KEPT)
        self.assertEqual(left[:-1], [os.path.basename(n) for n in old[3:]])   # las más viejas se fueron
        for name in keep:                                                      # y nada más se tocó
            self.assertTrue(os.path.exists(name), name)

    def backups_all(self):
        return [os.path.join(self.dir, f) for f in os.listdir(self.dir) if ".import-" in f and f.endswith(".bak")]

    def test_si_falla_la_copia_o_el_guardado_todo_queda_como_estaba(self):
        path = self.exported()
        payload = ds.read_export(path)
        data = ds.get_data()
        before_mem = json.dumps(data, sort_keys=True)
        before_disk = self.on_disk()
        real_write, real_save = ds._write_json_atomic, ds.save_data

        def fail(*a, **k):
            raise OSError("disco lleno")

        try:
            for name, patch in (("copia", "_write_json_atomic"), ("guardado", "save_data")):
                setattr(ds, patch, fail)
                with self.subTest(name), self.assertLogs(LOGGER, level="WARNING"):
                    with self.assertRaises(OSError):
                        ds.import_shared(payload)
                ds._write_json_atomic, ds.save_data = real_write, real_save
                self.assertIs(ds.get_data(), data)
                self.assertEqual(json.dumps(data, sort_keys=True), before_mem)
                self.assertEqual(self.on_disk(), before_disk)
        finally:
            ds._write_json_atomic, ds.save_data = real_write, real_save

    def test_resumen_cuenta_temas_de_la_raiz_y_de_las_carpetas_y_tolera_basura(self):
        self.write(self.device_a())
        self.assertEqual(ds.shared_summary(ds.get_data()),
                         {"projects": 1, "tracks": 2, "events": 0, "contacts": 1})
        junk = {"projects": ["x", {"tracks": [{}], "subfolders": [{"tracks": [{}, {}]}]}],
                "events": "no es una lista", "contacts": None}
        self.assertEqual(ds.shared_summary(junk), {"projects": 1, "tracks": 3, "events": 0, "contacts": 0})
        self.assertEqual(ds.shared_summary(None), {"projects": 0, "tracks": 0, "events": 0, "contacts": 0})


class MigracionV2Test(Base):
    """Esquema 1 -> 2 (ADR 0010, tarea 4): lista de borrados e id en las carpetas."""

    def v1(self):
        return {"schema_version": 1, "contacts": [{"name": "Ana"}],
                "projects": [
                    {"id": "proj_a", "name": "Álbum", "tracks": [{"title": "Intro"}],
                     "subfolders": [{"name": "Demos", "tracks": [{"title": "Demo"}]},
                                    {"name": "Demos", "tracks": []}, {"name": "Remixes", "tracks": []}]},
                    {"id": "proj_b", "name": "Single", "subfolders": [{"name": "Demos", "tracks": []}]},
                ]}

    def folder_ids(self, data):
        return [s["id"] for p in data["projects"] for s in p["subfolders"]]

    def test_un_archivo_v1_se_migra_y_deja_copia(self):
        original = self.v1()
        self.write(original)
        data = ds.get_data()
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["deleted"], [])
        with open(ds.DATA_FILE + ".v1.bak", encoding="utf-8") as f:
            self.assertEqual(json.load(f), original)

    def test_las_carpetas_reciben_ids_distintos_y_estables(self):
        self.write(self.v1())
        ids = self.folder_ids(ds.get_data())
        self.assertEqual(len(ids), 4)
        self.assertEqual(len(set(ids)), 4)   # dos «Demos» en el mismo álbum y otra en otro álbum
        self.assertTrue(all(i.startswith("fold_") for i in ids))

    def test_los_ids_de_carpeta_no_dependen_de_la_instalacion(self):
        self.write(self.v1())
        first = self.folder_ids(ds.get_data())
        ds._cache = None
        self.write(self.v1())   # el mismo archivo antiguo, migrado otra vez desde cero
        self.assertEqual(self.folder_ids(ds.get_data()), first)

    def test_se_reescribe_al_migrar_para_que_los_ids_queden_guardados(self):
        self.write(self.v1())
        data = ds.get_data()
        disco = self.on_disk()                  # sin haber guardado nada
        self.assertEqual(disco["schema_version"], 2)
        self.assertEqual(self.folder_ids(disco), self.folder_ids(data))
        self.assertTrue(disco["contacts"][0]["id"].startswith("cont_"))
        ds._cache = None                        # recarga: nada cambia
        self.assertEqual(self.folder_ids(ds.get_data()), self.folder_ids(data))

    def test_ids_de_temas_guardados_en_el_archivo_migrado(self):
        self.write(self.v1())
        data = ds.get_data()
        ids = [t["id"] for t in data["projects"][0]["tracks"] + data["projects"][0]["subfolders"][0]["tracks"]]
        disco = self.on_disk()["projects"][0]
        self.assertEqual([t["id"] for t in disco["tracks"] + disco["subfolders"][0]["tracks"]], ids)

    def test_un_archivo_que_ya_es_v2_no_se_reescribe_al_cargar(self):
        text = json.dumps({"schema_version": 2, "deleted": [], "contacts": [{"id": "cont_1", "name": "Ana"}]})
        self.write(text)
        ds.get_data()
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), text)
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".bak")], [])

    def test_un_archivo_ilegible_no_se_reescribe_al_cargar(self):
        self.write("{esto no es json")
        with self.assertLogs(LOGGER, level="WARNING"):
            ds.get_data()
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{esto no es json")

    def test_migrar_no_inventa_fechas_de_modificacion(self):
        self.write(self.v1())
        ds.get_data()
        ds.save_data()
        self.assertNotIn("updated_at", json.dumps(self.on_disk()))
        self.assertEqual(self.on_disk()["deleted"], [])

    def test_si_no_se_puede_escribir_el_archivo_migrado_se_sigue_adelante(self):
        self.write(self.v1())
        real = ds._write_json_atomic

        def fail(*a, **k):
            raise OSError("solo lectura")

        ds._write_json_atomic = fail
        try:
            with self.assertLogs(LOGGER, level="WARNING"):
                data = ds.get_data()
        finally:
            ds._write_json_atomic = real
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(self.on_disk()["schema_version"], 1)   # el archivo sigue como estaba


class CambiosPorRegistroTest(Base):
    """save_data anota `updated_at` y las marcas de borrado sin que los módulos se enteren."""

    T1 = "2030-01-01T00:00:00Z"
    T2 = "2030-01-02T00:00:00Z"

    def v2(self):
        return {"schema_version": 2, "deleted": [], "theme_mode": "Oscuro",
                "projects": [{"id": "proj_a", "name": "Álbum",
                              "tracks": [{"id": "track_1", "title": "Intro", "lyrics": "a"},
                                         {"id": "track_2", "title": "Outro", "lyrics": "b"}],
                              "subfolders": [{"id": "fold_1", "name": "Demos",
                                              "tracks": [{"id": "track_3", "title": "Demo", "lyrics": "c"}]}]}],
                "contacts": [{"id": "cont_1", "name": "Ana"}],
                "events": [{"id": "evt_1", "title": "Bolo", "cache": 300.0}],
                "finances": [{"id": "fin_1", "event_id": "evt_1", "income": 300.0,
                              "expenses": [{"id": "exp_1", "concept": "Gasolina", "amount": 20.0}]}]}

    def setUp(self):
        super().setUp()
        self.real_now = ds._now
        self.now = self.T1
        ds._now = lambda: self.now
        self.addCleanup(setattr, ds, "_now", self.real_now)
        self.write(self.v2())
        self.data = ds.get_data()

    def stamped(self, when=None):
        """ids de los registros cuya fecha es `when` (por defecto, la del momento actual)."""
        when = when or self.now
        return {rid for rid, *_rest, rec, _s in ds._iter_records(ds.get_data()) if rec.get("updated_at") == when}

    def track(self, tid):
        for _rid, _k, _p, rec, _s in ds._iter_records(ds.get_data()):
            if rec.get("id") == tid:
                return rec

    def test_la_fecha_tiene_formato_utc(self):
        self.assertRegex(self.real_now(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_guardar_sin_cambios_no_mueve_ninguna_fecha_ni_borra_nada(self):
        ds.save_data()
        self.assertEqual(self.stamped(), set())
        self.assertNotIn("updated_at", json.dumps(self.on_disk()))
        self.assertEqual(self.on_disk()["deleted"], [])

    def test_editar_un_tema_solo_mueve_el_suyo(self):
        self.track("track_1")["lyrics"] = "nueva letra"
        ds.save_data()
        self.assertEqual(self.stamped(), {"track_1"})

    def test_cambiar_el_proyecto_no_mueve_sus_temas_ni_al_reves(self):
        self.data["projects"][0]["name"] = "Otro nombre"
        ds.save_data()
        self.assertEqual(self.stamped(), {"proj_a"})

    def test_cambiar_un_contacto_un_bolo_o_una_carpeta(self):
        self.data["contacts"][0]["phone"] = "600"
        self.data["events"][0]["cache"] = 500.0
        self.data["projects"][0]["subfolders"][0]["name"] = "Maquetas"
        ds.save_data()
        self.assertEqual(self.stamped(), {"cont_1", "evt_1", "fold_1"})

    def test_lo_nuevo_sin_id_recibe_id_y_fecha(self):
        proj = self.data["projects"][0]
        proj["subfolders"].append({"name": "Remixes", "tracks": []})   # como lo crea Producer
        proj["tracks"].append({"title": "Nuevo"})
        self.data["contacts"].append({"name": "Luis"})
        ds.save_data()
        folder, track, contact = proj["subfolders"][1], proj["tracks"][2], self.data["contacts"][1]
        self.assertTrue(folder["id"].startswith("fold_"))
        self.assertTrue(track["id"].startswith("track_"))
        self.assertTrue(contact["id"].startswith("cont_"))
        self.assertEqual(self.stamped(), {folder["id"], track["id"], contact["id"]})

    def test_mover_un_tema_de_carpeta_lo_cuenta_como_cambio(self):
        proj = self.data["projects"][0]
        moved = proj["tracks"].pop(1)
        proj["subfolders"][0]["tracks"].append(moved)
        ds.save_data()
        self.assertEqual(self.stamped(), {"track_2"})
        self.assertEqual(self.on_disk()["deleted"], [])

    def test_un_gasto_nuevo_recibe_id_y_fecha_sin_mover_el_expediente(self):
        self.data["finances"][0]["expenses"].append({"concept": "Peaje", "amount": 5.0})
        ds.save_data()
        new_id = self.data["finances"][0]["expenses"][1]["id"]
        self.assertTrue(new_id.startswith("exp_"))
        self.assertEqual(self.stamped(), {new_id})

    def test_borrar_un_tema_deja_una_marca_y_no_se_repite(self):
        del self.data["projects"][0]["tracks"][0]
        ds.save_data()
        mark = {"id": "track_1", "kind": "track", "deleted_at": self.T1}
        self.assertEqual(self.on_disk()["deleted"], [mark])
        self.now = self.T2
        ds.save_data()
        self.data["contacts"][0]["name"] = "Ana B"
        ds.save_data()
        self.assertEqual(self.on_disk()["deleted"], [mark])   # una sola, con su fecha original

    def test_borrar_un_proyecto_marca_tambien_sus_carpetas_y_temas(self):
        self.data["projects"].clear()
        ds.save_data()
        marks = {m["id"]: m["kind"] for m in self.on_disk()["deleted"]}
        self.assertEqual(marks, {"proj_a": "project", "fold_1": "folder",
                                 "track_1": "track", "track_2": "track", "track_3": "track"})

    def test_un_gasto_borrado_deja_marca(self):
        self.data["finances"][0]["expenses"].clear()
        ds.save_data()
        self.assertEqual(self.on_disk()["deleted"], [{"id": "exp_1", "kind": "expense", "deleted_at": self.T1}])

    def test_un_registro_que_vuelve_pierde_su_marca(self):
        record = self.data["projects"][0]["tracks"].pop(0)
        ds.save_data()
        self.assertEqual([m["id"] for m in self.on_disk()["deleted"]], ["track_1"])
        self.now = self.T2
        self.data["projects"][0]["tracks"].insert(0, record)
        ds.save_data()
        self.assertEqual(self.on_disk()["deleted"], [])
        self.assertEqual(self.stamped(), {"track_1"})

    def test_lo_guardado_no_cuenta_como_cambio_al_recargar(self):
        self.track("track_1")["lyrics"] = "nueva"
        ds.save_data()
        ds._cache = None
        self.now = self.T2
        ds.get_data()
        ds.save_data()
        self.assertEqual(self.stamped(), set())
        self.assertEqual(self.track("track_1")["updated_at"], self.T1)

    def test_si_falla_la_escritura_el_cambio_se_anota_en_el_siguiente_guardado(self):
        del self.data["projects"][0]["tracks"][0]
        self.track("track_2")["lyrics"] = "cambiada"
        real = ds._write_json_atomic

        def fail(*a, **k):
            raise OSError("disco lleno")

        ds._write_json_atomic = fail
        try:
            with self.assertRaises(OSError):
                ds.save_data()
        finally:
            ds._write_json_atomic = real
        self.assertEqual(self.on_disk()["deleted"], [])          # el archivo no cambió
        self.now = self.T2
        ds.save_data()
        self.assertEqual([m["id"] for m in self.on_disk()["deleted"]], ["track_1"])   # sin duplicados
        self.assertEqual(self.track("track_2")["updated_at"], self.T2)

    def test_importar_deja_la_base_al_dia_y_conserva_las_fechas_recibidas(self):
        # Dispositivo A: edita un tema, guarda y exporta
        self.track("track_1")["lyrics"] = "desde A"
        ds.save_data()
        path = os.path.join(self.dir, "a.json")
        ds.export_shared(path)
        # Dispositivo B: otros datos
        ds._cache = None
        other = self.v2()
        other["projects"] = [{"id": "proj_b", "name": "Del móvil", "tracks": [], "subfolders": []}]
        self.write(other)
        ds.get_data()
        ds.import_shared(ds.read_export(path))
        self.now = self.T2
        ds.save_data()
        self.assertEqual(self.stamped(), set())                      # nada se da por cambiado
        self.assertEqual(self.track("track_1")["updated_at"], self.T1)   # la fecha de A se respeta
        self.assertEqual(self.on_disk()["deleted"], [])                  # y lo que B tenía no es un borrado

    def test_lo_que_viaja_incluye_las_marcas_de_borrado(self):
        del self.data["projects"][0]["tracks"][0]
        ds.save_data()
        self.assertEqual([m["id"] for m in ds.shared_data()["deleted"]], ["track_1"])


if __name__ == "__main__":
    unittest.main()
