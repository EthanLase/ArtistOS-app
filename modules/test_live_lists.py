"""
Las listas de LaSelecta que se repintan desde hilos, con el **Flet real** (necesita flet instalado).

Flet atiende cada evento en un hilo distinto. Si una lista que está en pantalla cambia en el sitio
mientras una actualización calcula qué enviar, Flet 0.25.0 da por enviadas filas que no lo están y desde
ahí fallan las actualizaciones que la incluyen. fake_flet no reproduce esto, así que aquí no se usa.

Sin ventana ni red: la conexión es de mentira. Datos y archivos inventados, en una carpeta temporal.
En el CI corre en el trabajo que instala las dependencias («Instalación desde cero»).

    python -m unittest -v modules.test_live_lists
"""
import asyncio
import itertools
import os
import shutil
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix="artistos_live_lists_")
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import flet as ft  # noqa: E402

from modules import data_store as ds  # noqa: E402

ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real

from modules import downloads  # noqa: E402
from modules import gig_sync  # noqa: E402
from modules import i18n  # noqa: E402
from modules import laselecta  # noqa: E402
from modules import library_view  # noqa: E402
from modules import relocate  # noqa: E402
from modules import tracklists as tl  # noqa: E402
from modules import ui_helpers  # noqa: E402
from modules.player import get_player  # noqa: E402

TRACKS = 60


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Connection:
    """Contesta como el cliente: una línea de ids por cada orden «add», un id por control."""

    page_url = page_name = ""
    pubsubhub = types.SimpleNamespace(unsubscribe_all=lambda *a: None, subscribe=lambda *a: None)

    def __init__(self):
        self.ids = itertools.count(1)

    def send_commands(self, session_id, commands):
        results = [" ".join(f"_{next(self.ids)}" for _ in c.commands) for c in commands if c.name == "add"]
        return types.SimpleNamespace(results=results)

    def send_command(self, session_id, command):
        return types.SimpleNamespace(result="", error="")


def walk(control):
    yield control
    for child in control._get_children():
        yield from walk(child)


def find(root, kind, where=lambda c: True):
    return next(c for c in walk(root) if isinstance(c, kind) and where(c))


def wait_for(condition, message, seconds=10):
    deadline = time.time() + seconds
    while not condition():
        if time.time() > deadline:
            raise AssertionError(message)
        time.sleep(0.01)


class LiveListTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=TMP)
        self.music = os.path.join(self.root, "musica")
        self.usb = os.path.join(self.root, "usb")
        os.makedirs(self.music)
        os.makedirs(self.usb)
        paths = []
        for i in range(TRACKS):
            paths.append(os.path.join(self.music, f"beat {i:03d}.mp3"))
            with open(paths[-1], "wb") as f:
                f.write(b"inventado %d" % i)
        data = ds.get_data()
        data["laselecta"] = self.cfg = {"output_dir": self.music, "library_dir": self.music,
                                        "sync_dest_dir": self.usb}
        laselecta.get_cfg(True)
        playlist = tl.create_playlist(self.cfg, "Directo")
        tl.add_tracks(playlist, [laselecta.read_track_info(p, self.cfg) for p in paths[:20]])
        self.cfg["active_playlist"] = playlist["id"]
        if self._testMethodName == "test_the_last_gig_sync_playlist_wins_when_two_repaints_overlap":
            short = tl.create_playlist(self.cfg, "Corta")
            tl.add_tracks(short, [laselecta.read_track_info(p, self.cfg) for p in paths[:3]])
        self.paths = paths
        # Cada prueba con su catálogo: al abrir LaSelecta se importan estas tracklists (tarea 10).
        catalog_dir = mock.patch.object(ds, "BASE_DIR", os.path.join(self.root, "datos"))
        catalog_dir.start()
        self.addCleanup(catalog_dir.stop)
        ds.STATE.pop("laselecta_tab", None)

        self.thread_errors = []
        patcher = mock.patch.object(threading, "excepthook",
                                    lambda args: self.thread_errors.append(repr(args.exc_value)))
        patcher.start()
        self.addCleanup(patcher.stop)

        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        self.page = ft.Page(Connection(), "sesion", loop)
        self.page._set_attr("platform", "windows", dirty=False)
        self.page.data = {"cleanups": []}
        self.picker = ft.FilePicker()
        self.page.overlay.append(self.picker)
        view = laselecta.build_laselecta_view(self.page, self.picker)
        self.addCleanup(lambda: [fn() for fn in self.page.data["cleanups"]])
        self.page.views.clear()
        self.page.views.append(view)
        self.page.update()
        self.tabs = find(view, ft.Tabs)
        self.library_tab, self.genres_tab, self.tracklist_tab, self.gig_tab, self.downloads = [t.content for t in self.tabs.tabs]
        self.library = find(self.library_tab, ft.ListView)
        self.search = find(self.library_tab, ft.TextField)
        find(self.library_tab, ft.ElevatedButton, lambda b: b.text == "Refrescar").on_click(None)
        wait_for(lambda: len(self.library.controls) == TRACKS, "la biblioteca no se llegó a pintar")
        # Al final del escaneo también se repintan las tracklists (sync_tracklist_views): si una prueba coge una
        # fila antes, puede quedarse con una que ya no está en pantalla. Visto en el CI de Windows (PR #82).
        wait_for(lambda: not laselecta.library_scan.is_running(), "el escaneo no terminó")
        time.sleep(0.05)
        self.page.update()

    # ---------------- piezas
    def type_in(self, field, text):
        field.value = text
        field.on_change(None)

    def update_interrupted_by(self, live_list, action):
        """Mientras la página calcula la diferencia de esa lista, otro hilo ejecuta `action`."""
        row = live_list.controls[0]
        original, threads = row.before_update, []

        def hooked():
            original()
            if not threads:
                threads.append(threading.Thread(target=action))
                threads[0].start()
                threads[0].join(0.5)

        row.before_update = hooked
        self.page.update()
        row.before_update = original
        self.assertTrue(threads, "la actualización no pasó por la lista")
        threads[0].join(10)
        self.assertFalse(threads[0].is_alive(), "el segundo hilo no terminó")

    def assert_healthy(self, live_list):
        """La lista admite más actualizaciones y todas sus filas llegaron a enviarse."""
        try:
            for _ in range(2):
                self.page.update()
        except AssertionError:
            self.fail("la lista quedó rota: page.update() lanza AssertionError")
        self.assertEqual([row for row in live_list.controls if row.uid is None], [], "filas sin enviar")
        self.assertEqual(self.thread_errors, [])

    def open_dialog(self):
        return find(self.page, ft.AlertDialog, lambda d: d.open)

    def make_missing(self, count):
        """Mueve a una subcarpeta los primeros originales de la tracklist: esta ya no los encuentra."""
        moved = os.path.join(self.music, "movidos")
        os.makedirs(moved)
        return [shutil.move(path, moved) for path in self.paths[:count]]

    # ---------------- Biblioteca
    def test_library_survives_a_search_during_an_update(self):
        self.update_interrupted_by(self.library, lambda: self.type_in(self.search, "beat"))
        self.assert_healthy(self.library)
        self.assertEqual(len(self.library.controls), TRACKS)

    def during_next_library_render(self, action):
        """Ejecuta `action` en otro hilo cuando el siguiente repintado va por su primera fila."""
        real, threads = library_view.LibraryList._row, []

        def row(view, track):
            if not threads:
                threads.append(threading.Thread(target=action))
                threads[0].start()
                threads[0].join(0.5)
                threads.append(threads[0].is_alive())     # ¿seguía esperando?
            return real(view, track)

        patcher = mock.patch.object(library_view.LibraryList, "_row", row)
        patcher.start()
        self.addCleanup(patcher.stop)
        return threads

    def test_the_last_search_wins_when_two_overlap(self):
        threads = self.during_next_library_render(lambda: self.type_in(self.search, "beat 001"))
        self.type_in(self.search, "beat 00")              # 10 temas; la segunda búsqueda deja 1
        threads[0].join(10)
        self.assertEqual(len(self.library.controls), 1, "quedan filas de la búsqueda anterior")
        self.assert_healthy(self.library)

    def test_player_notice_waits_for_the_repaint(self):
        notice = get_player(self.page).listeners[0]       # el que cambia los iconos; después va el de Géneros
        threads = self.during_next_library_render(notice)
        self.type_in(self.search, "beat")
        threads[0].join(10)
        self.assertTrue(threads[1], "el aviso del reproductor no esperó a que acabara el repintado")
        self.assert_healthy(self.library)

    # ---------------- el escaneo al abrir (Biblioteca es la primera pestaña)
    def new_view(self):
        """Otra LaSelecta en una página nueva, todavía sin añadir. Su escaneo arranca solo."""
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        page = ft.Page(Connection(), "otra", loop)
        page._set_attr("platform", "windows", dirty=False)
        page.data = {"cleanups": []}
        picker = ft.FilePicker()
        page.overlay.append(picker)
        view = laselecta.build_laselecta_view(page, picker)
        self.addCleanup(lambda: [fn() for fn in page.data["cleanups"]])
        library = find(find(view, ft.Tabs).tabs[laselecta.TAB_LIBRARY].content, ft.ListView)
        page.views.clear()
        page.views.append(view)
        self.page = page                                 # assert_healthy usa la página actual
        return page, library

    def test_the_scan_on_opening_can_end_before_the_view_is_added(self):
        # Esperar al final del escaneo y no a ver TRACKS filas: `scan_library` ya pinta el catálogo antes de
        # escanear y el final vuelve a pintar. Si ese segundo pintado llega tras las comprobaciones, sus filas
        # aún no se han enviado (falló así en el CI de Windows, PR #107).
        real, done = laselecta.library_scan.start, threading.Event()

        def start(**kw):
            on_done = kw["on_done"]
            kw["on_done"] = lambda summary, error: (on_done(summary, error), done.set())
            return real(**kw)

        with mock.patch.object(laselecta.library_scan, "start", start):
            page, library = self.new_view()
            wait_for(done.is_set, "el escaneo no terminó")
        wait_for(lambda: len(library.controls) == TRACKS, "el escaneo no pintó la biblioteca")
        time.sleep(0.05)
        page.update()
        self.assert_healthy(library)
        self.assertEqual(len(library.controls), TRACKS)

    def test_the_scan_on_opening_can_repaint_while_the_view_is_being_added(self):
        real, release, held = library_view.LibraryList._row, threading.Event(), []

        def row(view, track):
            if not held and threading.current_thread() is not threading.main_thread():
                held.append(threading.current_thread())  # el hilo del escaneo, a mitad de pintar
                release.wait(10)
            return real(view, track)

        with mock.patch.object(library_view.LibraryList, "_row", row):
            page, library = self.new_view()
            wait_for(lambda: held, "el escaneo no llegó a pintar")
            original, during = library.before_update, []

            def while_adding():
                original()
                if not during:
                    release.set()                        # el escaneo sigue mientras se añade la vista
                    held[0].join(0.5)
                    during.append(True)

            library.before_update = while_adding
            page.update()
            library.before_update = original
            self.assertTrue(during, "añadir la vista no pasó por la lista")
            held[0].join(10)
            self.assertFalse(held[0].is_alive(), "el escaneo no terminó")
        self.assert_healthy(library)
        self.assertEqual(len(library.controls), TRACKS)

    # ---------------- Tracklist, Gig Sync y Descargas
    def test_tracklist_survives_a_repaint_during_an_update(self):
        live_list = find(self.tracklist_tab, ft.ListView)
        dropdown = find(self.tracklist_tab, ft.Dropdown)
        self.update_interrupted_by(live_list, lambda: dropdown.on_change(None))
        self.assert_healthy(live_list)
        self.assertEqual(len(live_list.controls), 20)

    def test_tracklist_moves_a_track_dropped_from_its_handle(self):
        """Tarea 18: soltar el asa de la fila 1 sobre la 6 lleva el tema allí, se guarda y la lista sigue sana."""
        live_list = find(self.tracklist_tab, ft.ListView)
        first = tl.catalog_load()["playlists"][0]["tracks"][0]["path"]
        handle = find(live_list.controls[0], ft.Draggable)
        target = live_list.controls[5]
        self.assertIsInstance(target, ft.DragTarget)
        self.assertEqual(handle.group, target.group)
        target.on_accept(types.SimpleNamespace(src_id=handle.uid))
        self.page.update()
        self.assert_healthy(live_list)
        self.assertEqual(len(live_list.controls), 20)
        saved = [e["path"] for e in tl.catalog_load()["playlists"][0]["tracks"]]
        self.assertEqual(saved.index(first), 5)
        self.assertIsNone(self.page.get_control(handle.uid), "el asa vieja sigue en la página")

    # En estas dos, el hilo actualiza otro control antes de tocar la lista, así que al interrumpir una
    # actualización desde fuera se queda esperando y no se cruzan. Se comprueba la regla directamente.
    # ---------------- Géneros (ADR 0031), con la app entera y archivos inventados
    def click(self, text):
        find(self.genres_tab, ft.ElevatedButton, lambda b: b.text and b.text.startswith(text)).on_click(None)

    def confirm(self, text):
        dialog = find(self.page, ft.AlertDialog, lambda d: d.open)
        find(dialog, ft.ElevatedButton, lambda b: b.text == text).on_click(None)

    def open_genres(self):
        catalog = laselecta.catalog
        self.ids = {os.path.basename(t["path"]): t["id"] for t in catalog.tracks()}
        catalog.set_tracks_genre([self.ids["beat 000.mp3"], self.ids["beat 001.mp3"]], "Trap")
        self.tabs.on_change(types.SimpleNamespace(
            control=types.SimpleNamespace(selected_index=laselecta.TAB_GENRES)))
        find(self.library_tab, ft.ElevatedButton, lambda b: b.text == "Refrescar").on_click(None)
        wait_for(lambda: any(getattr(c, "value", None) == "Trap" for c in walk(self.genres_tab)), "no sale Trap")

    def test_order_folders_by_genre_and_undo_from_the_screen(self):
        self.open_genres()
        self.click("Ordenar carpetas del PC")
        self.click("Mover 2 canciones")
        self.confirm("Mover")
        moved = os.path.join(self.music, "Trap", "beat 000.mp3")
        wait_for(lambda: os.path.exists(moved), "no se movió")
        wait_for(lambda: any(isinstance(c, ft.ElevatedButton) and (c.text or "").startswith("Deshacer")
                             for c in walk(self.genres_tab)), "no se ofrece deshacer")
        self.assertEqual(len([t for t in laselecta.catalog.tracks() if t["missing"]]), 0)

        def listed():
            return laselecta.catalog.playlists_full()[0]["entries"][0]

        self.assertEqual((listed()["track_id"], listed()["path"]), (self.ids["beat 000.mp3"], moved))
        self.tabs.on_change(types.SimpleNamespace(
            control=types.SimpleNamespace(selected_index=laselecta.TAB_TRACKLIST)))
        self.assertFalse(any("no encontrado" in str(getattr(c, "value", "")) for c in walk(self.tracklist_tab)))
        self.tabs.on_change(types.SimpleNamespace(
            control=types.SimpleNamespace(selected_index=laselecta.TAB_GENRES)))
        self.click("Deshacer")
        self.confirm("Devolver")
        wait_for(lambda: os.path.exists(self.paths[0]), "no volvió a su sitio")
        wait_for(lambda: listed()["path"] == self.paths[0], "la tracklist no volvió a la ruta de antes")
        # El hilo termina después de releer las listas: si sigue vivo, tocaría el catálogo de la prueba siguiente
        wait_for(lambda: not any(t.name == "organize" for t in threading.enumerate()), "sigue ordenando")
        self.assertFalse(os.path.exists(os.path.dirname(moved)))
        self.page.update()

    def test_genre_songs_survive_a_play_notice_during_an_update(self):
        self.open_genres()
        row = find(self.genres_tab, ft.Container,
                   lambda c: c.on_click and any(getattr(x, "value", None) == "Sin género" for x in walk(c)))
        row.on_click(None)
        songs = find(self.genres_tab, ft.ListView)
        self.assertEqual(len(songs.controls), min(TRACKS - 2, 100) + (1 if TRACKS - 2 > 100 else 0))
        self.update_interrupted_by(songs, laselecta.genre_view.GenreTab._load_more.__get__(self.genre_tab()))
        self.assertIs(find(self.genres_tab, ft.ListView), songs)      # la misma lista: no vuelve arriba
        self.assert_healthy(songs)

    def genre_tab(self):
        return get_player(self.page).listeners[1].__self__

    def test_gig_sync_does_not_change_the_list_on_screen_in_place(self):
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=laselecta.TAB_GIG)))
        live_list = find(self.gig_tab, ft.ListView)
        dropdown = find(self.gig_tab, ft.Dropdown)
        self.page.update()
        self.assertEqual(len(live_list.controls), 20)
        self.assert_replaced_not_mutated(live_list, lambda: dropdown.on_change(None))
        self.assert_healthy(live_list)
        self.assertEqual(len(live_list.controls), 20)

    def test_the_last_gig_sync_playlist_wins_when_two_repaints_overlap(self):
        short = self.cfg["playlists"][1]                  # «Corta», creada antes de abrir (ver setUp)
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=laselecta.TAB_GIG)))
        live_list = find(self.gig_tab, ft.ListView)
        dropdown = find(self.gig_tab, ft.Dropdown)
        first = self.cfg["playlists"][0]["id"]
        real, threads = gig_sync.usb.quick_check, []

        def slow_usb(sources, destination):
            if not threads:                            # mientras lee el USB, se elige otra tracklist
                threads.append(threading.Thread(target=lambda: self.pick(dropdown, short["id"])))
                threads[0].start()
                threads[0].join(0.5)
            return real(sources, destination)

        with mock.patch.object(gig_sync.usb, "quick_check", slow_usb):
            self.pick(dropdown, first)
            threads[0].join(10)
        self.assertEqual(len(live_list.controls), 3, "se ve la tracklist que ya no está elegida")
        self.assert_healthy(live_list)

    def pick(self, dropdown, value):
        dropdown.value = value
        dropdown.on_change(None)

    def test_download_log_does_not_add_lines_in_place(self):
        live_list = find(self.downloads, ft.ListView)
        url = find(self.downloads, ft.TextField)
        button = find(self.downloads, ft.ElevatedButton, lambda b: b.text == "Descargar")
        url.value = "https://open.spotify.com/track/inventado"

        def message_from_a_thread():
            lines = len(live_list.controls)
            button.on_click(None)                          # el aviso llega desde el hilo de la búsqueda
            wait_for(lambda: len(live_list.controls) > lines and not button.disabled, "no llegó el aviso")

        with mock.patch.object(downloads.sm, "find_candidates", side_effect=ValueError("inventado")):
            self.assert_replaced_not_mutated(live_list, message_from_a_thread)
        self.assert_healthy(live_list)

    # ---------------- diálogos
    def test_add_tracks_dialog_survives_a_search_during_an_update(self):
        find(self.tracklist_tab, ft.ElevatedButton, lambda b: b.text == "Añadir temas").on_click(None)
        dialog = self.open_dialog()
        live_list = find(dialog, ft.ListView)
        search = find(dialog, ft.TextField)
        self.page.update()
        self.assertEqual(len(live_list.controls), TRACKS)
        self.update_interrupted_by(live_list, lambda: self.type_in(search, "beat"))
        self.assert_healthy(live_list)
        self.assertEqual(len(live_list.controls), TRACKS)

    def test_export_to_serato_closes_its_dialog_before_asking_to_replace(self):
        subcrates = os.path.join(self.root, "Music", "_Serato_", "Subcrates")
        os.makedirs(subcrates)
        crate = os.path.join(subcrates, "Directo.crate")
        old = laselecta.serato.crate_bytes([self.paths[-1]])
        with open(crate, "wb") as f:
            f.write(old)
        for name, value in (("main_subcrates_dir", subcrates), ("connected_drives", [])):
            patcher = mock.patch.object(laselecta.serato, name, lambda value=value: value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=laselecta.TAB_TRACKLIST)))
        find(self.tracklist_tab, ft.ElevatedButton, lambda b: b.text == "Exportar").on_click(None)
        export_dialog = self.open_dialog()
        find(export_dialog, ft.Dropdown).value = "serato"
        export_dialog.actions[1].on_click(None)
        open_dialogs = [c for c in walk(self.page) if isinstance(c, ft.AlertDialog) and c.open]
        self.assertEqual([d.title.value for d in open_dialogs], [i18n.t("serato.replace_title")])
        with open(crate, "rb") as f:
            self.assertEqual(f.read(), old, "se reemplazó sin confirmar")
        open_dialogs[0].actions[1].on_click(None)
        with open(crate, "rb") as f:
            self.assertEqual(len(laselecta.serato.read_paths(f.read())), 20)
        copies = os.path.join(os.path.dirname(subcrates), laselecta.serato.BACKUPS_DIR)
        self.assertEqual(len(os.listdir(copies)), 1)
        self.page.update()

    def assert_replaced_not_mutated(self, holder, action):
        """La regla: la lista que estaba en pantalla se queda como estaba y `holder` recibe otra."""
        before = holder.controls
        snapshot = list(before)
        action()
        self.assertEqual(before, snapshot, "se cambió en el sitio la lista que estaba en pantalla")
        self.assertIsNot(holder.controls, before)

    def test_find_file_results_are_not_added_in_place(self):
        self.make_missing(1)
        pending = []
        with mock.patch.object(relocate, "_spawn", pending.append):
            self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=laselecta.TAB_TRACKLIST)))
            find(self.tracklist_tab, ft.TextButton, lambda b: b.text == i18n.t("relocate.find")).on_click(None)
        results = self.open_dialog().content.controls[-1]
        self.assert_replaced_not_mutated(results, pending[0])
        self.assertEqual(len(results.controls), 1)
        self.assert_healthy(results)

    def test_find_all_changes_one_row_without_touching_the_list_in_place(self):
        moved = self.make_missing(2)
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=laselecta.TAB_TRACKLIST)))
        with mock.patch.object(relocate, "_spawn", lambda fn: fn()):
            find(self.tracklist_tab, ft.ElevatedButton,
                 lambda b: b.visible and b.icon == ft.Icons.SEARCH).on_click(None)
        rows = find(self.open_dialog(), ft.ListView)
        self.page.update()
        self.assertEqual(len(rows.controls), 2)
        find(rows.controls[1], ft.TextButton, lambda b: b.text == i18n.t("relocate.pick_row")).on_click(None)
        chosen = types.SimpleNamespace(files=[types.SimpleNamespace(path=moved[1])], path=None)
        self.assert_replaced_not_mutated(rows, lambda: self.picker.on_result(chosen))
        self.assert_healthy(rows)



class LibraryBatchTests(unittest.TestCase):
    """La lista de la Biblioteca por tandas (tarea 11), con 250 fichas inventadas y sin archivos."""

    def setUp(self):
        self.thread_errors = []
        patcher = mock.patch.object(threading, "excepthook",
                                    lambda args: self.thread_errors.append(repr(args.exc_value)))
        patcher.start()
        self.addCleanup(patcher.stop)
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        self.page = ft.Page(Connection(), "tandas", loop)
        self.page._set_attr("platform", "windows", dirty=False)
        theme = laselecta.get_theme_colors("LaSelecta")
        self.view = library_view.LibraryList(
            self.page, theme, threading.RLock(), chips=laselecta.track_chips,
            play_button=lambda t: ft.IconButton(ft.Icons.PLAY_CIRCLE), menu_items=lambda t: [], width=1280)
        tracks = [{"id": f"id{i}", "path": f"/m/beat {i:03d}.mp3", "file": f"beat {i:03d}.mp3",
                   "title": f"beat {i:03d}", "artist": "", "album": "", "genre": "", "bpm": str(80 + i % 60),
                   "key": "Am", "duration": 120.0, "folder_id": 1, "added_at": "", "missing": False}
                  for i in range(250)]
        self.view.set_data(tracks, [{"id": 1, "path": "/m", "missing": False}])
        self.page.add(ft.Column([self.view.top, self.view.header, self.view.list_view], expand=True))
        self.view.render()
        self.page.update()
        self.list = self.view.list_view

    def assert_healthy(self):
        for _ in range(2):
            self.page.update()
        self.assertEqual([row for row in self.list.controls if row.uid is None], [], "filas sin enviar")
        self.assertEqual(self.thread_errors, [])

    def interrupt_update_with(self, action):
        row = self.list.controls[0]
        original, threads = row.before_update, []

        def hooked():
            original()
            if not threads:
                threads.append(threading.Thread(target=action))
                threads[0].start()
                threads[0].join(0.5)

        row.before_update = hooked
        self.page.update()
        row.before_update = original
        threads[0].join(10)
        self.assertFalse(threads[0].is_alive(), "el segundo hilo no terminó")

    def test_a_batch_arriving_during_an_update_does_not_break_the_list(self):
        self.interrupt_update_with(self.view.load_more)
        self.assert_healthy()
        self.assertEqual(len([c for c in self.list.controls if c.data != "more"]), 200)

    def test_a_batch_does_not_change_the_list_on_screen_in_place(self):
        before = self.list.controls
        snapshot = list(before)
        self.view.load_more()
        self.assertEqual(before, snapshot)
        self.assertIsNot(self.list.controls, before)
        self.assert_healthy()

    def test_a_search_and_a_batch_at_the_same_time(self):
        def search():
            self.view.search_field.value = "beat 1"
            self.view._on_search()

        threads = [threading.Thread(target=self.view.load_more), threading.Thread(target=search)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(10)
        self.assert_healthy()
        self.view.load_more()
        self.assertEqual(len([c for c in self.list.controls if c.data != "more"]), len(self.view.shown))
        self.assert_healthy()


class SnackTests(unittest.TestCase):
    """Un solo SnackBar por sesión (ui_helpers.install_snack).

    Flet 0.25 envuelve el navegador con cada SnackBar del overlay; uno nuevo con música sonando recoloca el árbol y
    `flet_audio` deja de mandar la posición y el fin del tema (2026-12-05). Aquí se comprueba lo que envía Python;
    lo que hace el cliente con el `ft.Audio` real no se puede comprobar sin ventana.
    """

    class Recorder(Connection):
        def __init__(self):
            super().__init__()
            self.sent = []

        def send_commands(self, session_id, commands):
            self.sent.extend(commands)
            return super().send_commands(session_id, commands)

    def setUp(self):
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        self.conn = self.Recorder()
        self.page = ft.Page(self.conn, "avisos", loop)
        self.page.data = {}
        self.page.overlay.append(ft.FilePicker())
        self.page.overlay.append(ft.Audio(src="tema.mp3"))
        self.bar = ui_helpers.install_snack(self.page)
        self.page.update()
        self.overlay = list(self.page.overlay)

    def opened(self):
        """Textos de los avisos abiertos desde la última llamada."""
        sets = [c for c in self.conn.sent if c.name == "set" and c.values == [self.bar.uid]]
        texts = [sub.attrs.get("value") for c in self.conn.sent if c.name == "add" and c.attrs.get("to") == self.bar.uid
                 for sub in c.commands]
        self.conn.sent.clear()
        return [s.attrs.get("open") for s in sets], texts

    def test_los_avisos_no_anaden_nada_al_overlay(self):
        for i in range(5):
            ui_helpers.snack(self.page, f"aviso {i}")
        self.assertEqual(self.page.overlay, self.overlay)
        self.assertIs(ui_helpers.install_snack(self.page), self.bar)

    def test_cada_aviso_se_vuelve_a_abrir_con_su_texto(self):
        ui_helpers.snack(self.page, "primero")
        self.assertEqual(self.opened(), (["true"], ["primero"]))
        ui_helpers.snack(self.page, "segundo", duration=12000)
        self.assertEqual(self.opened(), (["true"], ["segundo"]))
        self.assertEqual(self.bar.duration, 12000)
        ui_helpers.snack(self.page, "tercero")
        self.assertEqual(self.bar.duration, 4000)       # vuelve a la duración de Flet

    def test_se_abre_aunque_el_cliente_lo_haya_dado_por_cerrado(self):
        ui_helpers.snack(self.page, "primero")
        self.bar._set_attr("open", "false", dirty=False)  # lo que manda el cliente tras mostrarlo
        self.conn.sent.clear()
        ui_helpers.snack(self.page, "segundo")
        self.assertEqual(self.opened(), (["true"], ["segundo"]))

    def test_sin_install_snack_se_crea_uno_y_se_reutiliza(self):
        del self.page.data["snack_bar"]
        with self.assertLogs("artistos.ui_helpers", "WARNING"):
            ui_helpers.snack(self.page, "uno")
        ui_helpers.snack(self.page, "dos")
        self.assertEqual(len(self.page.overlay), len(self.overlay) + 1)

    def test_dos_avisos_a_la_vez(self):
        threads = [threading.Thread(target=ui_helpers.snack, args=(self.page, f"hilo {i}")) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        self.assertEqual(self.page.overlay, self.overlay)
        self.assertTrue(self.bar.open)
        self.assertTrue(self.bar.content.value.startswith("hilo "))

if __name__ == "__main__":
    unittest.main()
