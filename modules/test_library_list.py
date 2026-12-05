"""
Pruebas de la lista de la Biblioteca (tarea 11 de LaSelecta): búsqueda, filtros, orden, tandas y la pantalla
con Flet simulado. Fichas inventadas en memoria: no se lee ningún archivo ni el artist_os_data.json real.

    python -m unittest -v modules.test_library_list

Las pruebas de tiempo usan 5000 y 10000 fichas y escriben lo que tardan (el límite es holgado para el CI).
"""
import os
import random
import sys
import tempfile
import threading
import time
import types
import unittest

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
from modules import library_list as ll  # noqa: E402
from modules import library_view as lv  # noqa: E402

KEYS = ["C", "Am", "G", "Em", "D", "Bm", "F#m", "Gm", "Cm", "F", "Bb", ""]
WORDS = ["noche", "barrio", "fría", "calle", "luz", "sombra", "canción", "ritmo", "año", "pingüino"]


def track(title, artist="", album="", genre="", bpm="", key="", duration=0.0, folder_id=1,
          added_at="2026-12-01T10:00:00", missing=False, file=None, id=None, type=None, tags=()):
    return {"id": id or title, "path": f"/m/{title}.mp3", "file": file or f"{title}.mp3", "title": title,
            "artist": artist, "album": album, "genre": genre, "bpm": str(bpm) if bpm else "", "key": key,
            "duration": duration, "folder_id": folder_id, "added_at": added_at, "missing": missing,
            "type": type, "tags": set(tags)}


def invented(n, seed=11):
    """`n` fichas inventadas, repartidas en 3 carpetas, con un 5 % no encontradas, 4 tipos (y sin tipo) y
    hasta 3 de 20 etiquetas."""
    rnd = random.Random(seed)
    labels = random.Random(seed + 1)             # aparte, para que el resto de datos no cambie
    out = []
    for i in range(n):
        title = f"{rnd.choice(WORDS).capitalize()} {rnd.choice(WORDS)} {i:05d}"
        out.append(track(title, artist=rnd.choice(["Ana", "Lase", "Óscar", ""]), album=rnd.choice(["", "Calle"]),
                         genre=rnd.choice(["boom bap", "trap", "drill", ""]),
                         bpm=rnd.choice([0, 0] + list(range(70, 160))), key=rnd.choice(KEYS),
                         duration=rnd.choice([0.0, 95.0, 180.5, 240.0]), folder_id=rnd.choice([1, 2, 3]),
                         added_at=f"2026-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}T10:00:00",
                         missing=rnd.random() < 0.05, id=f"id{i}",
                         type=labels.choice([None, 1, 2, 3, 4]),
                         tags=labels.sample(range(1, 21), labels.randint(0, 3))))
    return out


def titles(tracks):
    return [t["title"] for t in tracks]


class NormalizeTests(unittest.TestCase):
    def test_case_and_accents_do_not_matter(self):
        self.assertEqual(ll.normalize("Canción PINGÜINO Óscar"), "cancion pinguino oscar")

    def test_the_enye_is_kept(self):
        self.assertEqual(ll.normalize("AÑO"), "año")
        self.assertNotEqual(ll.normalize("año"), ll.normalize("ano"))

    def test_empty_and_none(self):
        self.assertEqual(ll.normalize(None), "")
        self.assertEqual(ll.normalize(""), "")


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tracks = [
            track("Noche fría", artist="Ana", genre="Boom bap"),
            track("Barrio v2", artist="Lase", album="Calle"),
            track("Intro directo", artist="Óscar", file="maqueta_17.wav"),
            track("Canción del año", genre="trap"),
        ]

    def search(self, text):
        return titles(ll.apply(self.tracks, ll.Query(text=text), ll.SearchIndex(self.tracks)))

    def test_without_text_everything_is_shown(self):
        self.assertEqual(len(self.search("")), 4)
        self.assertEqual(len(self.search("   ")), 4)

    def test_it_looks_in_title_artist_album_genre_and_file_name(self):
        self.assertEqual(self.search("noche"), ["Noche fría"])
        self.assertEqual(self.search("lase"), ["Barrio v2"])
        self.assertEqual(self.search("calle"), ["Barrio v2"])
        self.assertEqual(self.search("boom"), ["Noche fría"])
        self.assertEqual(self.search("maqueta_17"), ["Intro directo"])

    def test_without_caring_about_case_or_accents(self):
        self.assertEqual(self.search("FRIA"), ["Noche fría"])
        self.assertEqual(self.search("oscar"), ["Intro directo"])
        self.assertEqual(self.search("cancion"), ["Canción del año"])

    def test_every_word_has_to_be_there_in_any_order(self):
        self.assertEqual(self.search("ana noche"), ["Noche fría"])
        self.assertEqual(self.search("noche lase"), [])

    def test_the_old_helper_still_works_for_add_tracks(self):
        self.assertEqual(titles(ll.filter_tracks(self.tracks, "trap")), ["Canción del año"])
        self.assertEqual(len(ll.filter_tracks(self.tracks, "")), 4)

    def test_a_track_edited_later_is_found_after_forget(self):
        index = ll.SearchIndex(self.tracks)
        self.tracks[1]["genre"] = "drill"
        self.assertEqual(titles(ll.apply(self.tracks, ll.Query(text="drill"), index)), [])
        index.forget(self.tracks[1])
        self.assertEqual(titles(ll.apply(self.tracks, ll.Query(text="drill"), index)), ["Barrio v2"])

    def test_a_track_that_was_not_indexed_is_still_searched(self):
        index = ll.SearchIndex(self.tracks[:1])
        self.assertEqual(titles(ll.apply(self.tracks, ll.Query(text="barrio"), index)), ["Barrio v2"])


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.tracks = [
            track("A", folder_id=1, bpm=90, key="Am"),
            track("B", folder_id=2, bpm=92),
            track("C", folder_id=3, key="Gm"),
            track("D", folder_id=1),
            track("E", folder_id=2, bpm=88, key="C", missing=True),
        ]

    def shown(self, **query):
        return titles(ll.apply(self.tracks, ll.Query(**query)))

    def test_missing_ones_are_hidden_unless_asked(self):
        self.assertEqual(self.shown(), ["A", "B", "C", "D"])
        self.assertEqual(self.shown(show_missing=True), ["A", "B", "C", "D", "E"])

    def test_by_one_folder_or_several(self):
        self.assertEqual(self.shown(folders={1}), ["A", "D"])
        self.assertEqual(self.shown(folders={2, 3}), ["B", "C"])
        self.assertEqual(self.shown(folders={2}, show_missing=True), ["B", "E"])

    def test_a_folder_without_tracks_shows_nothing(self):
        self.assertEqual(self.shown(folders={99}), [])

    def test_only_the_ones_without_bpm_or_key(self):
        self.assertEqual(self.shown(only_unanalyzed=True), ["B", "C", "D"])

    def test_filters_and_search_together(self):
        self.tracks[3]["artist"] = "Ana"
        self.assertEqual(self.shown(text="ana", folders={1}, only_unanalyzed=True), ["D"])

    def test_active_filters_count_for_the_button(self):
        self.assertEqual(ll.active_filters(ll.Query(text="x", sort="bpm")), 0)
        self.assertEqual(ll.active_filters(ll.Query(folders={1, 2}, only_unanalyzed=True, show_missing=True)), 3)
        self.assertEqual(ll.active_filters(ll.Query(types={1, 2}, tags={7, 8, 9})), 2)


class TypeAndTagFilterTests(unittest.TestCase):
    """Tarea 12: tipos (vale cualquiera de los marcados) y etiquetas (tiene que tenerlas todas)."""

    def setUp(self):
        self.tracks = [
            track("A", type=1, tags={10, 11}),
            track("B", type=2, tags={10}),
            track("C", type=None, tags={11}),
            track("D", type=1),
            track("E", type=1, tags={10, 11}, missing=True),
        ]

    def shown(self, **query):
        return titles(ll.apply(self.tracks, ll.Query(**query)))

    def test_one_type_or_several(self):
        self.assertEqual(self.shown(types={1}), ["A", "D"])
        self.assertEqual(self.shown(types={1, 2}), ["A", "B", "D"])

    def test_without_type(self):
        self.assertEqual(self.shown(types={ll.NO_TYPE}), ["C"])
        self.assertEqual(self.shown(types={ll.NO_TYPE, 2}), ["B", "C"])

    def test_a_track_without_the_type_or_tags_keys_counts_as_without_them(self):
        bare = {k: v for k, v in track("F").items() if k not in ("type", "tags")}
        self.tracks.append(bare)
        self.assertEqual(self.shown(types={ll.NO_TYPE}), ["C", "F"])
        self.assertNotIn("F", self.shown(tags={10}))

    def test_tags_must_all_be_there(self):
        self.assertEqual(self.shown(tags={10}), ["A", "B"])
        self.assertEqual(self.shown(tags={10, 11}), ["A"])
        self.assertEqual(self.shown(tags={99}), [])

    def test_type_tags_missing_and_search_together(self):
        self.assertEqual(self.shown(types={1}, tags={10, 11}, show_missing=True), ["A", "E"])
        self.tracks[0]["artist"] = "Ana"
        self.assertEqual(self.shown(types={1, 2}, tags={10}, text="ana"), ["A"])


class SortTests(unittest.TestCase):
    def setUp(self):
        self.tracks = [
            track("delta", artist="Zeta", bpm=140, key="Am", duration=200, genre="trap", folder_id=2,
                  added_at="2026-12-03T10:00:00"),
            track("Álamo", artist="", bpm=0, key="", duration=0, folder_id=1, added_at="2026-12-01T10:00:00"),
            track("beta", artist="ana", bpm=90, key="C", duration=95, genre="Boom bap", folder_id=1,
                  added_at="2026-12-02T10:00:00"),
            track("charlie", artist="Bea", bpm=90, key="F#m", duration=300, folder_id=3,
                  added_at=""),
        ]
        self.folders = {1: "/m/Beats", 2: "/m/Acapellas", 3: "/m/zz"}

    def order(self, key, ascending=True):
        return titles(ll.sort_tracks(self.tracks, key, ascending, self.folders))

    def test_title_without_caring_about_accents(self):
        self.assertEqual(self.order("title"), ["Álamo", "beta", "charlie", "delta"])
        self.assertEqual(self.order("title", False), ["delta", "charlie", "beta", "Álamo"])

    def test_tracks_without_the_value_go_last_in_both_directions(self):
        self.assertEqual(self.order("artist"), ["beta", "charlie", "delta", "Álamo"])
        self.assertEqual(self.order("artist", False), ["delta", "charlie", "beta", "Álamo"])
        self.assertEqual(self.order("added"), ["Álamo", "beta", "delta", "charlie"])
        self.assertEqual(self.order("added", False), ["delta", "beta", "Álamo", "charlie"])

    def test_bpm_as_a_number_with_ties_by_title(self):
        self.assertEqual(self.order("bpm"), ["beta", "charlie", "delta", "Álamo"])
        self.assertEqual(self.order("bpm", False), ["delta", "beta", "charlie", "Álamo"])   # empate: A-Z

    def test_key_follows_the_camelot_wheel(self):
        # F#m = 11A, C = 8B, Am = 8A: 8A, 8B, 11A
        self.assertEqual(self.order("key"), ["delta", "beta", "charlie", "Álamo"])
        self.assertEqual(self.order("key", False), ["charlie", "beta", "delta", "Álamo"])

    def test_an_unknown_key_counts_as_without_value(self):
        self.tracks[1]["key"] = "H#"
        self.assertEqual(self.order("key")[-1], "Álamo")

    def test_duration_genre_and_folder_name(self):
        self.assertEqual(self.order("duration"), ["beta", "delta", "charlie", "Álamo"])
        self.assertEqual(self.order("genre"), ["beta", "delta", "Álamo", "charlie"])
        self.assertEqual(self.order("folder"), ["delta", "Álamo", "beta", "charlie"])

    def test_every_sort_key_works(self):
        for key in ll.SORT_KEYS:
            with self.subTest(key=key):
                self.assertEqual(sorted(self.order(key)), sorted(titles(self.tracks)))


class BatchAndLayoutTests(unittest.TestCase):
    def test_batches_of_100(self):
        shown = list(range(250))
        self.assertEqual(ll.next_batch(shown, 0), list(range(100)))
        self.assertEqual(ll.next_batch(shown, 200), list(range(200, 250)))
        self.assertEqual(ll.next_batch(shown, 250), [])

    def test_layout_by_width(self):
        self.assertEqual(ll.layout_for(None), "wide")       # sin saber el ancho (al arrancar): como en PC
        self.assertEqual(ll.layout_for(0), "wide")
        self.assertEqual(ll.layout_for(360), "narrow")
        self.assertEqual(ll.layout_for(599), "narrow")
        self.assertEqual(ll.layout_for(600), "medium")
        self.assertEqual(ll.layout_for(899), "medium")
        self.assertEqual(ll.layout_for(1280), "wide")


class TimingTests(unittest.TestCase):
    """Miles de fichas inventadas: lo que tarda cada paso. Se anota en el backlog."""
    LIMIT = 2.0          # s; holgado: en un PC normal va muy por debajo (ver la salida)

    def measure(self, n):
        tracks = invented(n)
        results = {}
        start = time.perf_counter()
        index = ll.SearchIndex(tracks)
        results["índice"] = time.perf_counter() - start
        cases = {
            "sin filtros (título)": ll.Query(),
            "búsqueda «noche»": ll.Query(text="noche"),
            "búsqueda de 2 palabras": ll.Query(text="noche fria"),
            "carpeta + sin analizar": ll.Query(folders={2}, only_unanalyzed=True),
            "tipo": ll.Query(types={1}),
            "2 tipos + 1 etiqueta": ll.Query(types={2, ll.NO_TYPE}, tags={5}),
            "2 etiquetas + búsqueda": ll.Query(tags={5, 6}, text="noche"),
            "orden Camelot": ll.Query(sort="key"),
            "orden BPM, al revés": ll.Query(sort="bpm", ascending=False),
            "con no encontradas, por carpeta": ll.Query(show_missing=True, sort="folder"),
        }
        names = {1: "/m/a", 2: "/m/b", 3: "/m/c"}
        for name, query in cases.items():
            start = time.perf_counter()
            shown = ll.apply(tracks, query, index, names)
            ll.next_batch(shown, 0)
            results[name] = time.perf_counter() - start
        print(f"\n  {n} fichas: " + ", ".join(f"{k} {v * 1000:.0f} ms" for k, v in results.items()))
        for name, seconds in results.items():
            self.assertLess(seconds, self.LIMIT, f"{name} con {n} fichas tardó {seconds:.2f} s")
        return results

    def test_5000_tracks(self):
        self.measure(5000)

    def test_10000_tracks(self):
        self.measure(10000)

    def test_results_are_consistent_with_many_tracks(self):
        tracks = invented(5000)
        shown = ll.apply(tracks, ll.Query(text="noche", folders={1}), ll.SearchIndex(tracks))
        self.assertTrue(shown)
        for t in shown:
            self.assertEqual(t["folder_id"], 1)
            self.assertFalse(t["missing"])
            self.assertIn("noche", ll.normalize(" ".join((t["title"], t["artist"], t["album"], t["genre"],
                                                           t["file"]))))
        self.assertEqual(titles(shown), sorted(titles(shown), key=ll.normalize))

    def test_type_and_tag_filters_are_consistent_with_many_tracks(self):
        tracks = invented(5000)
        shown = ll.apply(tracks, ll.Query(types={2, ll.NO_TYPE}, tags={5, 6}), ll.SearchIndex(tracks))
        expected = [t for t in tracks if not t["missing"] and t["type"] in (2, None) and {5, 6} <= t["tags"]]
        self.assertTrue(shown)
        self.assertEqual(sorted(t["id"] for t in shown), sorted(t["id"] for t in expected))


# ---------------------------------------------------------------- la pantalla, con Flet simulado
class Theme(dict):
    def __missing__(self, key):
        return key


def walk(control):
    yield control
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        if isinstance(child, fake_flet.Ctl):
            yield from walk(child)


def texts(control):
    return [c.value for c in walk(control) if isinstance(getattr(c, "value", None), str)]


class ViewTests(unittest.TestCase):
    def make(self, tracks, width=1280, folders=None):
        self.played, self.reset = [], 0
        folders = folders if folders is not None else [
            {"id": 1, "path": "/m/Beats", "missing": False}, {"id": 2, "path": "D:\\Disco\\Directo", "missing": True}]

        def play_button(t):
            self.played.append(t["id"])
            return fake_flet.Ctl(kind="play", track=t)

        def on_reset():
            self.reset += 1

        view = lv.LibraryList(fake_flet.Ctl(), Theme(), threading.RLock(),
                              chips=lambda theme, t: [fake_flet.Ctl(kind="chip", label=t["bpm"])],
                              play_button=play_button, menu_items=lambda t: [], on_reset=on_reset, width=width)
        view.set_data(tracks, folders)
        view.render()
        return view

    def rows(self, view):
        return [c for c in view.list_view.controls if c.data not in ("more", "empty")]

    def test_the_first_batch_and_then_more_without_changing_the_list_in_place(self):
        view = self.make(invented(250, seed=3))
        total = len(view.shown)
        self.assertGreater(total, 200)
        self.assertEqual(len(self.rows(view)), 100)
        self.assertEqual(view.list_view.controls[-1].data, "more")
        before = view.list_view.controls
        self.assertTrue(view.load_more())
        self.assertIsNot(view.list_view.controls, before)          # una lista nueva (CLAUDE.md §5)
        self.assertEqual(len(before), 101)                         # y la anterior, sin tocar
        self.assertEqual(len(self.rows(view)), 200)
        view.load_more()
        self.assertEqual(len(self.rows(view)), total)
        self.assertNotEqual(view.list_view.controls[-1].data, "more")
        self.assertFalse(view.load_more())
        self.assertEqual([r.data for r in self.rows(view)], [t["id"] for t in view.shown])

    def test_scrolling_near_the_end_loads_the_next_batch(self):
        view = self.make(invented(250, seed=3))
        view._on_scroll(types.SimpleNamespace(pixels=100, max_scroll_extent=5000))
        self.assertEqual(len(self.rows(view)), 100)
        view._on_scroll(types.SimpleNamespace(pixels=4800, max_scroll_extent=5000))
        self.assertEqual(len(self.rows(view)), 200)
        view._on_scroll(types.SimpleNamespace(pixels=None, max_scroll_extent=None))   # un evento sin datos
        self.assertEqual(len(self.rows(view)), 200)

    def test_a_new_search_starts_again_from_the_first_batch(self):
        view = self.make(invented(400, seed=3))
        view.load_more()
        view.search_field.value = "noche"
        view._on_search()
        self.assertTrue(all("noche" in ll.normalize(t["title"] + t["file"] + t["genre"] + t["artist"] + t["album"])
                            for t in view.shown))
        self.assertEqual(len(self.rows(view)), min(100, len(view.shown)))
        self.assertEqual(view.count_text.value, f"{len(view.shown)} / {view.total()} pistas")

    def test_count_text_and_empty_library(self):
        view = self.make([])
        self.assertEqual(view.list_view.controls, [])
        self.assertEqual(view.count_text.value, "0 / 0 pistas")

    def test_nothing_matches_offers_to_clear_the_filters(self):
        view = self.make([track("A", folder_id=1)])
        view.toggle_folder(2, True)
        self.assertEqual(view.list_view.controls[0].data, "empty")
        self.assertIn("Ninguna pista coincide con la búsqueda y los filtros.", texts(view.list_view))
        self.assertEqual(view.filters_btn.text, "Filtros (1)")
        view.clear_filters()
        self.assertEqual(len(self.rows(view)), 1)
        self.assertEqual(view.filters_btn.text, "Filtros")

    def test_missing_tracks_have_no_play_button_and_are_not_playable(self):
        view = self.make([track("A"), track("B", missing=True)])
        self.assertEqual(view.count_text.value, "1 / 1 pistas")
        view.missing_sw.value = True
        view._on_missing()
        self.assertEqual(view.count_text.value, "2 / 2 pistas")
        self.assertEqual(self.played, ["A", "A"])                 # dos repintados; B nunca tiene botón
        self.assertIn("No encontrado", texts(view.list_view))
        self.assertEqual(titles(view.playable()), ["A"])

    def test_the_missing_switch_only_appears_when_there_are_missing_tracks(self):
        self.assertFalse(self.make([track("A")]).missing_sw.visible)
        view = self.make([track("A"), track("B", missing=True), track("C", missing=True)])
        self.assertTrue(view.missing_sw.visible)
        self.assertEqual(view.missing_sw.label, "Ver las que no se encuentran (2)")

    def test_one_checkbox_per_folder_with_its_name(self):
        view = self.make([track("A")])
        labels = [c.label for c in view.folder_boxes.controls]
        self.assertEqual(labels[0], "Beats")
        self.assertTrue(labels[1].startswith("Directo (no está"))

    def test_a_removed_folder_stops_filtering(self):
        view = self.make([track("A", folder_id=1), track("B", folder_id=2)])
        view.toggle_folder(2, True)
        self.assertEqual(titles(view.shown), ["B"])
        view.set_data([track("A", folder_id=1)], [{"id": 1, "path": "/m/Beats", "missing": False}])
        view.render()
        self.assertEqual(titles(view.shown), ["A"])
        self.assertEqual(view.query.folders, set())

    def test_clicking_a_column_sorts_and_clicking_again_reverses(self):
        view = self.make([track("A", bpm=90), track("B", bpm=140), track("C")])
        view.sort_by("bpm")
        self.assertEqual(titles(view.shown), ["A", "B", "C"])
        self.assertEqual(view.sort_dd.value, "bpm")
        view.sort_by("bpm")
        self.assertEqual(titles(view.shown), ["B", "A", "C"])      # sin BPM, al final también al revés
        self.assertEqual(view.order_btn.icon, "ARROW_DOWNWARD")
        view.sort_dd.value = "title"
        view._on_sort_dd()
        self.assertEqual((view.query.sort, view.query.ascending), ("title", True))
        view.sort_by("no_existe")
        self.assertEqual(view.query.sort, "title")

    def test_each_render_tells_laselecta_to_forget_the_old_play_buttons(self):
        view = self.make([track("A")])
        before = self.reset
        view.render()
        self.assertEqual(self.reset, before + 1)

    def test_on_a_pc_rows_have_columns_and_a_header(self):
        view = self.make([track("A", bpm=90, key="Am", duration=95, genre="trap", folder_id=1)])
        self.assertTrue(view.header.visible)
        self.assertTrue(view.panel.visible)
        row_texts = texts(self.rows(view)[0])
        for value in ("A", "90", "Am · 8A", "1:35", "trap", "Beats"):
            self.assertIn(value, row_texts)

    def test_medium_width_drops_genre_and_folder(self):
        view = self.make([track("A", genre="trap", folder_id=1)], width=700)
        row_texts = texts(self.rows(view)[0])
        self.assertNotIn("trap", row_texts)
        self.assertNotIn("Beats", row_texts)

    def test_on_a_phone_simple_rows_and_filters_behind_a_button(self):
        view = self.make([track("A", bpm=90)], width=360)
        self.assertFalse(view.header.visible)
        self.assertFalse(view.panel.visible)
        self.assertTrue(any(getattr(c, "kind", None) == "chip" for c in walk(self.rows(view)[0])))
        view._toggle_panel()
        self.assertTrue(view.panel.visible)
        view._toggle_panel()
        self.assertFalse(view.panel.visible)

    def test_changing_the_width_repaints_only_when_the_layout_changes(self):
        view = self.make([track("A")], width=1280)
        renders = self.reset
        self.assertFalse(view.set_width(1300))
        self.assertEqual(self.reset, renders)
        self.assertTrue(view.set_width(360))
        self.assertEqual((view.layout, self.reset), ("narrow", renders + 1))
        self.assertFalse(view.header.visible)

    def test_nothing_expands_inside_a_row_that_wraps(self):
        """Regla de maquetación (CLAUDE.md §5): a 360 px las filas que saltan de línea no llevan `expand`."""
        for width in (360, 700, 1280):
            view = self.make([track("A", bpm=90, key="Am", missing=False), track("B", missing=True)], width=width)
            view.missing_sw.value = True
            view._on_missing()
            for root in (view.top, view.header, view.list_view):
                for c in walk(root):
                    if isinstance(c, fake_flet.Ctl) and getattr(c, "wrap", None):
                        for child in c.controls:
                            self.assertFalse(getattr(child, "expand", None), f"expand en un Row(wrap) a {width}px")

    def test_the_toolbar_wraps_on_a_phone(self):
        view = self.make([track("A")], width=360)
        self.assertTrue(view.toolbar.wrap)
        self.assertLessEqual(view.search_field.width, 360 - 2 * 15)       # cabe con el margen de la pestaña


if __name__ == "__main__":
    unittest.main()
