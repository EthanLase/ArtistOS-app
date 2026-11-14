"""Pruebas de ControlRoom (contenedor, Producer y LyriCraft) con Flet simulado.

Usa los módulos reales de la app (data_store, player, ui_helpers...) sobre modules/fake_flet.py,
en una carpeta temporal: nunca lee ni escribe el artist_os_data.json real. Que pasen NO significa
que la interfaz funcione en Flet real; solo comprueba la lógica entre pestañas.
"""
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
from modules import lyricraft as lc  # noqa: E402


class Page:
    def __init__(self):
        self.overlay, self.opened = [], []
        self.data = {"cleanups": []}
        self.width, self.height = 1000, 800
        self.route = self.platform = self.on_resized = None
        self.clipboard = None

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        pass

    def set_clipboard(self, text):
        self.clipboard = text

    def snacks(self):
        return [c.args[0].value for c in self.opened if type(c).__name__ == "SnackBar"]

    def run_cleanups(self):
        for fn in reversed(self.data["cleanups"]):
            fn()
        self.data["cleanups"].clear()


def walk(ctl):
    """Recorre el árbol de controles simulados."""
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    for attr in ("content", "title", "leading"):
        yield from walk(ctl.__dict__.get(attr))
    for attr in ("controls", "tabs", "actions"):
        for child in ctl.__dict__.get(attr) or []:
            yield from walk(child)


def sample_data():
    return {"projects": [
        {"id": "proj_a", "name": "Álbum A", "folder": "Album_A",
         "tracks": [{"id": "t_intro", "title": "Intro", "lyrics": "barra uno"},
                    {"id": "t_outro", "title": "Outro", "lyrics": "barra final"}],
         "subfolders": [{"name": "Demos", "tracks": [{"id": "t_demo", "title": "Demo 1", "lyrics": ""}]}]},
        {"id": "proj_b", "name": "Single B", "folder": "Single_B", "tracks": [], "subfolders": []},
    ]}


class ControlRoomTest(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        ds.STATE.clear()
        ds.STATE["project_id"] = None
        self.write(sample_data())

    def write(self, data):
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
        ds._cache = None

    def on_disk(self):
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            return json.load(f)

    # ------------------------------------------------------------ montaje
    def build(self, page=None):
        self.page = page or Page()
        self.view = cr.build_controlroom_view(self.page, fake_flet.Ctl())
        self.tabs = self.view.controls[0].content
        self.producer = self.tabs.tabs[0].content.content
        self.side_panel, editor_area = self.tabs.tabs[1].content.content.controls
        self.side_list = self.side_panel.content.controls[2]
        editor = editor_area.content.controls
        self.track_dd = editor[0]
        self.title_field = editor[2].controls[1]
        self.lyrics_field = editor[4]
        self.save_label = editor[5].controls[0].controls[1]
        return self.view

    def tree(self):
        return self.producer.content.controls[2]

    def track_tile(self, title):
        for c in walk(self.tree()):
            if type(c).__name__ == "ListTile" and c.title.value == title:
                return c
        self.fail(f"No hay ningún tema «{title}» en el árbol")

    def tree_titles(self):
        return [c.title.value for c in walk(self.tree()) if type(c).__name__ == "ListTile"]

    def button(self, text):
        for b in self.producer.content.controls[0].controls:
            if b.args and b.args[0] == text:
                return b
        self.fail(f"No hay botón «{text}»")

    def change_tab(self, idx):
        self.tabs.selected_index = idx
        self.tabs.on_change(types.SimpleNamespace(control=self.tabs))

    def type_lyrics(self, text):
        self.lyrics_field.value = text
        self.lyrics_field.on_change(None)

    def last_dialog(self):
        return [c for c in self.page.opened if type(c).__name__ == "AlertDialog"][-1]

    def accept_dialog(self):
        dlg = self.last_dialog()
        dlg.actions[1].on_click(None)
        return dlg

    # ------------------------------------------------------------ rutas y pestañas
    def test_controlroom_y_el_alias_lyricraft_usan_la_misma_vista(self):
        import main
        self.assertIn("/controlroom", main.ROUTES)
        self.assertIn("/lyricraft", main.ROUTES)
        self.assertEqual(main.MODULE_BY_ROUTE["/controlroom"], "LyriCraft")
        self.assertEqual(main.MODULE_BY_ROUTE["/lyricraft"], "LyriCraft")
        for route in ("/controlroom", "/lyricraft"):
            page = Page()
            page.route = route
            view = main.ROUTES[route](page, fake_flet.Ctl())
            self.assertEqual(view.route, route)
            self.assertEqual([t.text for t in view.controls[0].content.tabs], ["Producer", "LyriCraft"])

    def test_la_primera_vez_abre_producer_y_luego_recuerda_la_pestana(self):
        self.build()
        self.assertEqual(self.tabs.selected_index, cr.TAB_PRODUCER)
        self.change_tab(cr.TAB_LYRICRAFT)
        self.build()
        self.assertEqual(self.tabs.selected_index, cr.TAB_LYRICRAFT)
        self.assertNotIn("controlroom_tab", self.on_disk())  # solo en memoria

    def test_tocar_un_tema_en_producer_lo_carga_y_abre_lyricraft(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.assertEqual(self.title_field.value, "Demo 1")
        self.assertEqual(self.tabs.selected_index, cr.TAB_LYRICRAFT)
        self.assertEqual(ds.STATE["controlroom_tab"], cr.TAB_LYRICRAFT)
        self.track_tile("Outro").on_click(None)
        self.assertEqual(self.lyrics_field.value, "barra final")

    def test_el_proyecto_elegido_en_el_hub_queda_seleccionado(self):
        ds.STATE["project_id"] = "proj_b"
        self.build()
        self.assertTrue(self.lyrics_field.disabled)  # Single B no tiene temas
        self.assertEqual(self.title_field.value, "")

    # ------------------------------------------------------------ guardado entre pestañas
    def test_cambiar_de_pestana_guarda_la_letra_pendiente(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.type_lyrics("barra nueva")
        self.assertEqual(self.save_label.value, "Cambios pendientes...")
        self.change_tab(cr.TAB_PRODUCER)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "barra nueva")
        self.assertEqual(self.save_label.value, "Guardado")

    def test_cambiar_de_tema_guarda_el_anterior(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.type_lyrics("otra barra")
        self.track_tile("Outro").on_click(None)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "otra barra")
        self.assertEqual(self.lyrics_field.value, "barra final")

    def test_salir_de_la_vista_guarda_y_quita_el_listener_del_reproductor(self):
        self.build()
        player = self.page.data["player"]
        listeners = len(player.listeners)
        self.track_tile("Intro").on_click(None)
        self.type_lyrics("al salir")
        self.page.run_cleanups()
        self.assertEqual(len(player.listeners), listeners - 1)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "al salir")

    # ------------------------------------------------------------ avisos entre pestañas
    def test_cambiar_el_titulo_en_el_editor_actualiza_el_arbol(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.title_field.value = "Intro (remix)"
        self.title_field.on_change(None)
        self.assertIn("Intro (remix)", self.tree_titles())

    def test_renombrar_en_producer_guarda_lo_pendiente_y_actualiza_el_editor(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.type_lyrics("antes de renombrar")
        self.button("Renombrar").on_click(None)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "antes de renombrar")
        dlg = self.last_dialog()
        dlg.content.controls[1].value = "Intro final"
        self.accept_dialog()
        self.assertEqual(self.title_field.value, "Intro final")
        self.assertIn("Intro final", self.tree_titles())

    def test_anadir_tema_lo_selecciona_en_el_editor(self):
        self.build()
        self.button("+ Tema").on_click(None)
        self.last_dialog().content.controls[0].value = "Nuevo tema"
        self.accept_dialog()
        self.assertEqual(self.title_field.value, "Nuevo tema")
        self.assertIn("Nuevo tema", self.tree_titles())
        self.assertTrue(os.path.isdir(os.path.join(ds.MUSIC_DIR, "Album_A", "Nuevo_tema")))

    def test_eliminar_el_ultimo_tema_deja_seleccionado_el_anterior(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.button("Eliminar tema").on_click(None)
        self.accept_dialog()
        self.assertEqual(self.title_field.value, "Intro")
        self.assertNotIn("Outro", self.tree_titles())

    # ------------------------------------------------------------ casos límite
    def test_sin_proyectos_no_hay_errores(self):
        self.write({"projects": []})
        self.build()
        self.assertTrue(self.lyrics_field.disabled)
        self.assertEqual(self.tree_titles(), [])
        self.button("+ Tema").on_click(None)
        self.button("Eliminar tema").on_click(None)
        self.button("Mover").on_click(None)
        self.change_tab(cr.TAB_LYRICRAFT)
        self.assertEqual(self.page.snacks(), ["Crea un álbum primero.", "No hay ningún tema seleccionado.",
                                              "No hay ningún álbum."])

    def test_eliminar_el_unico_tema_deja_el_editor_vacio(self):
        self.write({"projects": [{"id": "p", "name": "P", "tracks": [{"title": "Solo"}], "subfolders": []}]})
        self.build()
        self.track_tile("Solo").on_click(None)
        self.button("Eliminar tema").on_click(None)
        self.accept_dialog()
        self.assertTrue(self.lyrics_field.disabled)
        self.assertEqual(self.tree_titles(), [])

    # ------------------------------------------------------------ selector de tema (tarea 3)
    def side_tiles(self):
        return [c.content for c in self.side_list.controls if type(c.content).__name__ == "ListTile"]

    def side_titles(self):
        return [t.title.value for t in self.side_tiles()]

    def side_selected(self):
        return [t.title.value for t in self.side_tiles() if t.selected]

    def dd_texts(self):
        return [opt[2]["text"] for opt in self.track_dd.options]

    def resize(self, width):
        self.page.width = width
        self.page.on_resized(None)

    def test_en_pc_hay_lista_lateral_y_en_movil_desplegable(self):
        self.build()
        self.assertTrue(self.side_panel.visible)
        self.assertFalse(self.track_dd.visible)
        self.resize(360)
        self.assertFalse(self.side_panel.visible)
        self.assertTrue(self.track_dd.visible)
        self.resize(1200)
        self.assertTrue(self.side_panel.visible)
        self.assertFalse(self.track_dd.visible)

    def test_movil_desde_el_principio(self):
        page = Page()
        page.width = 360
        self.build(page)
        self.assertFalse(self.side_panel.visible)
        self.assertTrue(self.track_dd.visible)

    def test_la_lista_y_el_desplegable_muestran_todos_los_temas_en_orden(self):
        self.build()
        self.assertEqual(self.side_titles(), ["Intro", "Outro", "Demo 1"])
        self.assertEqual(self.dd_texts(), ["Álbum A › Intro", "Álbum A › Outro", "Álbum A › Demos › Demo 1"])
        self.assertEqual(self.side_selected(), ["Intro"])
        self.assertEqual(self.track_dd.value, "0:-:0")

    def test_tocar_un_tema_en_la_lista_lo_carga_y_guarda_el_anterior(self):
        self.build()
        self.type_lyrics("cambio en Intro")
        self.side_tiles()[2].on_click(None)
        self.assertEqual(self.title_field.value, "Demo 1")
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "cambio en Intro")
        self.assertEqual(self.side_selected(), ["Demo 1"])
        self.assertEqual(self.track_dd.value, "0:0:0")
        self.assertIn("Demo 1", [c.title.value for c in walk(self.tree()) if type(c).__name__ == "ListTile"
                                 and c.selected])

    def test_elegir_en_el_desplegable_carga_el_tema(self):
        self.build()
        self.track_dd.value = "0:-:1"
        self.track_dd.on_change(types.SimpleNamespace(control=self.track_dd))
        self.assertEqual(self.lyrics_field.value, "barra final")
        self.assertEqual(self.side_selected(), ["Outro"])

    def test_elegir_el_tema_actual_no_hace_nada(self):
        self.build()
        self.type_lyrics("sin guardar aún")
        self.side_tiles()[0].on_click(None)
        self.assertEqual(self.save_label.value, "Cambios pendientes...")
        self.assertEqual(self.lyrics_field.value, "sin guardar aún")

    def test_elegir_en_producer_actualiza_el_selector(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.assertEqual(self.side_selected(), ["Outro"])
        self.assertEqual(self.track_dd.value, "0:-:1")

    def test_cambios_en_producer_y_en_el_titulo_actualizan_el_selector(self):
        self.build()
        self.button("+ Tema").on_click(None)
        self.last_dialog().content.controls[0].value = "Bonus"
        self.accept_dialog()
        self.assertEqual(self.side_titles(), ["Intro", "Outro", "Bonus", "Demo 1"])
        self.assertEqual(self.side_selected(), ["Bonus"])
        self.title_field.value = "Bonus track"
        self.title_field.on_change(None)
        self.assertIn("Álbum A › Bonus track", self.dd_texts())

    def test_sin_temas_el_selector_lo_explica_y_el_desplegable_queda_desactivado(self):
        self.write({"projects": [{"id": "p", "name": "Vacío", "tracks": [], "subfolders": [{"name": "Demos"}]}]})
        self.build()
        self.assertEqual(self.side_titles(), [])
        self.assertIn("Producer", self.side_list.controls[0].value)
        self.assertTrue(self.track_dd.disabled)
        self.assertIsNone(self.track_dd.value)


class TrackChoicesTest(unittest.TestCase):
    """Las opciones del selector, sin interfaz."""

    def test_orden_raiz_primero_y_luego_carpetas(self):
        self.assertEqual(lc.track_choices(sample_data()["projects"]), [
            ("0:-:0", "Intro", "Álbum A"),
            ("0:-:1", "Outro", "Álbum A"),
            ("0:0:0", "Demo 1", "Álbum A › Demos"),
        ])

    def test_vacios_y_valores_por_defecto(self):
        self.assertEqual(lc.track_choices([]), [])
        projects = [{"name": "Vacío", "tracks": [], "subfolders": [{"name": "Nada", "tracks": []}]},
                    {"subfolders": [{"tracks": [{}]}]}]
        self.assertEqual(lc.track_choices(projects), [("1:0:0", "Tema", "Álbum › Carpeta")])

    def test_la_clave_va_y_vuelve(self):
        for key in ("0:-:0", "3:2:7"):
            self.assertEqual(lc.choice_key(*lc.parse_choice(key)), key)
        self.assertEqual(lc.parse_choice("1:-:4"), (1, None, 4))


class ControlRoomStateTest(unittest.TestCase):
    """La selección compartida, sin interfaz."""

    def setUp(self):
        self.data = sample_data()

    def test_indices_fuera_de_rango_no_fallan(self):
        st = cr.ControlRoomState(self.data)
        st.current.update(proj_idx=0, sub_idx=5, trk_idx=0)
        self.assertIsNone(st.track_list())
        self.assertIsNone(st.track())
        st.current.update(proj_idx=9, sub_idx=None)
        self.assertIsNone(st.project())

    def test_id_de_proyecto_desconocido_empieza_por_el_primero(self):
        self.assertEqual(cr.ControlRoomState(self.data, "no_existe").current["proj_idx"], 0)
        self.assertEqual(cr.ControlRoomState(self.data, "proj_b").current["proj_idx"], 1)

    def test_select_guarda_antes_de_cambiar_y_avisa_a_las_dos_pestanas(self):
        st = cr.ControlRoomState(self.data)
        calls = []
        st.flush_pending = lambda: calls.append(("flush", st.track()["title"]))
        st.on_tree(lambda: calls.append(("tree", st.track()["title"])))
        st.on_selection(lambda: calls.append(("selection", st.track()["title"])))
        st.select(0, 0, 0)
        self.assertEqual(calls, [("flush", "Intro"), ("tree", "Demo 1"), ("selection", "Demo 1")])


if __name__ == "__main__":
    unittest.main()
