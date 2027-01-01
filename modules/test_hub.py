"""Pruebas del Hub con Flet simulado: solo lista proyectos y «Abrir» lleva a ControlRoom › Producer.

Usa los módulos reales de la app sobre modules/fake_flet.py, en una carpeta temporal: nunca lee
ni escribe el artist_os_data.json real. Que pasen NO significa que la interfaz funcione en Flet real.
"""
import glob
import json
import os
import sys
import tempfile
import types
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
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
ds.MUSIC_DIR = os.path.join(TMP, "Proyectos")
from modules import controlroom as cr  # noqa: E402
from modules import hub  # noqa: E402
from modules.theme_manager import module_tile_colors  # noqa: E402


def sample_data():
    # Con la versión actual: sin ella get_data migraría y reescribiría el archivo al cargarlo
    return {"schema_version": ds.SCHEMA_VERSION, "projects": [
        {"id": "proj_a", "name": "Álbum A", "module": "LyriCraft", "status": "Mezcla", "target_date": "2027-03-01",
         "tracks": [{"title": "Intro"}], "subfolders": [{"name": "Demos", "tracks": [{"title": "Demo"}]}]},
        {"id": "proj_b", "name": "Single B", "module": "LyriCraft", "status": "", "tracks": [], "subfolders": []},
    ]}


class Page:
    def __init__(self):
        self.overlay, self.opened, self.routes = [], [], []
        self.data = {"cleanups": []}
        self.width, self.height = 1000, 800
        self.route = self.platform = self.on_resized = None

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


class HubBase(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        ds.STATE.clear()
        ds.STATE["project_id"] = None
        self.write(sample_data())

    def write(self, data):
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
        ds._cache = None

    def build(self, picker=None, platform="WINDOWS"):
        self.page = Page()
        self.page.platform = platform
        self.view = hub.build_hub_view(self.page, picker)
        self.column = self.view.controls[0].content.content                  # SafeArea > Container > Column
        self.header, self.modules_row, lists = self.column.controls
        self.projects_col, self.gigs_col = (box.content.content.controls[1] for box in lists.controls)
        return self.view

    def cards(self):
        """{nombre: (fila que se pulsa, [línea de datos, estado])}"""
        out = {}
        for row in self.projects_col.controls:
            _icon, lines, status, _arrow = row.content.controls
            name, info = lines.controls
            out[name.value] = (row, [info.value, status.content.value])
        return out


class HubTest(HubBase):
    def test_lista_los_proyectos_con_sus_temas_su_fecha_y_su_estado(self):
        self.build()
        cards = self.cards()
        self.assertEqual(list(cards), ["Álbum A", "Single B"])
        self.assertEqual(cards["Álbum A"][1], ["2 temas · 1 mar 2027", "Mezcla"])
        self.assertEqual(cards["Single B"][1], ["0 temas", "Activo"])

    def test_no_se_puede_crear_ni_borrar_desde_el_hub(self):
        self.build()
        kinds = [type(c).__name__ for c in walk(self.view)]
        self.assertNotIn("TextField", kinds)
        icons = [c.icon for c in walk(self.view) if type(c).__name__ == "IconButton"]
        self.assertNotIn(ft.Icons.DELETE_OUTLINE, icons)
        self.assertFalse(hasattr(hub, "OPENABLE"))

    def test_abrir_lleva_a_producer_con_el_album_y_sin_escribir_el_json(self):
        ds.STATE["controlroom_tab"] = cr.TAB_LYRICRAFT  # la última vez se usó LyriCraft
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            before = f.read()
        saves = []
        original, ds.save_data = ds.save_data, lambda *a, **k: saves.append(1)
        try:
            self.build()
            self.cards()["Single B"][0].on_click(None)
        finally:
            ds.save_data = original
        self.assertEqual(self.page.routes, ["/controlroom"])  # aunque "module" siga siendo "LyriCraft"
        self.assertEqual(ds.STATE["project_id"], "proj_b")
        self.assertEqual(ds.STATE["controlroom_tab"], cr.TAB_PRODUCER)
        self.assertEqual(saves, [])
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_controlroom_abre_en_producer_con_ese_album_desplegado(self):
        self.build()
        self.cards()["Single B"][0].on_click(None)
        page = Page()
        page.route = "/controlroom"
        view = cr.build_controlroom_view(page, fake_flet.Ctl())
        tabs = view.controls[0].content
        self.assertEqual(tabs.selected_index, cr.TAB_PRODUCER)
        tree = tabs.tabs[0].content.content.content.controls[2]
        expanded = {c.title.controls[0].value: c.initially_expanded for c in tree.controls}
        self.assertEqual(expanded, {"Álbum A": False, "Single B": True})

    def test_sin_proyectos_explica_donde_crearlos(self):
        self.write({"projects": []})
        self.build()
        self.assertEqual([c.content.value for c in self.projects_col.controls], ["Crea tu primer proyecto en ControlRoom"])

    def test_las_tarjetas_de_modulo_siguen_llevando_a_cada_modulo(self):
        self.build()
        for tile in self.modules_row.controls:
            tile.on_click(None)
        self.assertEqual(self.page.routes, ["/controlroom", "/laselecta", "/stagepass", "/balance", "/roster"])


class MarcaTest(HubBase):
    """Logotipo, mosaicos de módulo sólidos y píldora de ControlRoom del Hub."""

    def set_mode(self, mode):
        ds.get_data()["theme_mode"] = mode

    def wordmark(self):
        return self.header.controls[0].content

    def partes(self):
        artist, os_part = self.wordmark().controls
        return artist, os_part

    def test_logotipo_oscuro_artist_en_blanco_y_os_en_cian_en_mayusculas(self):
        self.set_mode("Oscuro")
        self.build()
        artist, os_part = self.partes()
        self.assertEqual((artist.value, artist.color), ("ARTIST", "#e9ecef"))
        self.assertEqual((os_part.value, os_part.color), ("OS", "#19C2C9"))

    def test_logotipo_clasico_artist_en_negro_y_os_en_violeta(self):
        self.set_mode("Clasico")
        self.build()
        artist, os_part = self.partes()
        self.assertEqual((artist.value, artist.color), ("Artist", "#17171c"))
        self.assertEqual((os_part.value, os_part.color), ("OS", "#6D4AFF"))

    def test_logotipo_vintage_artist_en_negro_y_os_en_pildora_del_color_del_tema(self):
        self.set_mode("Vintage")
        self.build()
        artist, pill = self.partes()
        self.assertEqual((artist.value, artist.color), ("Artist", "#2a2024"))
        self.assertEqual((pill.content.value, pill.content.color), ("OS", "#6B2D5C"))
        self.assertIsNotNone(pill.border)

    def test_el_logotipo_usa_la_tipografia_titular_del_modo(self):
        for mode, head in (("Oscuro", "IBM Plex Sans Condensed"), ("Clasico", "Space Grotesk"), ("Vintage", "Fraunces")):
            self.set_mode(mode)
            self.build()
            self.assertEqual(self.partes()[0].font_family, head)

    def test_los_mosaicos_de_modulo_son_de_relleno_solido_y_distintos(self):
        names = {"ControlRoom": "LyriCraft", "LaSelecta": "LaSelecta", "StagePass": "StagePass",
                 "Balance": "Balance", "Roster": "Roster"}
        for mode in ("Oscuro", "Clasico", "Vintage"):
            self.set_mode(mode)
            self.build()
            tiles = self.modules_row.controls
            fills = [t.style.bgcolor["DEFAULT"] for t in tiles]
            self.assertEqual(fills, [module_tile_colors(m)["fill"] for m in names.values()], mode)
            self.assertEqual(len(set(fills)), 5, mode)

    def test_los_mosaicos_tienen_recuadro_y_texto_del_color_del_modo(self):
        for mode, texto in (("Oscuro", "#e9ecef"), ("Clasico", "#17171c"), ("Vintage", "#2a2024")):
            self.set_mode(mode)
            self.build()
            for tile in self.modules_row.controls:
                self.assertIn("DEFAULT", tile.style.side, mode)                  # recuadro
                icono, nombre, desc = tile.content.controls[0].controls
                self.assertEqual((icono.color, nombre.color, desc.color), (texto,) * 3, mode)

    def test_los_mosaicos_reaccionan_al_pasar_el_raton(self):
        for mode in ("Oscuro", "Clasico", "Vintage"):
            self.set_mode(mode)
            self.build()
            style = self.modules_row.controls[1].style
            self.assertNotEqual(style.bgcolor["HOVERED"], style.bgcolor["DEFAULT"], mode)
            self.assertNotEqual(repr(style.side["HOVERED"]), repr(style.side["DEFAULT"]), mode)
            self.assertIsNotNone(style.overlay_color)                               # velo al pulsar

    def test_el_texto_de_los_mosaicos_se_lee_sobre_su_relleno(self):
        def lum(c):
            def ch(v):
                v = v / 255
                return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            r, g, b = (ch(int(c[i:i + 2], 16)) for i in (1, 3, 5))
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        for mode in ("Oscuro", "Clasico", "Vintage"):
            self.set_mode(mode)
            for m in ("LyriCraft", "LaSelecta", "StagePass", "Balance", "Roster"):
                c = module_tile_colors(m)
                la, lb = sorted((lum(c["fill"]), lum(c["text"])), reverse=True)
                self.assertGreater((la + 0.05) / (lb + 0.05), 4.5, (mode, m))

    def test_el_estado_es_una_etiqueta_legible_y_no_un_chip_apagado(self):
        for mode in ("Oscuro", "Clasico", "Vintage"):
            self.set_mode(mode)
            self.build()
            self.assertNotIn("Chip", [type(c).__name__ for c in walk(self.view)])
            status = self.projects_col.controls[0].content.controls[2]
            self.assertEqual(status.content.color, hub.get_theme_colors("HUB")["ok"])


class InicioTest(HubBase):
    """Lo que Inicio enseña de cada módulo y cómo cambia con el ancho (ADR 0029)."""

    def setUp(self):
        super().setUp()
        day = hub.datetime.date.today()
        self.day = lambda n: (day + hub.datetime.timedelta(days=n)).isoformat()

    def info(self):
        return [tile.content.controls[0].controls[2].value for tile in self.modules_row.controls]

    def test_los_mosaicos_dicen_lo_que_hay_en_cada_modulo(self):
        data = sample_data()
        data["contacts"] = [{"id": "c1", "name": "Ana"}]
        data["events"] = [{"id": "e1", "title": "Bolo", "date": self.day(3), "cache": 500, "status": "Confirmado"},
                          {"id": "e2", "title": "Duda", "date": self.day(1), "cache": 900, "status": "Cancelado"}]
        data["finances"] = [{"id": "f1", "event_id": "e1", "expenses": [{"concept": "Tren", "amount": 100}]},
                            {"id": "f2", "event_id": "e2", "expenses": []}]
        self.write(data)
        self.build()
        self.assertEqual(self.info(), ["2 proyectos", "Biblioteca y tracklists",
                                       f"Próximo: {hub.fmt_date(self.day(3))}", "400,00 € netos", "1 contacto"])

    def test_los_proximos_bolos_salen_en_orden_sin_pasados_ni_cancelados(self):
        data = sample_data()
        data["events"] = [{"id": str(n), "title": f"Bolo {n}", "date": self.day(n), "status": status}
                          for n, status in ((5, "Confirmado"), (-2, "Confirmado"), (1, "Pendiente"), (2, "Cancelado"))]
        self.write(data)
        self.build()
        self.assertEqual([row.content.controls[1].controls[0].value for row in self.gigs_col.controls],
                         ["Bolo 1", "Bolo 5"])
        self.gigs_col.controls[0].on_click(None)
        self.assertEqual(self.page.routes, ["/stagepass"])

    def test_sin_bolos_lo_dice(self):
        self.build()
        self.assertIn("StagePass", self.gigs_col.controls[0].content.value)

    def test_en_pc_la_barra_lateral_ya_trae_logotipo_sincronizar_y_ajustes(self):
        self.build(Picker())
        logo, title, buttons = self.header.controls
        self.assertEqual([c.visible for c in (logo, title, buttons.controls[0], buttons.controls[-1])],
                         [False, True, False, False])
        self.page.width = 390
        self.page.on_resized(None)
        self.assertEqual([c.visible for c in (logo, title, buttons.controls[0], buttons.controls[-1])],
                         [True, False, True, True])


class Picker:
    """FilePicker simulado: anota lo que se le pide."""

    def __init__(self):
        self.on_result = None
        self.calls = []

    def save_file(self, **kw):
        self.calls.append(("save", kw))

    def pick_files(self, **kw):
        self.calls.append(("pick", kw))


class Ev:
    def __init__(self, path=None, files=None):
        self.path = path
        self.files = [types.SimpleNamespace(path=p) for p in files] if files else None


class ExportarImportarHubTest(HubBase):
    """Botones «Exportar datos» e «Importar datos» del Hub (ADR 0010, tarea 3)."""

    def setUp(self):
        super().setUp()
        for f in glob.glob(ds.DATA_FILE + ".import-*.bak"):
            os.remove(f)
        self.picker = Picker()
        self.out = os.path.join(TMP, "salida")
        os.makedirs(self.out, exist_ok=True)

    def buttons(self):
        """Botones de datos de la barra superior, por nombre (el tooltip sin la aclaración entre paréntesis)."""
        names = ("Sincronizar con otro dispositivo", "Exportar datos", "Importar datos")
        found = {}
        for c in walk(self.view):
            if type(c).__name__ == "IconButton" and c.tooltip and c.tooltip.startswith(names):
                found[next(n for n in names if c.tooltip.startswith(n))] = c
        return found

    def last_text(self):
        """Texto del último SnackBar o diálogo abierto."""
        ctl = self.page.opened[-1]
        return ctl.content.value

    def other_device_file(self):
        """Exportación con un solo proyecto, como si viniera del otro dispositivo."""
        ds._cache = None
        self.write({"projects": [{"id": "proj_x", "name": "Del otro", "tracks": [{"title": "T1"}]}],
                    "contacts": [{"id": "cont_x", "name": "Ana"}]})
        path = os.path.join(self.out, "otro.json")
        ds.export_shared(path)
        self.write(sample_data())
        return path

    def test_hay_tres_botones_arriba_junto_a_ajustes_y_no_se_confunden_con_los_de_proyectos(self):
        self.build(self.picker)
        self.assertEqual(list(self.buttons()), ["Sincronizar con otro dispositivo", "Exportar datos", "Importar datos"])
        self.assertFalse(self.buttons()["Exportar datos"].disabled)
        self.assertFalse(self.buttons()["Importar datos"].disabled)
        tooltips = [c.tooltip for c in self.header.controls[-1].controls]
        self.assertEqual(len(tooltips), 4)
        self.assertEqual(tooltips[-1], "Ajustes y Selector de Tema")   # Ajustes sigue al final
        self.assertEqual([t.split(" (")[0].split(" a ")[0].split(" de ")[0] for t in tooltips[:3]],
                         ["Sincronizar con otro dispositivo", "Exportar datos", "Importar datos"])

    def test_ya_no_hay_seccion_datos_con_botones_de_texto(self):
        self.build(self.picker)
        kinds = [type(c).__name__ for c in walk(self.view)]
        self.assertNotIn("OutlinedButton", kinds)
        texts = [c.value for c in walk(self.view) if type(c).__name__ == "Text"]
        self.assertNotIn("Datos:", texts)

    def test_el_engranaje_del_hub_abre_ajustes_y_recuerda_que_se_vuelve_al_hub(self):
        self.build(self.picker)
        ds.STATE["settings_return"] = "/stagepass"                 # de una visita anterior
        gear = [c for c in walk(self.view) if type(c).__name__ == "IconButton"
                and c.tooltip == "Ajustes y Selector de Tema"][0]
        gear.on_click(None)
        self.assertEqual(self.page.routes, ["/settings"])
        self.assertEqual(ds.STATE["settings_return"], "/")        # el Hub es "/", no lo de antes

    def test_sincronizar_lleva_a_la_pantalla_de_sincronizacion_incluso_sin_selector_de_archivos(self):
        self.build(None)
        button = self.buttons()["Sincronizar con otro dispositivo"]
        self.assertFalse(button.disabled)
        button.on_click(None)
        self.assertEqual(self.page.routes, ["/sync"])

    def test_exportar_pide_donde_guardar_un_json(self):
        self.build(self.picker)
        self.buttons()["Exportar datos"].on_click(None)
        kind, kw = self.picker.calls[0]
        self.assertEqual(kind, "save")
        self.assertRegex(kw["file_name"], r"^artistos-datos-\d{4}-\d\d-\d\d\.json$")
        self.assertEqual(kw["allowed_extensions"], ["json"])

    def test_exportar_escribe_el_archivo_y_avisa(self):
        self.build(self.picker)
        self.buttons()["Exportar datos"].on_click(None)
        dest = os.path.join(self.out, "copia")  # sin extensión: se añade .json
        self.picker.on_result(Ev(path=dest))
        self.assertTrue(self.last_text().endswith("copia.json"))
        payload = ds.read_export(dest + ".json")
        self.assertEqual([p["id"] for p in payload["datos"]["projects"]], ["proj_a", "proj_b"])

    def test_cancelar_el_selector_no_hace_nada(self):
        self.build(self.picker)
        self.buttons()["Exportar datos"].on_click(None)
        self.picker.on_result(Ev(path=None))
        self.buttons()["Importar datos"].on_click(None)
        self.picker.on_result(Ev(files=None))
        self.assertEqual(self.page.opened, [])

    def test_en_android_no_se_puede_exportar_pero_si_importar(self):
        self.build(self.picker, platform="ANDROID")
        self.assertTrue(self.buttons()["Exportar datos"].disabled)
        self.assertFalse(self.buttons()["Importar datos"].disabled)

    def test_sin_selector_de_archivos_los_botones_no_hacen_nada(self):
        self.build(None)
        files = {k: b for k, b in self.buttons().items() if k != "Sincronizar con otro dispositivo"}
        self.assertEqual(list(files), ["Exportar datos", "Importar datos"])
        self.assertTrue(all(b.disabled for b in files.values()))

    def test_importar_pide_confirmacion_y_no_toca_nada_hasta_confirmar(self):
        path = self.other_device_file()
        self.build(self.picker)
        self.buttons()["Importar datos"].on_click(None)
        self.assertEqual(self.picker.calls[0][0], "pick")
        self.picker.on_result(Ev(files=[path]))
        text = self.last_text()
        self.assertIn("2 proyectos, 2 temas, 0 bolos y 0 contactos", text)   # lo que hay
        self.assertIn("1 proyectos, 1 temas, 0 bolos y 1 contactos", text)   # lo que llega
        self.assertEqual(list(self.cards()), ["Álbum A", "Single B"])
        self.assertEqual([p["id"] for p in ds.get_data()["projects"]], ["proj_a", "proj_b"])
        self.assertEqual(glob.glob(ds.DATA_FILE + ".import-*.bak"), [])

    def test_confirmar_sustituye_los_datos_actualiza_la_lista_y_deja_copia(self):
        path = self.other_device_file()
        self.build(self.picker)
        ds.STATE["project_id"] = "proj_b"
        self.buttons()["Importar datos"].on_click(None)
        self.picker.on_result(Ev(files=[path]))
        self.page.opened[-1].actions[1].on_click(None)   # «Importar» del diálogo
        self.assertEqual(list(self.cards()), ["Del otro"])
        self.assertEqual([p["id"] for p in ds.get_data()["projects"]], ["proj_x"])
        self.assertEqual(ds.get_data()["contacts"][0]["name"], "Ana")
        self.assertIsNone(ds.STATE["project_id"])         # el proyecto seleccionado ya no existe
        backups = glob.glob(ds.DATA_FILE + ".import-*.bak")
        self.assertEqual(len(backups), 1)
        self.assertIn(os.path.basename(backups[0]), self.last_text())
        with open(backups[0], encoding="utf-8") as f:
            self.assertEqual([p["id"] for p in json.load(f)["projects"]], ["proj_a", "proj_b"])
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertEqual([p["id"] for p in json.load(f)["projects"]], ["proj_x"])

    def test_un_archivo_que_no_es_una_exportacion_se_rechaza_sin_dialogo(self):
        bad = os.path.join(self.out, "malo.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump(sample_data(), f)    # datos de la app sin el sobre de exportación
        self.build(self.picker)
        self.buttons()["Importar datos"].on_click(None)
        self.picker.on_result(Ev(files=[bad]))
        self.assertEqual(type(self.page.opened[-1]).__name__, "SnackBar")
        self.assertIn("no es una exportación", self.last_text())
        self.assertEqual(list(self.cards()), ["Álbum A", "Single B"])
        self.assertEqual(glob.glob(ds.DATA_FILE + ".import-*.bak"), [])

    def test_si_el_selector_no_da_ruta_se_avisa(self):
        self.build(self.picker)
        self.buttons()["Importar datos"].on_click(None)
        self.picker.on_result(Ev(files=[None]))
        self.assertIn("No se pudo leer", self.last_text())


if __name__ == "__main__":
    unittest.main()
