"""Pruebas de ControlRoom (contenedor, Producer y LyriCraft) con Flet simulado.

Usa los módulos reales de la app (data_store, player, ui_helpers...) sobre modules/fake_flet.py,
en una carpeta temporal: nunca lee ni escribe el artist_os_data.json real. Que pasen NO significa
que la interfaz funcione en Flet real; solo comprueba la lógica entre pestañas.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime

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
from modules import library_ops  # noqa: E402
from modules import lyricraft as lc  # noqa: E402
from modules import producer as pr  # noqa: E402


class Page:
    def __init__(self):
        self.overlay, self.opened, self.messages = [], [], []
        self.data = {"cleanups": []}
        self.width, self.height = 1000, 800
        self.route = self.platform = self.on_resized = None
        self.clipboard = None

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)
        if type(ctl).__name__ == "SnackBar":            # el aviso se reutiliza: el texto, al abrirlo
            self.messages.append(ctl.content.value)

    def close(self, ctl):
        pass

    def set_clipboard(self, text):
        self.clipboard = text

    def snacks(self):
        return list(self.messages)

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
        self.picker = fake_flet.Ctl(pick_files=lambda **kw: None)
        self.view = cr.build_controlroom_view(self.page, self.picker)
        self.tabs = self.view.controls[0].content
        self.producer = self.tabs.tabs[0].content.content
        self.side_panel, editor_area = self.tabs.tabs[1].content.content.controls
        self.side_list = self.side_panel.content.controls[2]
        editor = editor_area.content.controls
        self.track_dd = editor[0]
        self.tools_row = editor[1]
        self.tools_btn, self.tools_box = self.tools_row.controls[0], editor[2]
        self.solo_save, self.solo_btn = self.tools_row.controls[1].controls
        self.editor_divider, self.bottom_row = editor[3], editor[5]
        self.title_field = self.tools_box.controls[2].controls[0]
        self.lyrics_field = editor[4]
        self.save_label = editor[5].controls[0].controls[1]
        return self.view

    def tree(self):
        return self.producer.content.controls[2]

    # ------------------------------------------------------------ volver de Ajustes
    def test_restore_selection_encuentra_temas_de_la_raiz_y_de_las_carpetas(self):
        state = cr.ControlRoomState(ds.get_data())
        self.assertTrue(state.restore_selection("t_outro"))
        self.assertEqual(state.current, {"proj_idx": 0, "sub_idx": None, "trk_idx": 1})
        self.assertTrue(state.restore_selection("t_demo"))
        self.assertEqual(state.current, {"proj_idx": 0, "sub_idx": 0, "trk_idx": 0})
        before = dict(state.current)
        for missing in ("no_existe", None, ""):
            self.assertFalse(state.restore_selection(missing))
        self.assertEqual(state.current, before)                       # lo que no existe no mueve nada

    def leave_and_return(self, flag="/controlroom"):
        """Sale de la pantalla (como al ir a Ajustes) y la vuelve a construir, con o sin la marca de vuelta."""
        self.page.run_cleanups()
        if flag:
            ds.STATE["restore_view"] = flag
        page = Page()
        page.route = "/controlroom"
        self.build(page)

    def test_al_volver_de_ajustes_se_abre_el_mismo_tema(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)                      # un tema dentro de una carpeta
        self.assertEqual(self.title_field.value, "Demo 1")
        self.leave_and_return()
        self.assertEqual(ds.STATE["controlroom_track"], "t_demo")
        self.assertEqual(self.title_field.value, "Demo 1")
        self.assertEqual(self.tabs.selected_index, cr.TAB_LYRICRAFT)  # y la pestaña, que ya se recordaba

    def test_sin_la_marca_de_vuelta_se_abre_como_siempre(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.leave_and_return(flag=None)                               # p. ej. entrando desde el Hub
        self.assertEqual(self.title_field.value, "Intro")

    def test_la_marca_de_otra_pantalla_no_vale(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.leave_and_return(flag="/laselecta")
        self.assertEqual(self.title_field.value, "Intro")

    def test_si_el_tema_ya_no_existe_no_rompe_y_abre_el_primero(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.page.run_cleanups()
        data = ds.get_data()
        data["projects"][0]["subfolders"][0]["tracks"].clear()
        ds.STATE["restore_view"] = "/controlroom"
        self.build()
        self.assertEqual(self.title_field.value, "Intro")

    def test_se_anota_el_tema_que_hay_abierto_aunque_cambie_sin_pasar_por_select(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.delete("Outro")                                           # borrar recoloca la selección por su cuenta
        self.page.run_cleanups()
        self.assertEqual(ds.STATE["controlroom_track"], "t_intro")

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

    def test_cargar_otro_beat_a_mano_vacia_su_origen(self):
        """Tarea 15 de LaSelecta (ADR 0016): un beat cargado desde LyriCraft ya no sale de una ficha."""
        data = sample_data()
        data["projects"][0]["tracks"][1].update(beat_path="Album_A/Outro/viejo.mp3", beat_origin="trk_de_la_ficha")
        self.write(data)
        self.build()
        self.track_tile("Outro").on_click(None)
        src = os.path.join(TMP, "fuera", "nuevo.mp3")
        os.makedirs(os.path.dirname(src), exist_ok=True)
        with open(src, "wb") as f:
            f.write(b"beat")
        self.picker.on_result(types.SimpleNamespace(files=[types.SimpleNamespace(path=src)]))
        outro = self.on_disk()["projects"][0]["tracks"][1]
        self.assertEqual(outro["beat_path"], "Album_A/Outro/nuevo.mp3")
        self.assertEqual(outro["beat_origin"], "")
        self.assertTrue(os.path.isfile(os.path.join(ds.MUSIC_DIR, "Album_A", "Outro", "nuevo.mp3")))

    # ------------------------------------------------------------ mezcla (ADR 0026)
    def tool(self, text):
        return next(b for b in walk(self.tools_box) if type(b).__name__ == "ElevatedButton" and b.args[0] == text)

    def outside(self, name, content):
        path = os.path.join(tempfile.mkdtemp(dir=TMP), name)
        with open(path, "wb") as f:
            f.write(content)
        return path

    def load(self, button, path):
        next(b for b in walk(self.tools_box) if b.tooltip == button).on_click(None)
        self.picker.on_result(types.SimpleNamespace(files=[types.SimpleNamespace(path=path)]))

    def saved_track(self, idx=1):
        return self.on_disk()["projects"][0]["tracks"][idx]

    def read_stored(self, stored):
        with open(os.path.join(ds.MUSIC_DIR, *stored.split("/")), "rb") as f:
            return f.read()

    def open_outro(self):
        shutil.rmtree(ds.MUSIC_DIR, ignore_errors=True)
        self.build()
        self.track_tile("Outro").on_click(None)

    def test_cargar_la_mezcla_la_guarda_sin_tocar_el_beat(self):
        self.open_outro()
        self.load("Cargar beat", self.outside("outro.wav", b"beat"))
        self.load("Cargar mezcla", self.outside("outro.wav", b"con voz"))       # se llama igual que el beat
        saved = self.saved_track()
        self.assertEqual((saved["beat_path"], saved["mix_path"]), ("Album_A/Outro/outro.wav", "Album_A/Outro/outro (2).wav"))
        self.assertEqual((self.read_stored(saved["beat_path"]), self.read_stored(saved["mix_path"])), (b"beat", b"con voz"))
        names = [c.value for c in walk(self.tools_box) if type(c).__name__ == "Text"]
        self.assertIn("outro (2).wav", names)
        self.track_tile("Intro").on_click(None)
        names = [c.value for c in walk(self.tools_box) if type(c).__name__ == "Text"]
        self.assertIn("Sin mezcla cargada", names)

    def test_una_mezcla_nueva_sustituye_a_la_anterior_sin_borrar_su_archivo(self):
        self.open_outro()
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"v1"))
        first = self.saved_track()["mix_path"]
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"v2"))
        last = self.saved_track()["mix_path"]
        self.assertEqual((self.read_stored(first), self.read_stored(last)), (b"v1", b"v2"))

    def test_una_mezcla_que_ya_esta_en_la_carpeta_del_tema_no_se_copia(self):
        self.open_outro()
        folder = os.path.join(ds.MUSIC_DIR, "Album_A", "Outro", "bounces")
        os.makedirs(folder)
        with open(os.path.join(folder, "v3.wav"), "wb") as f:
            f.write(b"v3")
        self.load("Cargar mezcla", os.path.join(folder, "v3.wav"))
        self.assertEqual(self.saved_track()["mix_path"], "Album_A/Outro/bounces/v3.wav")
        self.assertFalse(os.path.exists(os.path.join(ds.MUSIC_DIR, "Album_A", "Outro", "v3.wav")))

    def test_play_mezcla_y_play_beat_no_se_confunden(self):
        self.open_outro()
        self.load("Cargar beat", self.outside("base.wav", b"beat"))
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"mezcla"))
        beat, mix = self.tool("Play Beat"), self.tool("Play Mezcla")
        player = lc.get_player(self.page)
        mix.on_click(None)
        self.assertTrue(player.current_path.endswith("mezcla.wav"))
        self.assertEqual(player.track["title"], "Outro · mezcla")
        self.assertEqual((mix.text, mix.icon), ("Pausar", ft.Icons.PAUSE))
        self.assertEqual((beat.text, beat.icon), ("Play Beat", ft.Icons.PLAY_ARROW))
        mix.on_click(None)
        self.assertEqual(mix.text, "Reanudar")
        beat.on_click(None)
        self.assertTrue(player.current_path.endswith("base.wav"))
        self.assertEqual((beat.text, mix.text), ("Pausar", "Play Mezcla"))

    def test_play_mezcla_sin_mezcla_o_sin_su_archivo_avisa(self):
        self.open_outro()
        self.tool("Play Mezcla").on_click(None)
        self.assertEqual(self.page.snacks()[-1], "Primero carga la mezcla del tema.")
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"la del outro"))
        os.remove(os.path.join(ds.MUSIC_DIR, "Album_A", "Outro", "mezcla.wav"))
        self.track_tile("Intro").on_click(None)
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"la de la intro"))
        self.track_tile("Outro").on_click(None)
        self.tool("Play Mezcla").on_click(None)                    # no suena la de la Intro por llamarse igual
        self.assertIn("No se encuentra el archivo de la mezcla", self.page.snacks()[-1])
        self.assertIsNone(lc.get_player(self.page).current_path)

    def test_cargar_un_audio_no_pierde_la_letra_sin_guardar(self):
        for button in ("Cargar beat", "Cargar mezcla"):
            with self.subTest(button=button):
                self.write(sample_data())
                self.open_outro()
                self.type_lyrics("recién escrito")
                self.load(button, self.outside("a.wav", b"a"))
                self.assertEqual(self.lyrics_field.value, "recién escrito")
                self.assertEqual(self.saved_track()["lyrics"], "recién escrito")

    def test_mover_el_tema_a_otro_album_mueve_tambien_su_mezcla(self):
        self.open_outro()
        self.load("Cargar beat", self.outside("base.wav", b"beat"))
        self.load("Cargar mezcla", self.outside("mezcla.wav", b"mezcla"))
        album, single = ds.get_data()["projects"]
        song = album["tracks"][1]
        library_ops.move_track(album, album["tracks"], song, single, single["tracks"])
        self.assertEqual((song["beat_path"], song["mix_path"]), ("Single_B/Outro/base.wav", "Single_B/Outro/mezcla.wav"))
        self.assertEqual(self.read_stored(song["mix_path"]), b"mezcla")

    def test_un_tema_nuevo_nace_sin_origen_de_beat_y_los_antiguos_no_lo_ganan(self):
        self.build()
        self.button("+ Tema").on_click(None)
        self.last_dialog().content.controls[1].value = "Nuevo tema"
        self.accept_dialog()
        tracks = self.on_disk()["projects"][0]["tracks"]
        self.assertEqual(tracks[-1]["beat_origin"], "")
        self.assertNotIn("beat_origin", tracks[0])          # cargar no la añade: no cuenta como cambio al sincronizar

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
        self.assertEqual(self.save_label.value, "Sin guardar")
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
        dlg.content.controls[2].value = "Intro final"
        self.accept_dialog()
        self.assertEqual(self.title_field.value, "Intro final")
        self.assertIn("Intro final", self.tree_titles())

    def test_anadir_tema_lo_selecciona_en_el_editor(self):
        self.build()
        self.button("+ Tema").on_click(None)
        self.last_dialog().content.controls[1].value = "Nuevo tema"
        self.accept_dialog()
        self.assertEqual(self.title_field.value, "Nuevo tema")
        self.assertIn("Nuevo tema", self.tree_titles())
        self.assertTrue(os.path.isdir(os.path.join(ds.MUSIC_DIR, "Album_A", "Nuevo_tema")))

    # ------------------------------------------------------------ dónde va lo nuevo
    def new_track_dialog(self):
        dlg = self.last_dialog()
        self.new_title, self.dest_dd = dlg.content.controls[1:]      # el primero es un hueco
        return dlg

    def dest_keys(self):
        return [o[2]["key"] for o in self.dest_dd.options]

    def test_nuevo_tema_puede_ir_a_cualquier_album_o_carpeta(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.button("+ Tema").on_click(None)
        self.new_track_dialog()
        self.assertEqual(self.dest_keys(), ["0:-", "0:0", "1:-"])
        self.assertEqual([o[2]["text"] for o in self.dest_dd.options],
                         ["Álbum A  ›  Raíz del álbum", "Álbum A  ›  Demos", "Single B  ›  Raíz del álbum"])
        self.assertEqual(self.dest_dd.value, "0:-")  # por defecto, donde estás
        self.new_title.value, self.dest_dd.value = "Para el single", "1:-"
        self.accept_dialog()
        disk = self.on_disk()["projects"]
        self.assertEqual([t["title"] for t in disk[1]["tracks"]], ["Para el single"])
        self.assertEqual(self.title_field.value, "Para el single")
        self.assertTrue(os.path.isdir(os.path.join(ds.MUSIC_DIR, "Single_B", "Para_el_single")))
        self.assertIn("Para el single", self.side_titles())  # el selector de LyriCraft también lo ve

    def test_nuevo_tema_por_defecto_en_la_carpeta_del_tema_seleccionado(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.button("+ Tema").on_click(None)
        self.new_track_dialog()
        self.assertEqual(self.dest_dd.value, "0:0")

    def test_nuevo_tema_con_seleccion_fuera_de_rango_va_al_primer_album(self):
        created = []

        class Spy(cr.ControlRoomState):
            def __init__(self, *args, **kw):
                super().__init__(*args, **kw)
                created.append(self)

        original, cr.ControlRoomState = cr.ControlRoomState, Spy
        try:
            self.build()
        finally:
            cr.ControlRoomState = original
        created[0].current.update(proj_idx=7, sub_idx=3)
        self.button("+ Tema").on_click(None)
        self.new_track_dialog()
        self.assertEqual(self.dest_dd.value, "0:-")

    def test_atajos_del_menu_de_album_y_carpeta(self):
        self.build()
        self.menu_item("Single B", "Nuevo tema aquí").on_click(None)
        self.new_track_dialog()
        self.assertEqual(self.dest_dd.value, "1:-")
        self.menu_item("Demos", "Nuevo tema aquí").on_click(None)
        self.new_track_dialog()
        self.assertEqual(self.dest_dd.value, "0:0")
        self.new_title.value = "Demo 2"
        self.accept_dialog()
        self.assertEqual([t["title"] for t in self.on_disk()["projects"][0]["subfolders"][0]["tracks"]],
                         ["Demo 1", "Demo 2"])
        self.menu_item("Single B", "Nueva carpeta").on_click(None)
        name_in, proj_dd = self.last_dialog().content.controls[1:]      # el primero es un hueco
        self.assertEqual(proj_dd.value, "1")
        name_in.value = "Remixes"
        self.accept_dialog()
        folders = self.on_disk()["projects"][1]["subfolders"]
        self.assertEqual([(f["name"], f["tracks"]) for f in folders], [("Remixes", [])])
        # Producer no pone id a las carpetas: lo añade data_store al guardar, junto con la fecha
        self.assertTrue(folders[0]["id"].startswith("fold_"))
        self.assertTrue(folders[0]["updated_at"])
        self.assertIn("Remixes", [c.title.controls[0].value for c in walk(self.tree())
                                  if type(c).__name__ == "ExpansionTile"])

    def test_nueva_carpeta_desde_el_boton_en_otro_album(self):
        self.build()
        self.button("+ Carpeta").on_click(None)
        name_in, proj_dd = self.last_dialog().content.controls[1:]      # el primero es un hueco
        self.assertEqual([o[2]["text"] for o in proj_dd.options], ["Álbum A", "Single B"])
        self.assertEqual(proj_dd.value, "0")
        name_in.value, proj_dd.value = "Extras", "1"
        self.accept_dialog()
        disk = self.on_disk()["projects"]
        self.assertEqual([s["name"] for s in disk[0]["subfolders"]], ["Demos"])
        self.assertEqual([s["name"] for s in disk[1]["subfolders"]], ["Extras"])

    def test_eliminar_el_ultimo_tema_deja_seleccionado_el_anterior(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.delete("Outro")
        self.assertEqual(self.title_field.value, "Intro")
        self.assertNotIn("Outro", self.tree_titles())

    # ------------------------------------------------------------ casos límite
    def test_sin_proyectos_no_hay_errores(self):
        self.write({"projects": []})
        self.build()
        self.assertTrue(self.lyrics_field.disabled)
        self.assertEqual(self.tree_titles(), [])
        self.button("+ Tema").on_click(None)
        self.button("Mover").on_click(None)
        self.change_tab(cr.TAB_LYRICRAFT)
        self.assertEqual(self.page.snacks(), ["Crea un álbum primero.", "No hay ningún álbum."])

    def test_eliminar_el_unico_tema_deja_el_editor_vacio(self):
        self.write({"projects": [{"id": "p", "name": "P", "tracks": [{"title": "Solo"}], "subfolders": []}]})
        self.build()
        self.track_tile("Solo").on_click(None)
        self.delete("Solo")
        self.assertTrue(self.lyrics_field.disabled)
        self.assertEqual(self.tree_titles(), [])

    # ------------------------------------------------------------ eliminar (tarea 6)
    def row_menu(self, name):
        """Menú «⋮» de la fila de un álbum, carpeta o tema del árbol."""
        for c in walk(self.tree()):
            if type(c).__name__ == "ListTile" and c.title.value == name:
                return c.trailing
            if type(c).__name__ == "ExpansionTile" and c.title.controls[0].value == name:
                return c.title.controls[1]
        self.fail(f"No hay ninguna fila «{name}» en el árbol")

    def menu_item(self, name, text):
        for item in self.row_menu(name).items:
            if item.text == text:
                return item
        self.fail(f"La fila «{name}» no tiene «{text}» en su menú")

    def delete(self, name, confirm=True):
        """Pulsa «⋮» → «Eliminar» en la fila y, si confirm, «Eliminar» en la confirmación."""
        self.menu_item(name, "Eliminar").on_click(None)
        confirm_dlg = self.last_dialog()
        if confirm:
            confirm_dlg.actions[1].on_click(None)
        return confirm_dlg

    def album_titles(self):
        return [c.title.controls[0].value for c in self.tree().controls if type(c).__name__ == "ExpansionTile"]

    def test_ya_no_hay_boton_eliminar_arriba_sino_menu_en_cada_fila(self):
        self.build()
        self.assertNotIn("Eliminar", [b.args[0] for b in self.producer.content.controls[0].controls])
        menus = {name: [i.text for i in self.row_menu(name).items]
                 for name in ("Álbum A", "Single B", "Demos", "Intro", "Outro", "Demo 1")}
        album = ["Nuevo tema aquí", "Nueva carpeta", "Eliminar"]
        folder, track = ["Nuevo tema aquí", "Eliminar"], ["Eliminar"]
        self.assertEqual(menus, {"Álbum A": album, "Single B": album, "Demos": folder,
                                 "Intro": track, "Outro": track, "Demo 1": track})

    def test_borrar_un_tema_sin_seleccionarlo_mantiene_el_seleccionado(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.delete("Intro")  # anterior al seleccionado, en la misma lista
        self.assertEqual(self.title_field.value, "Outro")
        self.assertEqual(self.lyrics_field.value, "barra final")
        self.delete("Demo 1")  # en otra lista
        self.assertEqual(self.title_field.value, "Outro")
        proj = self.on_disk()["projects"][0]
        self.assertEqual([t["title"] for t in proj["tracks"]], ["Outro"])
        self.assertEqual(proj["subfolders"][0]["tracks"], [])
        self.assertIn("Tema «Intro» eliminado.", self.page.snacks())

    def test_borrar_un_tema_guarda_antes_la_letra_pendiente_de_otro(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.type_lyrics("nueva barra")
        self.delete("Outro")
        tracks = self.on_disk()["projects"][0]["tracks"]
        self.assertEqual([(t["title"], t["lyrics"]) for t in tracks], [("Intro", "nueva barra")])
        self.assertEqual(self.lyrics_field.value, "nueva barra")

    def test_la_confirmacion_avisa_de_las_letras_que_se_pierden(self):
        self.build()
        dlg = self.delete("Álbum A", confirm=False)
        self.assertIn("«Álbum A» (3 temas)? Se perderán 2 letras.", dlg.content.value)
        self.assertIn("no se borran", dlg.content.value)
        self.assertIn("Su letra se perderá.", self.delete("Intro", confirm=False).content.value)
        self.assertEqual(self.delete("Demo 1", confirm=False).content.value,
                         "¿Eliminar el tema «Demo 1»? Los archivos del disco no se borran.")
        self.assertEqual(self.delete("Single B", confirm=False).content.value,
                         "¿Eliminar el álbum «Single B» (0 temas)? Los archivos del disco no se borran.")
        self.assertEqual(len(self.on_disk()["projects"]), 2)  # sin confirmar no se borra nada

    def test_borrar_una_carpeta_sin_seleccionarla(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.delete("Demos")
        proj = self.on_disk()["projects"][0]
        self.assertEqual([t["title"] for t in proj["tracks"]], ["Intro", "Outro", "Demo 1"])
        self.assertEqual(self.title_field.value, "Outro")

    def test_eliminar_carpeta_pasa_sus_temas_a_la_raiz_y_sigue_en_el_mismo_tema(self):
        self.build()
        self.track_tile("Demo 1").on_click(None)
        self.type_lyrics("letra sin guardar")
        dlg = self.delete("Demos", confirm=False)
        self.assertIn("Sus temas (1 tema) pasan a la raíz", dlg.content.value)
        dlg.actions[1].on_click(None)
        proj = self.on_disk()["projects"][0]
        self.assertEqual(proj["subfolders"], [])
        self.assertEqual([t["title"] for t in proj["tracks"]], ["Intro", "Outro", "Demo 1"])
        self.assertEqual(proj["tracks"][2]["lyrics"], "letra sin guardar")
        self.assertEqual(self.title_field.value, "Demo 1")
        self.assertEqual(self.lyrics_field.value, "letra sin guardar")
        self.assertIn("Carpeta «Demos» eliminada. 1 tema pasa a la raíz.", self.page.snacks())

    def test_eliminar_el_album_seleccionado_pasa_al_anterior(self):
        self.build()
        self.track_tile("Intro").on_click(None)
        self.delete("Single B")  # otro álbum: la selección no se mueve
        self.assertEqual(self.album_titles(), ["Álbum A"])
        self.assertEqual(self.title_field.value, "Intro")
        self.delete("Álbum A")  # el último que queda
        self.assertEqual(self.on_disk()["projects"], [])
        self.assertEqual(self.tree_titles(), [])
        self.assertTrue(self.lyrics_field.disabled)
        self.assertEqual(self.track_dd.options, [])

    def test_eliminar_un_album_anterior_mantiene_el_tema_seleccionado(self):
        data = sample_data()
        data["projects"].reverse()  # Single B primero, Álbum A después
        self.write(data)
        self.build()
        self.track_tile("Outro").on_click(None)
        self.delete("Single B")
        self.assertEqual(self.album_titles(), ["Álbum A"])
        self.assertEqual(self.title_field.value, "Outro")
        self.assertEqual(self.lyrics_field.value, "barra final")

    def test_eliminar_el_album_abierto_desde_el_hub_lo_olvida(self):
        ds.STATE["project_id"] = "proj_b"
        self.build()
        self.delete("Álbum A")
        self.assertEqual(ds.STATE["project_id"], "proj_b")
        self.delete("Single B")
        self.assertIsNone(ds.STATE["project_id"])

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

    # ------------------------------------------------------------ herramientas plegables
    def mobile_page(self):
        page = Page()
        page.width = 360
        return page

    def test_herramientas_abiertas_en_pc_y_plegadas_en_movil(self):
        self.build()
        self.assertEqual(self.tools_btn.args[0], "Herramientas")
        self.assertTrue(self.tools_box.visible)
        self.assertEqual(self.tools_btn.icon, ft.Icons.EXPAND_MORE)
        self.build(self.mobile_page())
        self.assertFalse(self.tools_box.visible)
        self.assertEqual(self.tools_btn.icon, ft.Icons.CHEVRON_RIGHT)
        self.assertTrue(self.lyrics_field.visible is not False)  # la letra nunca se oculta

    def test_en_movil_las_herramientas_se_desplazan_para_dejar_sitio_a_la_letra(self):
        self.build()
        self.assertEqual((self.tools_box.expand, self.tools_box.scroll), (False, None))
        self.resize(390)
        self.assertEqual((self.tools_box.expand, self.tools_box.scroll), (True, ft.ScrollMode.AUTO))
        self.resize(1000)
        self.assertEqual((self.tools_box.expand, self.tools_box.scroll), (False, None))

    def test_abrir_o_plegar_se_recuerda_al_volver(self):
        self.build(self.mobile_page())
        self.tools_btn.on_click(None)
        self.assertTrue(self.tools_box.visible)
        self.assertEqual(self.tools_btn.icon, ft.Icons.EXPAND_MORE)
        self.build(self.mobile_page())  # salir y volver a entrar en la misma sesión
        self.assertTrue(self.tools_box.visible)
        self.tools_btn.on_click(None)
        self.build()  # en PC, también plegadas si el usuario las plegó
        self.assertFalse(self.tools_box.visible)

    def test_al_estrechar_la_ventana_se_pliegan_si_el_usuario_no_eligio(self):
        self.build()
        self.resize(500)
        self.assertFalse(self.tools_box.visible)
        self.resize(1000)
        self.assertTrue(self.tools_box.visible)
        self.tools_btn.on_click(None)  # el usuario las pliega en PC
        self.resize(500)
        self.resize(1000)
        self.assertFalse(self.tools_box.visible)

    # ------------------------------------------------------------ modo «Solo letra»
    def with_player_bar(self, page=None):
        """Monta la vista y le pone la barra del reproductor, con un tema sonando."""
        self.build(page)
        from modules.theme_manager import get_theme_colors
        player = self.page.data["player"]
        player.decorate_view(ft.View(controls=[]), get_theme_colors("LyriCraft"))
        player.track = {"title": "Beat"}
        player._apply_ui(send=False)
        return player

    def hidden_in_focus(self):
        return [self.tools_btn, self.editor_divider, self.bottom_row]

    def test_solo_letra_oculta_todo_menos_la_letra_y_el_reproductor(self):
        player = self.with_player_bar(self.mobile_page())
        self.tools_btn.on_click(None)  # herramientas abiertas
        self.assertTrue(player.ui["box"].visible)
        self.solo_btn.on_click(None)
        self.assertFalse(self.track_dd.visible)
        self.assertFalse(self.tools_box.visible)
        self.assertFalse(player.ui["box"].visible)
        self.assertTrue(all(c.visible is False for c in self.hidden_in_focus()))
        self.assertTrue(self.solo_save.visible)
        self.assertEqual(self.solo_btn.text, "Salir")
        self.assertTrue(self.lyrics_field.visible is not False)

    def test_solo_letra_en_pc_oculta_tambien_el_panel_lateral(self):
        self.build()
        self.solo_btn.on_click(None)
        self.assertFalse(self.side_panel.visible)
        self.solo_btn.on_click(None)
        self.assertTrue(self.side_panel.visible)

    def test_salir_de_solo_letra_lo_devuelve_todo_como_estaba(self):
        player = self.with_player_bar(self.mobile_page())
        self.solo_btn.on_click(None)
        self.solo_btn.on_click(None)
        self.assertTrue(self.track_dd.visible)
        self.assertFalse(self.tools_box.visible)  # en el móvil seguían plegadas
        self.assertTrue(player.ui["box"].visible)
        self.assertTrue(all(c.visible is not False for c in self.hidden_in_focus()))
        self.assertFalse(self.solo_save.visible)
        self.assertEqual(self.solo_btn.text, "Solo letra")

    def test_solo_letra_respeta_las_herramientas_abiertas_al_salir(self):
        self.build(self.mobile_page())
        self.tools_btn.on_click(None)
        self.solo_btn.on_click(None)
        self.solo_btn.on_click(None)
        self.assertTrue(self.tools_box.visible)

    def test_girar_el_movil_en_solo_letra_no_saca_el_selector(self):
        self.build(self.mobile_page())
        self.solo_btn.on_click(None)
        self.resize(1000)
        self.assertFalse(self.side_panel.visible)
        self.resize(360)
        self.assertFalse(self.track_dd.visible)

    def test_cambiar_a_producer_sale_de_solo_letra(self):
        player = self.with_player_bar(self.mobile_page())
        self.change_tab(1)
        self.solo_btn.on_click(None)
        self.assertFalse(player.ui["box"].visible)
        self.change_tab(0)
        self.assertTrue(player.ui["box"].visible)
        self.assertEqual(self.solo_btn.text, "Solo letra")

    def test_solo_letra_el_guardado_sigue_funcionando(self):
        self.build(self.mobile_page())
        self.track_dd.value = lc.choice_key(0, None, 1)
        self.track_dd.on_change(types.SimpleNamespace(control=self.track_dd))
        self.solo_btn.on_click(None)
        self.type_lyrics("nueva barra")
        self.solo_save.on_click(None)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][1]["lyrics"], "nueva barra")

    def test_plegadas_el_editor_sigue_guardando(self):
        self.build(self.mobile_page())
        self.track_dd.value = lc.choice_key(0, None, 1)
        self.track_dd.on_change(types.SimpleNamespace(control=self.track_dd))
        self.type_lyrics("nueva letra")
        self.change_tab(cr.TAB_PRODUCER)
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][1]["lyrics"], "nueva letra")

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
        self.assertEqual(self.save_label.value, "Sin guardar")
        self.assertEqual(self.lyrics_field.value, "sin guardar aún")

    def test_elegir_en_producer_actualiza_el_selector(self):
        self.build()
        self.track_tile("Outro").on_click(None)
        self.assertEqual(self.side_selected(), ["Outro"])
        self.assertEqual(self.track_dd.value, "0:-:1")

    def test_cambios_en_producer_y_en_el_titulo_actualizan_el_selector(self):
        self.build()
        self.button("+ Tema").on_click(None)
        self.last_dialog().content.controls[1].value = "Bonus"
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

    # ------------------------------------------------------------ ficha del proyecto (tarea 4)
    def open_card(self):
        self.button("Ficha").on_click(None)
        dlg = self.last_dialog()
        self.proj_dd, self.status_in, date_row, self.notes_in = dlg.content.controls[1:]      # el primero es un hueco
        self.date_in, self.calendar_btn = date_row.controls
        return dlg

    def switch_project(self, idx):
        self.proj_dd.value = str(idx)
        self.proj_dd.on_change(types.SimpleNamespace(control=self.proj_dd))

    def album_subtitles(self):
        return {c.title.controls[0].value: (c.subtitle.value if c.subtitle else None)
                for c in self.tree().controls if type(c).__name__ == "ExpansionTile"}

    def test_la_ficha_guarda_estado_fecha_y_notas(self):
        self.build()
        self.open_card()
        self.assertEqual((self.proj_dd.value, self.status_in.value, self.date_in.value), ("0", "Activo", ""))
        self.status_in.value = "Mezcla"
        self.date_in.value = "2027-03-01"
        self.notes_in.value = "Cerrar fechas de estudio"
        self.accept_dialog()
        proj = self.on_disk()["projects"][0]
        self.assertEqual((proj["status"], proj["target_date"], proj["notes"]),
                         ("Mezcla", "2027-03-01", "Cerrar fechas de estudio"))
        self.assertIn("Ficha guardada.", self.page.snacks())
        self.assertEqual(self.album_subtitles()["Álbum A"], "Mezcla · 1 mar 2027")
        self.assertEqual(self.album_subtitles()["Single B"], "Activo")

    def test_fecha_no_valida_no_se_guarda_y_avisa(self):
        self.build()
        self.open_card()
        self.date_in.value = "2027-02-30"
        self.notes_in.value = "no debe guardarse"
        self.accept_dialog()
        self.assertEqual(self.date_in.error_text, "Esa fecha no existe")
        proj = self.on_disk()["projects"][0]  # el archivo de ejemplo no lleva esas claves
        self.assertEqual((proj.get("target_date", ""), proj.get("notes", "")), ("", ""))
        self.assertNotIn("Ficha guardada.", self.page.snacks())

    def test_vaciar_la_fecha_la_borra_y_estado_vacio_vuelve_a_activo(self):
        data = sample_data()
        data["projects"][0].update(status="Máster", target_date="2027-01-15")
        self.write(data)
        self.build()
        self.open_card()
        self.assertEqual((self.status_in.value, self.date_in.value), ("Máster", "2027-01-15"))
        self.status_in.value = "   "
        self.date_in.value = ""
        self.accept_dialog()
        proj = self.on_disk()["projects"][0]
        self.assertEqual((proj["status"], proj["target_date"]), ("Activo", ""))

    def test_cambiar_de_proyecto_conserva_lo_escrito_en_cada_uno(self):
        self.build()
        self.open_card()
        self.notes_in.value = "nota A"
        self.switch_project(1)
        self.assertEqual(self.notes_in.value, "")
        self.notes_in.value = "nota B"
        self.date_in.value = "2026-12-31"
        self.switch_project(0)
        self.assertEqual(self.notes_in.value, "nota A")
        self.accept_dialog()
        a, b = self.on_disk()["projects"]
        self.assertEqual((a["notes"], b["notes"], b["target_date"]), ("nota A", "nota B", "2026-12-31"))

    def test_no_se_cambia_de_proyecto_con_una_fecha_no_valida(self):
        self.build()
        self.open_card()
        self.date_in.value = "mañana"
        self.switch_project(1)
        self.assertEqual(self.proj_dd.value, "0")
        self.assertEqual(self.date_in.error_text, "Usa el formato AAAA-MM-DD")

    def test_el_calendario_rellena_la_fecha(self):
        self.build()
        self.open_card()
        self.date_in.value = "2027-03-01"
        self.calendar_btn.on_click(None)
        picker = self.page.opened[-1]
        self.assertEqual(type(picker).__name__, "DatePicker")
        self.assertEqual(picker.value, datetime(2027, 3, 1))
        picker.value = datetime(2027, 5, 20, 0, 0)
        picker.on_change(None)
        self.assertEqual(self.date_in.value, "2027-05-20")
        self.accept_dialog()
        self.assertEqual(self.on_disk()["projects"][0]["target_date"], "2027-05-20")

    def test_el_calendario_no_recibe_fechas_fuera_de_su_rango(self):
        self.build()
        self.open_card()
        for text in ("1800-01-01", "texto", ""):
            self.date_in.value = text
            self.calendar_btn.on_click(None)
            self.assertIsNone(self.page.opened[-1].value, text)

    def test_abrir_la_ficha_guarda_la_letra_pendiente(self):
        self.build()
        self.type_lyrics("antes de la ficha")
        self.open_card()
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["lyrics"], "antes de la ficha")

    def test_ficha_sin_proyectos(self):
        self.write({"projects": []})
        self.build()
        self.button("Ficha").on_click(None)
        self.assertEqual(self.page.snacks(), ["Crea un álbum primero."])

    # ------------------------------------------------------------ equipo del proyecto (tarea 5)
    CONTACTS = [{"id": "c_juan", "name": "Juan", "role": "Beatmaker"},
                {"id": "c_ana", "name": "Ana", "role": "Diseñadora"}]

    def write_with_team(self, team_a=None, contacts=None):
        data = sample_data()
        data["contacts"] = self.CONTACTS if contacts is None else contacts
        if team_a is not None:
            data["projects"][0]["team"] = team_a
        self.write(data)

    def open_team(self):
        self.button("Equipo").on_click(None)
        dlg = self.last_dialog()
        (self.team_proj_dd, self.members_col, _div, self.add_dd, self.role_in,
         self.add_btn, self.team_hint) = dlg.content.controls[1:]      # el primero es un hueco
        return dlg

    def member_rows(self):
        return [r for r in self.members_col.controls if type(r).__name__ == "Row"]

    def member_names(self):
        return [r.controls[0].value for r in self.member_rows()]

    def add_member(self, cid, role=None):
        self.add_dd.value = cid
        self.add_dd.on_change(types.SimpleNamespace(control=self.add_dd))
        if role is not None:
            self.role_in.value = role
        self.add_btn.on_click(None)

    def saved_team(self, idx=0):
        return self.on_disk()["projects"][idx].get("team")

    def test_anadir_persona_con_rol_propio_del_proyecto(self):
        self.write_with_team()
        self.build()
        self.open_team()
        self.assertEqual(self.member_names(), [])
        self.add_dd.value = "c_juan"
        self.add_dd.on_change(types.SimpleNamespace(control=self.add_dd))
        self.assertEqual(self.role_in.value, "Beatmaker")  # se propone el rol de Roster
        self.role_in.value = "Mezcla"
        self.add_btn.on_click(None)
        self.assertEqual(self.member_names(), ["Juan"])
        self.assertEqual([o[2]["key"] for o in self.add_dd.options], ["c_ana"])  # ya no se ofrece a Juan
        self.accept_dialog()
        self.assertEqual(self.saved_team(), [{"contact_id": "c_juan", "role": "Mezcla"}])
        self.assertIn("Equipo guardado.", self.page.snacks())

    def test_rol_vacio_usa_el_de_roster(self):
        self.write_with_team()
        self.build()
        self.open_team()
        self.add_member("c_ana", role="  ")
        self.accept_dialog()
        self.assertEqual(self.saved_team(), [{"contact_id": "c_ana", "role": "Diseñadora"}])

    def test_no_se_puede_anadir_dos_veces_ni_sin_elegir(self):
        self.write_with_team()
        self.build()
        self.open_team()
        self.add_member("c_juan")
        self.add_dd.value = "c_juan"  # forzado: el desplegable ya no lo ofrece
        self.add_btn.on_click(None)
        self.assertEqual(self.team_hint.value, "Ya está en el equipo.")
        self.add_dd.value = None
        self.add_btn.on_click(None)
        self.assertEqual(self.team_hint.value, "Elige un contacto.")
        self.assertEqual(self.member_names(), ["Juan"])

    def test_editar_rol_y_quitar_persona(self):
        self.write_with_team([{"contact_id": "c_juan", "role": "Mezcla"}, {"contact_id": "c_ana", "role": "Portada"}])
        self.build()
        self.open_team()
        self.assertEqual(self.member_names(), ["Juan", "Ana"])
        role_field = self.member_rows()[0].controls[1]
        self.assertEqual(role_field.value, "Mezcla")
        role_field.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value="Máster")))
        self.member_rows()[1].controls[2].on_click(None)
        self.assertEqual(self.member_names(), ["Juan"])
        self.accept_dialog()
        self.assertEqual(self.saved_team(), [{"contact_id": "c_juan", "role": "Máster"}])

    def test_contactos_que_ya_no_existen_se_ignoran_y_se_limpian_al_guardar(self):
        self.write_with_team([{"contact_id": "c_borrado", "role": "Fantasma"},
                              {"contact_id": "c_juan", "role": "Mezcla"}, "basura"])
        self.build()
        self.open_team()
        self.assertEqual(self.member_names(), ["Juan"])
        self.accept_dialog()
        self.assertEqual(self.saved_team(), [{"contact_id": "c_juan", "role": "Mezcla"}])

    def test_cambiar_de_proyecto_conserva_el_equipo_de_cada_uno(self):
        self.write_with_team()
        self.build()
        self.open_team()
        self.add_member("c_juan", "Mezcla")
        self.team_proj_dd.value = "1"
        self.team_proj_dd.on_change(types.SimpleNamespace(control=self.team_proj_dd))
        self.assertEqual(self.member_names(), [])
        self.add_member("c_juan", "Productor")
        self.team_proj_dd.value = "0"
        self.team_proj_dd.on_change(types.SimpleNamespace(control=self.team_proj_dd))
        self.assertEqual(self.member_names(), ["Juan"])
        self.accept_dialog()
        self.assertEqual(self.saved_team(0), [{"contact_id": "c_juan", "role": "Mezcla"}])
        self.assertEqual(self.saved_team(1), [{"contact_id": "c_juan", "role": "Productor"}])

    def test_sin_contactos_o_con_todos_ya_en_el_equipo(self):
        self.write_with_team(contacts=[])
        self.build()
        self.open_team()
        self.assertEqual(self.team_hint.value, "No hay contactos: añádelos en Roster.")
        self.assertTrue(self.add_btn.disabled)
        self.write_with_team([{"contact_id": "c_juan", "role": "x"}, {"contact_id": "c_ana", "role": "y"}])
        self.build()
        self.open_team()
        self.assertEqual(self.team_hint.value, "Todos los contactos de Roster ya están en este equipo.")
        self.assertTrue(self.add_dd.disabled)

    def test_equipo_sin_proyectos(self):
        self.write({"projects": [], "contacts": self.CONTACTS})
        self.build()
        self.button("Equipo").on_click(None)
        self.assertEqual(self.page.snacks(), ["Crea un álbum primero."])


class TeamRowsTest(unittest.TestCase):
    CONTACTS = [{"id": "a", "name": "Ana", "role": "Diseñadora"}, {"id": "j", "name": "Juan", "role": "Beatmaker"}]

    def test_resuelve_nombres_y_roles(self):
        proj = {"team": [{"contact_id": "j", "role": "Mezcla"}, {"contact_id": "a", "role": ""}]}
        self.assertEqual(pr.team_rows(proj, self.CONTACTS),
                         [("j", "Juan", "Mezcla"), ("a", "Ana", "Diseñadora")])

    def test_ignora_huerfanos_duplicados_y_basura(self):
        proj = {"team": [{"contact_id": "x"}, {"contact_id": "j", "role": "A"}, {"contact_id": "j", "role": "B"},
                         "texto", None, {"role": "sin id"}]}
        self.assertEqual(pr.team_rows(proj, self.CONTACTS), [("j", "Juan", "A")])

    def test_team_ausente_o_que_no_es_lista(self):
        for proj in ({}, {"team": None}, {"team": "c_juan"}, {"team": {"contact_id": "j"}}):
            self.assertEqual(pr.team_rows(proj, self.CONTACTS), [], proj)


class ProjectCardHelpersTest(unittest.TestCase):
    """Validación de la fecha y resumen del árbol, sin interfaz."""

    def test_fechas_validas_y_vacias(self):
        self.assertEqual(pr.parse_target_date("2027-03-01"), ("2027-03-01", None))
        self.assertEqual(pr.parse_target_date(" 2024-02-29 "), ("2024-02-29", None))
        for empty in ("", "   ", None):
            self.assertEqual(pr.parse_target_date(empty), ("", None))

    def test_fechas_que_no_existen(self):
        for text in ("2027-02-30", "2025-02-29", "2027-13-01", "2027-00-10"):
            self.assertEqual(pr.parse_target_date(text), (None, "Esa fecha no existe"), text)

    def test_formatos_no_admitidos(self):
        # date.fromisoformat aceptaría algunos de estos: por eso se valida el formato antes
        for text in ("20270301", "2027-W09", "2027-3-1", "01/03/2027", "2027-03-01T10:00", "mañana"):
            self.assertEqual(pr.parse_target_date(text), (None, "Usa el formato AAAA-MM-DD"), text)

    def test_resumen_del_proyecto(self):
        self.assertEqual(pr.project_summary({"status": "Mezcla", "target_date": "2027-03-01"}),
                         "Mezcla · 1 mar 2027")
        self.assertEqual(pr.project_summary({"status": "Activo", "target_date": ""}), "Activo")
        self.assertEqual(pr.project_summary({}), "")


class DeleteHelpersTest(unittest.TestCase):
    """Índices de la selección tras eliminar, sin interfaz."""

    @staticmethod
    def sel(p, s, t):
        return {"proj_idx": p, "sub_idx": s, "trk_idx": t}

    def test_quitar_album_ajusta_la_seleccion(self):
        for p_idx, before, after in [
            (2, self.sel(1, 0, 3), self.sel(1, 0, 3)),        # posterior: no cambia
            (0, self.sel(1, 0, 3), self.sel(0, 0, 3)),        # anterior: baja un índice
            (1, self.sel(1, 0, 3), self.sel(0, None, 0)),     # el seleccionado: pasa al anterior
            (0, self.sel(0, None, 2), self.sel(0, None, 0)),  # el primero: pasa al nuevo primero
        ]:
            projects = [{"name": "A"}, {"name": "B"}, {"name": "C"}]
            gone = pr.remove_album(projects, before, p_idx)
            self.assertEqual(before, after, p_idx)
            self.assertNotIn(gone, projects)

    def test_quitar_tema_ajusta_la_seleccion_de_su_lista(self):
        for (s_idx, t_idx), before, after in [
            ((None, 0), self.sel(0, None, 2), self.sel(0, None, 1)),  # anterior: baja un índice
            ((None, 2), self.sel(0, None, 2), self.sel(0, None, 1)),  # el seleccionado: el anterior
            ((None, 0), self.sel(0, None, 0), self.sel(0, None, 0)),  # el primero seleccionado
            ((None, 2), self.sel(0, None, 1), self.sel(0, None, 1)),  # posterior: no cambia
            ((0, 0), self.sel(0, None, 2), self.sel(0, None, 2)),     # otra lista: no cambia
            ((None, 0), self.sel(1, None, 2), self.sel(1, None, 2)),  # otro álbum: no cambia
        ]:
            projects = [{"tracks": [{"title": "a"}, {"title": "b"}, {"title": "c"}],
                         "subfolders": [{"tracks": [{"title": "x"}]}]}, {"tracks": [], "subfolders": []}]
            gone = pr.remove_track(projects, before, 0, s_idx, t_idx)
            self.assertEqual(before, after, (s_idx, t_idx))
            self.assertNotIn(gone, projects[0]["tracks"] + projects[0]["subfolders"][0]["tracks"])

    def test_quitar_el_ultimo_album_deja_la_lista_vacia(self):
        projects, current = [{"name": "A"}], self.sel(0, 1, 4)
        pr.remove_album(projects, current, 0)
        self.assertEqual((projects, current), ([], self.sel(0, None, 0)))

    def proj(self):
        return {"tracks": [{"title": "r1"}],
                "subfolders": [{"name": "X", "tracks": [{"title": "x1"}, {"title": "x2"}]},
                               {"name": "Y", "tracks": [{"title": "y1"}]},
                               {"name": "Vacía", "tracks": []}]}

    def test_quitar_carpeta_con_el_tema_seleccionado(self):
        proj, current = self.proj(), self.sel(0, 0, 1)
        self.assertEqual(pr.remove_folder(proj, current, 0, selected_here=True), 2)
        self.assertEqual([t["title"] for t in proj["tracks"]], ["r1", "x1", "x2"])
        self.assertEqual(current, self.sel(0, None, 2))  # sigue en x2
        self.assertEqual([s["name"] for s in proj["subfolders"]], ["Y", "Vacía"])

    def test_quitar_carpeta_anterior_o_posterior_a_la_seleccionada(self):
        proj, current = self.proj(), self.sel(0, 1, 0)
        pr.remove_folder(proj, current, 0, selected_here=True)
        self.assertEqual(current, self.sel(0, 0, 0))  # Y pasa a ser la 0
        pr.remove_folder(proj, current, 1, selected_here=True)  # la vacía, posterior
        self.assertEqual(current, self.sel(0, 0, 0))
        self.assertEqual(proj["subfolders"][0]["tracks"][0]["title"], "y1")

    def test_quitar_carpeta_vacia_seleccionada_o_de_otro_album(self):
        proj, current = self.proj(), self.sel(0, 2, 0)
        self.assertEqual(pr.remove_folder(proj, current, 2, selected_here=True), 0)
        self.assertEqual(current, self.sel(0, None, 0))
        current = self.sel(3, 0, 1)
        pr.remove_folder(proj, current, 0, selected_here=False)
        self.assertEqual(current, self.sel(3, 0, 1))

    def test_singular_y_plural(self):
        self.assertEqual([pr.count_text(n, "tema", "temas") for n in (0, 1, 2)], ["0 temas", "1 tema", "2 temas"])

    def test_destinos_de_un_tema_nuevo(self):
        projects = [{"name": "A", "subfolders": [{"name": "X"}, {}]}, {"subfolders": []}]
        self.assertEqual(pr.track_destinations(projects),
                         [("0:-", "A  ›  Raíz del álbum"), ("0:0", "A  ›  X"), ("0:1", "A  ›  Carpeta"),
                          ("1:-", "Álbum  ›  Raíz del álbum")])
        self.assertEqual(pr.track_destinations([]), [])
        self.assertEqual([pr.parse_destination(k) for k in ("0:-", "3:2")], [(0, None), (3, 2)])

    def test_contar_letras(self):
        tracks = [{"lyrics": "a"}, {"lyrics": "  "}, {}, {"lyrics": None}]
        self.assertEqual(pr.lyrics_count(tracks), 1)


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
