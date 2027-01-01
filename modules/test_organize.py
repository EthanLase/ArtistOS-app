"""
Pruebas de ordenar la música por géneros (ADR 0031): agrupar, vista previa, mover, deshacer y recuperarse de un
cierre a medias; y la pestaña «Géneros» con Flet simulado. Archivos inventados en carpetas temporales: nunca música
real ni el artist_os_data.json real.

    python -m unittest -v modules.test_organize
"""
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()
ft.dropdown = types.SimpleNamespace(
    Option=lambda key=None, text=None, **kw: fake_flet.Ctl(key=key, text=text, **kw))

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import catalog  # noqa: E402
from modules import library_scan  # noqa: E402
from modules import organize  # noqa: E402
from modules import genre_view as gv  # noqa: E402


class GenreNameTests(unittest.TestCase):
    def test_the_same_genre_written_in_several_ways_is_one(self):
        tracks = [{"genre": g} for g in ("Trap", "trap ", "TRAP", "Trap", "Música  Urbana", "musica urbana", "", None)]
        found, without = organize.groups(tracks)
        self.assertEqual([(g["name"], len(g["tracks"])) for g in found], [("Música Urbana", 2), ("Trap", 4)])
        self.assertEqual(len(without), 2)

    def test_folder_names_are_valid_on_windows(self):
        for genre, folder in (("Hip Hop/Rap", "Hip Hop-Rap"), ("R&B", "R&B"), ("¿Qué? <raro>: *", "¿Qué raro"),
                              ("..", ""), ("../../x", "x"), ("Con", "Con_"), ("Trap.", "Trap"), ("", "")):
            self.assertEqual(organize.folder_name(genre), folder)


class OrganizeCase(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(dir=TMP)
        self.music = os.path.join(self.base, "Musica")
        self.projects = os.path.join(self.base, "Proyectos")
        for folder in (self.music, self.projects):
            os.makedirs(folder)
        for target, name, value in ((ds, "BASE_DIR", os.path.join(self.base, "datos")),
                                    (ds, "MUSIC_DIR", self.projects), (ds, "_cache", {"projects": []})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        catalog.close_all()
        self.addCleanup(catalog.close_all)
        self.folder_id = catalog.add_folder(self.music)["id"]

    def file(self, name, genre="", root=None):
        """Crea un archivo inventado y su ficha (escaneando). Devuelve su ruta."""
        path = os.path.join(root or self.music, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(name.encode())
        library_scan.scan()
        if genre:
            catalog.set_tracks_genre([self.track(path)["id"]], genre)
        return path

    def track(self, path):
        return next(t for t in catalog.tracks() if t["path"] == path)

    def tree(self, root=None):
        root = root or self.music
        return sorted(os.path.relpath(os.path.join(d, n), root).replace("\\", "/")
                      for d, _s, names in os.walk(root) for n in names)

    def targets(self, plan):
        return {os.path.basename(m["src"]): os.path.relpath(m["dst"], m["root"]).replace("\\", "/")
                for m in plan["moves"]}


class CatalogGenreTests(OrganizeCase):
    def test_a_genre_set_by_hand_survives_a_rescan(self):
        path = self.file("a.mp3", " Trap  latino ")
        with open(path, "ab") as f:
            f.write(b"mas")
        library_scan.scan()
        self.assertEqual(self.track(path)["genre"], "Trap latino")

    def test_all_or_nothing(self):
        path = self.file("a.mp3", "Trap")
        with self.assertRaises(KeyError):
            catalog.set_tracks_genre([self.track(path)["id"], "no-existe"], "House")
        self.assertEqual(self.track(path)["genre"], "Trap")


class PreviewTests(OrganizeCase):
    def test_each_song_goes_to_the_folder_of_its_genre_and_nothing_is_touched(self):
        self.file("a.mp3", "Trap")
        self.file("b.mp3", "trap")
        self.file("c.mp3", "Hip Hop/Rap")
        self.file("d.mp3")
        before = self.tree()
        plan = organize.preview()
        self.assertEqual(self.targets(plan), {"a.mp3": "Trap/a.mp3", "b.mp3": "Trap/b.mp3",
                                              "c.mp3": "Hip Hop-Rap/c.mp3"})
        self.assertEqual(plan["kept"], {organize.NO_GENRE: 1})
        self.assertEqual(self.tree(), before)

    def test_subfolders_stay_unless_asked_and_then_keep_their_name(self):
        self.file("Disco/a.mp3", "Trap")
        self.assertEqual(organize.preview()["kept"], {organize.SUBFOLDER: 1})
        self.assertEqual(self.targets(organize.preview(subfolders=True)), {"a.mp3": "Trap/Disco/a.mp3"})

    def test_a_song_whose_genre_changed_moves_to_the_other_genre(self):
        self.file("Trap/a.mp3", "House")
        self.file("Trap/Disco/b.mp3", "House")
        self.file("Trap/c.mp3", "Trap")
        plan = organize.preview()
        self.assertEqual(self.targets(plan), {"a.mp3": "House/a.mp3", "b.mp3": "House/Disco/b.mp3"})
        self.assertEqual(plan["kept"], {organize.IN_PLACE: 1})

    def test_a_genre_folder_that_no_song_uses_any_more_is_still_known(self):
        path = self.file("a.mp3", "Trap")
        organize.apply(organize.preview()["moves"])
        moved = os.path.join(self.music, "Trap", "a.mp3")
        catalog.set_tracks_genre([self.track(moved)["id"]], "House")
        self.assertEqual(self.targets(organize.preview()), {"a.mp3": "House/a.mp3"})
        self.assertFalse(os.path.exists(path))

    def test_an_existing_folder_with_other_capitals_is_reused(self):
        os.makedirs(os.path.join(self.music, "TRAP"))
        self.file("a.mp3", "Trap")
        self.assertEqual(self.targets(organize.preview()), {"a.mp3": "TRAP/a.mp3"})

    def test_a_library_folder_that_is_already_the_genre(self):
        other = os.path.join(self.base, "Trap")
        os.makedirs(other)
        catalog.add_folder(other)
        self.file("a.mp3", "trap", root=other)
        self.assertEqual(organize.preview()["kept"], {organize.IN_PLACE: 1})

    def test_repeated_names_get_a_number(self):
        self.file("Trap/a.mp3", "Trap")
        self.file("a.mp3", "Trap")
        self.file("x/a.mp3", "Trap")
        plan = organize.preview(subfolders=False)
        self.assertEqual(self.targets(plan), {"a.mp3": "Trap/a (2).mp3"})

    def test_what_artistos_uses_is_never_moved(self):
        catalog.add_folder(self.projects)
        self.file("Album/Tema/beat.mp3", "Trap", root=self.projects)
        linked = self.file("enlazado.mp3", "Trap")
        ds.get_data()["projects"] = [{"tracks": [], "subfolders": [{"tracks": [{"beat_path": linked}]}]}]
        plan = organize.preview(subfolders=True)
        self.assertEqual(plan["moves"], [])
        self.assertEqual(plan["kept"], {organize.APP: 1, organize.IN_USE: 1})

    def test_gig_sync_copies_and_daw_projects_stay(self):
        usb = os.path.join(self.base, "usb")
        os.makedirs(usb)
        catalog.add_folder(usb)
        self.file("a.mp3", "Trap", root=usb)
        for name in (os.path.join(usb, ".artistos-usb.json"), os.path.join(self.music, "Sesion", "x.flp")):
            os.makedirs(os.path.dirname(name), exist_ok=True)
            open(name, "w").close()
        self.file("Sesion/Samples/kick.wav", "Trap")
        plan = organize.preview(subfolders=True)
        self.assertEqual(plan["moves"], [])
        self.assertEqual(plan["kept"], {organize.USB: 1, organize.DAW: 1})

    def test_only_the_chosen_folders(self):
        other = os.path.join(self.base, "Otra")
        os.makedirs(other)
        other_id = catalog.add_folder(other)["id"]
        self.file("a.mp3", "Trap")
        self.file("b.mp3", "Trap", root=other)
        self.assertEqual(self.targets(organize.preview({other_id})), {"b.mp3": "Trap/b.mp3"})

    def test_a_file_that_is_not_there(self):
        os.remove(self.file("a.mp3", "Trap"))
        self.assertEqual(organize.preview()["kept"], {organize.MISSING: 1})


class MoveTests(OrganizeCase):
    def test_moving_keeps_the_track_its_data_and_its_tracklists(self):
        path = self.file("a.mp3", "Trap")
        track = self.track(path)
        entry = {"path": path, "title": "a", "artist": "", "album": "", "genre": "", "bpm": None,
                 "musical_key": "", "duration": 0.0}
        catalog.replace_playlists([{"id": "p", "name": "Set", "entries": [entry]}])
        result = organize.apply(organize.preview()["moves"])
        dst = os.path.join(self.music, "Trap", "a.mp3")
        self.assertEqual(result, {"moved": [(path, dst)], "failed": [], "cancelled": False})
        after = catalog.get_track(track["id"])
        self.assertEqual((after["path"], after["genre"], after["missing"]), (dst, "Trap", False))
        listed = catalog.playlists_full()[0]["entries"][0]
        self.assertEqual((listed["track_id"], listed["path"]), (track["id"], dst))
        self.assertEqual(catalog.playlist_entries("p")[0]["path"], dst)
        summary = library_scan.scan()                      # reescanear no crea ni pierde nada
        self.assertEqual((summary["added"], summary["missing"], summary["unchanged"]), (0, 0, 1))

    def test_undo_puts_everything_back_and_removes_only_the_folders_it_made(self):
        os.makedirs(os.path.join(self.music, "House"))
        self.file("a.mp3", "Trap")
        self.file("b.mp3", "House")
        self.file("Disco/c.mp3", "Trap")
        before = self.tree()
        organize.apply(organize.preview(subfolders=True)["moves"])
        self.assertEqual(self.tree(), ["House/b.mp3", "Trap/Disco/c.mp3", "Trap/a.mp3"])
        self.assertEqual(organize.last_batch()["count"], 3)
        result = organize.undo()
        self.assertEqual((len(result["moved"]), result["failed"], result["gone"]), (3, [], 0))
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.music, "Trap")))
        self.assertTrue(os.path.isdir(os.path.join(self.music, "House")))
        self.assertEqual(sorted(t["path"] for t in catalog.tracks()),
                         sorted(os.path.join(self.music, *n.split("/")) for n in before))
        self.assertIsNone(organize.last_batch())

    def test_undo_goes_back_one_step_at_a_time(self):
        self.file("a.mp3", "Trap")
        organize.apply(organize.preview()["moves"])
        catalog.set_tracks_genre([catalog.tracks()[0]["id"]], "House")
        organize.apply(organize.preview()["moves"])
        self.assertEqual(self.tree(), ["House/a.mp3"])
        organize.undo()
        self.assertEqual(self.tree(), ["Trap/a.mp3"])
        organize.undo()
        self.assertEqual(self.tree(), ["a.mp3"])

    def test_it_never_overwrites_a_file_that_appeared_after_the_preview(self):
        path = self.file("a.mp3", "Trap")
        moves = organize.preview()["moves"]
        os.makedirs(os.path.join(self.music, "Trap"))
        with open(moves[0]["dst"], "w") as f:
            f.write("otro")
        result = organize.apply(moves)
        self.assertEqual(len(result["failed"]), 1)
        self.assertTrue(os.path.exists(path))
        with open(moves[0]["dst"]) as f:
            self.assertEqual(f.read(), "otro")
        self.assertIsNone(organize.last_batch())

    def test_undo_does_not_overwrite_and_can_be_tried_again(self):
        path = self.file("a.mp3", "Trap")
        organize.apply(organize.preview()["moves"])
        with open(path, "w") as f:
            f.write("otro")
        self.assertEqual(len(organize.undo()["failed"]), 1)
        self.assertEqual(organize.last_batch()["count"], 1)
        os.remove(path)
        self.assertEqual(len(organize.undo()["moved"]), 1)

    def test_undo_skips_what_the_user_moved_by_hand(self):
        self.file("a.mp3", "Trap")
        organize.apply(organize.preview()["moves"])
        os.rename(os.path.join(self.music, "Trap", "a.mp3"), os.path.join(self.base, "fuera.mp3"))
        self.assertEqual(organize.undo(), {"moved": [], "failed": [], "gone": 1})
        self.assertIsNone(organize.last_batch())

    def test_one_failure_does_not_stop_the_rest(self):
        a = self.file("a.mp3", "Trap")
        self.file("b.mp3", "House")
        moves = organize.preview()["moves"]
        os.remove(a)
        result = organize.apply(moves)
        self.assertEqual((len(result["moved"]), [p for p, _e in result["failed"]]), (1, [a]))
        self.assertEqual(self.tree(), ["House/b.mp3"])
        self.assertFalse(os.path.exists(os.path.join(self.music, "Trap")))     # la que se creó para nada

    def test_if_the_catalog_fails_the_file_goes_back(self):
        path = self.file("a.mp3", "Trap")
        moves = organize.preview()["moves"]
        with mock.patch.object(catalog, "move_track", side_effect=OSError("disco lleno")):
            result = organize.apply(moves)
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(self.tree(), ["a.mp3"])
        self.assertEqual(catalog.tracks()[0]["path"], path)

    def test_a_locked_file_is_tried_again(self):
        self.file("a.mp3", "Trap")
        real, calls = os.rename, []

        def locked_twice(src, dst):
            calls.append(src)
            if len(calls) < 3:
                error = PermissionError("en uso")
                error.winerror = organize.LOCKED_ERROR
                raise error
            real(src, dst)

        with mock.patch.object(organize.os, "rename", locked_twice), mock.patch.object(organize, "LOCKED_WAIT", 0):
            self.assertEqual(len(organize.apply(organize.preview()["moves"])["moved"]), 1)
        self.assertEqual(len(calls), 3)

    def test_cancelling_leaves_what_was_moved_ready_to_undo(self):
        self.file("a.mp3", "Trap")
        self.file("b.mp3", "Trap")
        cancel = threading.Event()
        result = organize.apply(organize.preview()["moves"], progress=lambda *a: cancel.set(), cancel=cancel)
        self.assertEqual((len(result["moved"]), result["cancelled"]), (1, True))
        organize.undo()
        self.assertEqual(self.tree(), ["a.mp3", "b.mp3"])

    def test_not_during_a_scan(self):
        self.file("a.mp3", "Trap")
        moves = organize.preview()["moves"]
        with library_scan.exclusive():
            with self.assertRaises(library_scan.ScanBusy):
                organize.apply(moves)
        self.assertEqual(self.tree(), ["a.mp3"])

    def test_closing_the_app_half_way_can_be_undone(self):
        self.file("a.mp3", "Trap")
        self.file("b.mp3", "Trap")
        moves = organize.preview()["moves"]
        # Como si se hubiera cerrado justo después de mover el primero y antes de tocar el catálogo
        catalog.save_organize_log([{"at": "x", "pending": True, "dirs": [], "genres": ["Trap"],
                                    "moves": [[m["track_id"], m["src"], m["dst"]] for m in moves]}])
        os.makedirs(os.path.dirname(moves[0]["dst"]))
        os.rename(moves[0]["src"], moves[0]["dst"])
        self.assertEqual(organize.recover(), 1)
        self.assertEqual(catalog.get_track(moves[0]["track_id"])["path"], moves[0]["dst"])
        self.assertEqual(organize.last_batch()["count"], 1)
        self.assertEqual(organize.recover(), 0)
        organize.undo()
        self.assertEqual(self.tree(), ["a.mp3", "b.mp3"])


class Theme(dict):
    def __missing__(self, key):
        return key


class Player:
    def __init__(self):
        self.playing, self.current_path, self.queue, self.stopped = False, None, [], 0

    def add_listener(self, fn):
        return lambda: None

    def play(self, track, queue, source, index):
        self.playing, self.current_path, self.queue = True, track["path"], list(queue)

    def stop(self):
        self.playing, self.current_path, self.queue = False, None, []
        self.stopped += 1


def walk(control):
    yield control
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        if isinstance(child, fake_flet.Ctl):
            yield from walk(child)


class ScreenTests(OrganizeCase):
    def setUp(self):
        super().setUp()
        self.snacks, self.forms, self.confirms, self.moved = [], [], [], 0
        fakes = {"snack": lambda page, msg, duration=None: self.snacks.append(msg),
                 "form_dialog": lambda page, theme, title, controls, ok_text, on_ok, **kw:
                     self.forms.append((title, controls, on_ok)),
                 "confirm_dialog": lambda page, theme, title, text, on_confirm, ok_text=None:
                     self.confirms.append((title, on_confirm)),
                 "_spawn": lambda fn: fn()}
        for name, fake in fakes.items():
            p = mock.patch.object(gv, name, fake)
            p.start()
            self.addCleanup(p.stop)
        self.player = Player()

    def open(self, **kw):
        self.tab = gv.GenreTab(fake_flet.Ctl(), Theme(), self.player, suggested=["Trap", "House"],
                               on_changed=self.reload, on_moved=self.on_moved, **kw)
        self.reload()
        self.tab.show()
        return self.tab

    def reload(self):
        self.tab.set_data([dict(t, artist="") for t in catalog.tracks() if not t["missing"]])

    def on_moved(self):
        self.moved += 1
        self.reload()

    def texts(self):
        return [v for c in walk(self.tab.container) for v in (c.value, c.text, c.args[0] if c.args else None)
                if isinstance(v, str)]

    def genre_of(self, name):
        return next(t["genre"] for t in catalog.tracks() if os.path.basename(t["path"]) == name)

    def test_home_lists_the_genres_and_the_ones_without(self):
        self.file("a.mp3", "Trap")
        self.file("b.mp3")
        self.open()
        for text in ("Trap", "Sin género", "1 canción", "Clasificar 1 sin género", "Ordenar carpetas del PC"):
            self.assertIn(text, self.texts())

    def test_an_empty_library_and_a_phone(self):
        self.open(can_move=False)
        self.assertIn("Todavía no hay música. Añade una carpeta en la pestaña Biblioteca.", self.texts())
        self.file("a.mp3", "Trap")
        self.reload()
        self.assertNotIn("Ordenar carpetas del PC", self.texts())

    def test_classifying_one_by_one_plays_the_next_and_can_go_back(self):
        for name in ("a.mp3", "b.mp3", "c.mp3"):
            self.file(name)
        tab = self.open()
        tab.go("sort")
        self.assertIn("Quedan 3. Escucha cada una y pulsa su género.", self.texts())
        first = tab._pending()[0]
        self.player.play(first, [first], "", 0)
        tab.classify(first, "trap")
        self.assertEqual(self.genre_of("a.mp3"), "Trap")               # como el propuesto, no «trap»
        self.assertEqual(os.path.basename(self.player.current_path), "b.mp3")
        tab.classify(first, "House")                                   # un doble clic no la cambia
        self.assertEqual(self.genre_of("a.mp3"), "Trap")
        tab.skip(tab._pending()[0])
        self.assertEqual([t["title"] for t in tab._pending()], ["c", "b"])
        tab.previous()
        self.assertEqual(self.genre_of("a.mp3"), "")
        self.assertEqual([t["title"] for t in tab._pending()], ["a", "c", "b"])
        for t in list(tab._pending()):
            tab.classify(t, "House")
        self.assertIn("Todas tus canciones tienen género.", self.texts())
        tab.classify(first, "   ")
        self.assertEqual(self.snacks, ["Elige un género o escribe uno."])

    def test_changing_several_and_joining_two_genres(self):
        for name in ("a.mp3", "b.mp3"):
            self.file(name)
        self.file("c.mp3", "House")
        tab = self.open()
        tab.go("genre", gv.NO_GENRE)
        tab.choose_genre(tab._shown())
        title, (dd, new), ok = self.forms[-1]
        self.assertEqual(title, "Género de 2 canciones")
        self.assertFalse(ok())                                         # sin elegir nada
        dd.value = "House"
        new.value = "Drill"                                            # lo escrito manda
        self.assertTrue(ok())
        self.assertEqual(tab.screen, "home")                           # ya no queda ninguna sin género
        tab.go("genre", "drill")
        tab.rename_dialog()
        self.forms[-1][1][0].value = "house"
        self.assertTrue(self.forms[-1][2]())
        self.assertEqual({t["genre"] for t in catalog.tracks()}, {"House"})
        self.assertEqual((tab.screen, tab.key), ("genre", "house"))
        tab.rename_dialog()
        self.forms[-1][1][0].value = "HOUSE"
        self.forms[-1][2]()
        self.assertEqual({t["genre"] for t in catalog.tracks()}, {"HOUSE"})

    def test_moving_from_the_screen_stops_the_song_and_offers_to_undo(self):
        a = self.file("a.mp3", "Trap")
        self.file("b.mp3")
        tab = self.open()
        tab.go("folders")
        self.assertIn("1 no tiene género y se queda donde está.", [t.lstrip("· ") for t in self.texts()])
        self.player.play(self.track(a), [self.track(a)], "", 0)
        tab.confirm_move()
        self.assertEqual(self.tree(), ["a.mp3", "b.mp3"])              # hasta confirmar, nada
        self.confirms[-1][1]()
        self.assertEqual(self.tree(), ["Trap/a.mp3", "b.mp3"])
        self.assertEqual((self.player.stopped, self.moved, self.snacks), (1, 1, ["1 canción movida."]))
        self.assertIn("Deshacer el último orden (1)", self.texts())
        tab.confirm_undo()
        self.confirms[-1][1]()
        self.assertEqual(self.tree(), ["a.mp3", "b.mp3"])
        self.assertEqual(self.snacks[-1], "1 canción devuelta a su sitio.")

    def test_the_queue_follows_the_files(self):
        a, b = self.file("a.mp3", "Trap"), self.file("b.mp3")
        tab = self.open()
        self.player.play(self.track(b), [self.track(b), self.track(a)], "", 0)
        tab.go("folders")
        tab.confirm_move()
        self.confirms[-1][1]()
        self.assertEqual(self.player.stopped, 0)
        self.assertEqual([t["path"] for t in self.player.queue], [b, os.path.join(self.music, "Trap", "a.mp3")])

    def test_it_does_not_move_while_something_else_is_using_the_files(self):
        self.file("a.mp3", "Trap")
        tab = self.open(busy=lambda: "analizando")
        tab.go("folders")
        self.assertIsNone(tab.confirm_move())
        self.assertEqual(self.snacks, ["analizando"])
        tab.busy = lambda: ""
        tab.confirm_move()
        with library_scan.exclusive():
            self.confirms[-1][1]()
        self.assertIn("La Biblioteca se está leyendo", self.snacks[-1])
        self.assertEqual(self.tree(), ["a.mp3"])
        self.assertFalse(tab.moving)

    def test_unticking_a_folder_and_asking_for_subfolders(self):
        self.file("Disco/a.mp3", "Trap")
        other = os.path.join(self.base, "Otra")
        os.makedirs(other)
        catalog.add_folder(other)
        self.file("b.mp3", "Trap", root=other)
        tab = self.open()
        tab.go("folders")
        self.assertEqual(len(tab.plan["moves"]), 1)
        switch = next(c for c in walk(tab.container) if type(c).__name__ == "Switch")
        switch.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=True)))
        self.assertEqual(len(tab.plan["moves"]), 2)
        box = next(c for c in walk(tab.container) if type(c).__name__ == "Checkbox" and c.label == other)
        box.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=False)))
        self.assertEqual([m["title"] for m in tab.plan["moves"]], ["a"])


if __name__ == "__main__":
    unittest.main()
