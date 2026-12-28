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
from modules import catalog  # noqa: E402
from modules import library_labels  # noqa: E402
from modules import library_list as ll  # noqa: E402
from modules import library_view as lv  # noqa: E402
from unittest import mock  # noqa: E402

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
        self.assertEqual((ll.layout_for(900), ll.layout_for(1149)), ("large", "large"))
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


KINDS = [{"id": 1, "builtin": "beat", "name": "", "position": 0, "tracks": 0},
         {"id": 2, "builtin": "own_song", "name": "Mis temas", "position": 1, "tracks": 0},
         {"id": 5, "builtin": None, "name": "Acapellas", "position": 4, "tracks": 0}]
TAGS = [{"id": 10, "name": "directo", "tracks": 0}, {"id": 11, "name": "Calle", "tracks": 0}]


class ViewTests(unittest.TestCase):
    def make(self, tracks, width=1280, folders=None, kinds=None, tags=None):
        self.played, self.reset, self.bulk_calls = [], 0, []
        folders = folders if folders is not None else [
            {"id": 1, "path": "/m/Beats", "missing": False}, {"id": 2, "path": "D:\\Disco\\Directo", "missing": True}]

        def play_button(t):
            self.played.append(t["id"])
            return fake_flet.Ctl(kind="play", track=t)

        def on_reset():
            self.reset += 1

        view = lv.LibraryList(fake_flet.Ctl(), Theme(), threading.RLock(),
                              chips=lambda theme, t: [fake_flet.Ctl(kind="chip", label=t["bpm"])],
                              play_button=play_button, menu_items=lambda t: [], on_reset=on_reset, width=width,
                              bulk={k: (lambda ts, k=k: self.bulk_calls.append((k, titles(ts))))
                                    for k in ("type", "tags", "tracklist")})
        view.set_data(tracks, folders, KINDS if kinds is None else kinds, TAGS if tags is None else tags)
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
        self.assertFalse(view.panel.visible)      # los filtros, cerrados: abiertos dejaban una pista a la vista
        row_texts = texts(self.rows(view)[0])
        for value in ("A", "90", "Am · 8A", "1:35", "trap", "Beats"):
            self.assertIn(value, row_texts)

    def test_medium_width_drops_genre_and_folder(self):
        view = self.make([track("A", genre="trap", folder_id=1)], width=700)
        row_texts = texts(self.rows(view)[0])
        self.assertNotIn("trap", row_texts)
        self.assertNotIn("Beats", row_texts)

    def test_with_the_sidebar_the_title_keeps_its_room(self):
        """Una ventana de 1280 deja 1072 al módulo: sin etiquetas ni carpeta, para que el título se lea."""
        view = self.make([track("A", genre="trap", folder_id=1)], width=1072)
        row_texts = texts(self.rows(view)[0])
        self.assertIn("trap", row_texts)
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


    # ---- tarea 12: tipos y etiquetas
    def test_type_and_tags_columns_on_a_pc(self):
        view = self.make([track("A", type=1, tags={10, 11}), track("B", type=2), track("C")])
        rows = self.rows(view)
        self.assertIn("Beat", texts(rows[0]))                       # tipo inicial sin renombrar: traducido
        self.assertIn("Calle, directo", texts(rows[0]))
        self.assertIn("Mis temas", texts(rows[1]))
        self.assertIn("—", texts(rows[2]))
        buttons = [c.args[0] for c in walk(view.header) if c.args and isinstance(c.args[0], str)]
        self.assertIn("Tipo", buttons)                              # la columna Tipo ordena
        self.assertIn("Etiquetas", texts(view.header))              # la de etiquetas, no

    def test_medium_width_keeps_the_type_but_drops_the_tags(self):
        view = self.make([track("A", type=1, tags={10})], width=700)
        self.assertIn("Beat", texts(self.rows(view)[0]))
        self.assertNotIn("directo", texts(self.rows(view)[0]))

    def test_on_a_phone_type_and_tags_go_under_the_title(self):
        view = self.make([track("A", type=5, tags={10})], width=360)
        self.assertIn("Acapellas · directo", texts(self.rows(view)[0]))

    def test_filter_by_type_and_tags_from_the_panel(self):
        view = self.make([track("A", type=1, tags={10, 11}), track("B", type=2, tags={10}), track("C")])
        self.assertEqual([c.label for c in view.type_boxes.controls], ["Beat", "Mis temas", "Acapellas", "Sin tipo"])
        self.assertEqual([c.label for c in view.tag_boxes.controls], ["directo", "Calle"])
        view.type_boxes.controls[0].on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=True)))
        view.type_boxes.controls[1].on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=True)))
        self.assertEqual(titles(view.shown), ["A", "B"])
        view.toggle_tag(11, True)
        self.assertEqual(titles(view.shown), ["A"])
        self.assertEqual(view.filters_btn.text, "Filtros (2)")
        view.clear_filters()
        self.assertEqual(titles(view.shown), ["A", "B", "C"])
        self.assertEqual((view.query.types, view.query.tags), (set(), set()))
        view.toggle_type(ll.NO_TYPE, True)
        self.assertEqual(titles(view.shown), ["C"])

    def test_without_tags_the_tag_filter_is_hidden(self):
        view = self.make([track("A")], tags=[])
        self.assertFalse(view.filter_groups[1].visible)

    def test_filters_side_by_side_on_a_pc_and_stacked_on_a_phone(self):
        view = self.make([track("A")])
        self.assertEqual(type(view.filter_box.content).__name__, "Row")
        self.assertIn(view.type_boxes, view.filter_groups[0].controls)
        self.assertIn(view.folder_boxes, view.filter_groups[2].controls)
        self.assertTrue(all(g.expand for g in view.filter_groups))
        view.set_width(360)
        self.assertEqual(type(view.filter_box.content).__name__, "Column")
        self.assertFalse(any(g.expand for g in view.filter_groups))

    def test_sorting_by_type_uses_its_name_and_leaves_the_untyped_last(self):
        view = self.make([track("A", type=5), track("B"), track("C", type=1), track("D", type=2)])
        view.sort_by("type")
        self.assertEqual(titles(view.shown), ["A", "C", "D", "B"])       # Acapellas, Beat, Mis temas; sin tipo
        view.sort_by("type")
        self.assertEqual(titles(view.shown), ["D", "C", "A", "B"])       # al revés, y sin tipo sigue al final
        self.assertEqual(view.sort_dd.value, "type")

    def test_a_deleted_type_or_tag_stops_filtering(self):
        view = self.make([track("A", type=5, tags={10}), track("B")])
        view.toggle_type(5, True)
        view.toggle_type(ll.NO_TYPE, True)
        view.toggle_tag(10, True)
        view.set_data([track("A", tags={10}), track("B")], [], KINDS[:2], TAGS[1:])
        self.assertEqual((view.query.types, view.query.tags), ({ll.NO_TYPE}, set()))


    # ---- tarea 13: selección múltiple
    def check(self, view, title, on=True):
        row = next(r for r in self.rows(view) if r.data == title)
        box = row.content.controls[0].content
        box.value = on
        box.on_change(types.SimpleNamespace(control=box))

    def test_selection_survives_filters_and_counts_the_hidden_ones(self):
        """Hecho cuando (tarea 13): con filtros activos se ve cuántas hay seleccionadas, también las ocultas."""
        view = self.make([track("A", type=1), track("B", type=2), track("C", type=1), track("D")])
        self.assertFalse(view.selection_bar.visible)
        self.check(view, "A")
        self.check(view, "B")
        self.assertTrue(view.selection_bar.visible)
        self.assertEqual(view.selected_text.value, "2 seleccionadas")
        self.assertFalse(view.hidden_text.visible)
        view.toggle_type(1, True)                                  # B queda oculta, pero sigue seleccionada
        self.assertEqual(titles(view.shown), ["A", "C"])
        self.assertEqual(view.selected_text.value, "2 seleccionadas")
        self.assertEqual(view.hidden_text.value, "(1 oculta por la búsqueda o los filtros)")
        view.search_field.value = "zzz"
        view._on_search()
        self.assertEqual(view.hidden_text.value, "(2 ocultas por la búsqueda o los filtros)")
        view.run_bulk("tags")                                      # las acciones van a todas, también las ocultas
        self.assertEqual(self.bulk_calls, [("tags", ["A", "B"])])

    def test_rows_show_their_checkbox_ticked_after_a_repaint(self):
        view = self.make([track("A"), track("B")])
        self.check(view, "B")
        view.sort_by("title")
        boxes = {r.data: r.content.controls[0].content.value for r in self.rows(view)}
        self.assertEqual(boxes, {"A": False, "B": True})

    def test_select_the_visible_ones_and_clear(self):
        view = self.make([track("A", type=1), track("B", type=2), track("C", type=1),
                          track("D", type=1, missing=True)])
        view.toggle_type(1, True)
        view.select_visible()
        self.assertEqual(view.selected, {"A", "C"})                # la que no se encuentra no se selecciona
        view.clear_filters()
        self.assertEqual(view.selected_text.value, "2 seleccionadas")
        view.run_bulk("type")
        view.run_bulk("tracklist")
        self.assertEqual(self.bulk_calls, [("type", ["A", "C"]), ("tracklist", ["A", "C"])])
        view.clear_selection()
        self.assertFalse(view.selection_bar.visible)
        view.run_bulk("type")                                      # sin selección no se abre nada
        self.assertEqual(len(self.bulk_calls), 2)

    def test_select_visible_takes_the_whole_filter_not_only_the_loaded_batch(self):
        view = self.make(invented(250, seed=3))
        view.select_visible()
        self.assertEqual(len(view.selected), len(view.playable()))
        self.assertGreater(len(view.selected), 100)

    def test_missing_tracks_have_no_checkbox(self):
        view = self.make([track("A", missing=True)])
        view.missing_sw.value = True
        view._on_missing()
        self.assertIsNone(self.rows(view)[0].content.controls[0].content)

    def test_a_reload_keeps_the_selection_of_tracks_that_are_still_there(self):
        view = self.make([track("A"), track("B"), track("C")])
        for name in ("A", "B", "C"):
            self.check(view, name)
        view.set_data([track("A"), track("C", missing=True)], [], KINDS, TAGS)
        view.render()
        self.assertEqual(view.selected, {"A"})
        self.assertEqual(view.selected_text.value, "1 seleccionada")

# ---------------------------------------------------------------- los diálogos de tipos y etiquetas (catálogo real)
class FakePage(fake_flet.Ctl):
    def __init__(self):
        super().__init__(width=1280)
        self.opened, self.closed = [], []

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        self.closed.append(ctl)


class LabelDialogTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        music = tempfile.mkdtemp(dir=TMP)
        self.folder = catalog.add_folder(music)
        self.folder_id = self.folder["id"]
        rec = {"path": os.path.join(music, "uno.mp3"), "size": 1, "mtime_ns": 1, "fingerprint": None,
               "fp_version": 1, "title": "uno", "artist": "", "album": "", "genre": "", "bpm": None,
               "musical_key": "", "duration": 0.0}
        self.track_id = catalog.save_scanned(self.folder_id, new=[rec])["new_ids"][0]
        self.track = {"id": self.track_id, "title": "uno"}
        self.dialogs, self.confirms, self.snacks, self.changes = [], [], [], 0

        def form(page, theme, title, controls, ok_text, on_ok, **kw):
            self.dialogs.append((title, controls, on_ok))
            return title

        def confirm(page, theme, title, text, on_confirm, **kw):
            self.confirms.append((title, text, on_confirm))

        for name, fake in (("form_dialog", form), ("confirm_dialog", confirm),
                           ("snack", lambda page, msg: self.snacks.append(msg))):
            p = mock.patch.object(library_labels, name, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)
        self.page = FakePage()
        self.labels = library_labels.LabelDialogs(self.page, Theme(), on_changed=self.changed)

    def changed(self):
        self.changes += 1

    def radio_values(self, controls):
        return [r.value for r in controls[0].content.controls]

    def test_choosing_the_type_of_a_track(self):
        beat = catalog.builtin_type_id("beat")
        catalog.set_folder_type(self.folder_id, beat)
        self.labels.choose_type(self.track)
        title, controls, ok = self.dialogs[-1]
        self.assertEqual(title, "Tipo de «uno»")
        self.assertEqual(controls[0].content.controls[0].label, "El de su carpeta (Beat)")
        self.assertEqual(self.radio_values(controls), ["folder"] + [str(k["id"]) for k in catalog.types()] + ["none"])
        self.assertEqual(controls[0].value, "folder")
        song = catalog.builtin_type_id("own_song")
        controls[0].value = str(song)
        self.assertTrue(ok())
        self.assertEqual(catalog.get_track(self.track_id)["type"], song)
        self.assertEqual(self.changes, 1)
        self.labels.choose_type(self.track)                     # sin tipo a propósito y vuelta a la carpeta
        _t, controls, ok = self.dialogs[-1]
        self.assertEqual(controls[0].value, str(song))
        controls[0].value = "none"
        ok()
        self.assertIsNone(catalog.get_track(self.track_id)["type"])
        self.labels.choose_type(self.track)
        _t, controls, ok = self.dialogs[-1]
        self.assertEqual(controls[0].value, "none")
        controls[0].value = "folder"
        ok()
        self.assertEqual(catalog.get_track(self.track_id)["type"], beat)
        self.assertEqual(self.changes, 3)

    def test_choosing_tags_and_creating_one_on_the_way(self):
        calle = catalog.add_tag("calle")
        self.labels.choose_tags(self.track)
        title, controls, ok = self.dialogs[-1]
        column, empty, adder = controls
        self.assertEqual(title, "Etiquetas de «uno»")
        self.assertFalse(empty.visible)
        before = column.controls
        new_in, add_btn = adder.controls
        new_in.value = "  Directo "
        add_btn.on_click(None)
        self.assertIsNot(column.controls, before)                # otra lista, nunca `append`
        self.assertEqual([(c.label, c.value) for c in column.controls], [("calle", False), ("Directo", True)])
        column.controls[0].value = True
        self.assertTrue(ok())
        directo = catalog.add_tag("directo")
        self.assertEqual(catalog.track_tag_ids(), {self.track_id: {calle, directo}})
        self.labels.choose_tags(self.track)
        _t, controls, ok = self.dialogs[-1]
        controls[0].controls[0].value = False
        ok()
        self.assertEqual(catalog.track_tag_ids(), {self.track_id: {directo}})
        self.assertEqual(self.changes, 2)

    def test_an_empty_new_tag_is_refused_with_a_message(self):
        self.labels.choose_tags(self.track)
        _t, controls, _ok = self.dialogs[-1]
        self.assertTrue(controls[1].visible)                      # todavía no hay etiquetas
        controls[2].controls[1].on_click(None)
        self.assertEqual(self.snacks, ["Escribe un nombre."])
        self.assertEqual(catalog.tags(), [])

    def test_the_manage_dialog_lists_types_and_tags_and_protects_initial_types(self):
        catalog.add_type("Acapellas")
        catalog.add_tag("directo")
        dlg = self.labels.manage()
        title, controls, _ok = self.dialogs[-1]
        self.assertEqual(title, "Tipos y etiquetas")
        names = [c.value for row in controls for c in walk(row) if isinstance(getattr(c, "value", None), str)]
        for name in ("Beat", "Tema propio", "Música para pinchar", "Sample", "Acapellas", "directo"):
            self.assertIn(name, names)
        rows = [c for c in controls if isinstance(c, fake_flet.Ctl) and len(c.controls) == 3]
        deletes = [r.controls[2] for r in rows]
        self.assertEqual([d.disabled for d in deletes], [True, True, True, True, False, False])
        self.assertIsNone(deletes[0].on_click)
        rows[0].controls[1].on_click(None)                        # renombrar «Beat»
        self.assertEqual(self.page.closed, [dlg])                 # primero se cierra este diálogo
        title, controls, ok = self.dialogs[-1]
        self.assertEqual(title, "Renombrar «Beat»")
        self.assertIn("Déjalo vacío para que vuelva a llamarse «Beat».", [c.value for c in controls[1:]])
        controls[0].value = "Instrumentales"
        self.assertTrue(ok())
        self.assertEqual(catalog.types()[0]["name"], "Instrumentales")
        self.assertEqual(self.dialogs[-1][0], "Tipos y etiquetas")  # y se vuelve a la lista

    def test_a_duplicate_name_keeps_the_dialog_open(self):
        catalog.add_type("Acapellas")
        self.labels.new_type()
        _t, controls, ok = self.dialogs[-1]
        controls[0].value = "ACAPELLAS"
        self.assertFalse(ok())
        self.assertEqual(self.snacks, ["Ya hay uno con ese nombre."])

    def test_deleting_a_type_in_use_says_what_happens(self):
        own = catalog.add_type("Acapellas")
        catalog.set_folder_type(self.folder_id, own)
        kind = next(k for k in catalog.types() if k["id"] == own)
        self.labels.delete_type(kind)
        title, text, yes = self.confirms[-1]
        self.assertEqual(title, "Borrar el tipo «Acapellas»")
        self.assertIn("Fichas con este tipo: 1. Carpetas que lo tienen por defecto: 1.", text)
        yes()
        self.assertNotIn(own, [k["id"] for k in catalog.types()])
        self.assertIsNone(catalog.get_track(self.track_id)["type"])
        self.assertEqual(self.changes, 1)

    def test_deleting_a_tag_takes_it_off_its_tracks(self):
        tag = catalog.add_tag("directo")
        catalog.tag_tracks([self.track_id], tag)
        self.labels.delete_tag(catalog.tags()[0])
        _title, text, yes = self.confirms[-1]
        self.assertEqual(text, "Se quitará de la ficha que la tiene.")
        yes()
        self.assertEqual((catalog.tags(), catalog.track_tag_ids()), ([], {}))

    def test_the_default_type_of_a_folder(self):
        dd = self.labels.folder_type_dropdown(catalog.folders()[0], catalog.types())
        self.assertEqual(dd.value, "none")
        self.assertEqual([o.text for o in dd.options][:2], ["Ninguno", "Beat"])
        beat = catalog.builtin_type_id("beat")
        dd.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=str(beat))))
        self.assertEqual(catalog.get_track(self.track_id)["type"], beat)
        dd.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value="none")))
        self.assertIsNone(catalog.get_track(self.track_id)["type"])
        self.assertEqual(self.changes, 2)

    def add_tracks(self, *names):
        music = os.path.dirname(catalog.get_track(self.track_id)["path"])
        recs = [{"path": os.path.join(music, f"{n}.mp3"), "size": 1, "mtime_ns": 1, "fingerprint": None,
                 "fp_version": 1, "title": n, "artist": "", "album": "", "genre": "", "bpm": None,
                 "musical_key": "", "duration": 0.0} for n in names]
        ids = catalog.save_scanned(self.folder_id, new=recs)["new_ids"]
        return [self.track] + [{"id": i, "title": n} for i, n in zip(ids, names)]

    def test_the_type_of_several_tracks_at_once(self):
        tracks = self.add_tracks("dos", "tres")
        song = catalog.builtin_type_id("own_song")
        catalog.set_tracks_type([tracks[1]["id"]], song)
        self.labels.choose_type(tracks)
        title, controls, ok = self.dialogs[-1]
        self.assertEqual(title, "Tipo de 3 fichas")
        self.assertIsNone(controls[0].value)                      # no todas tienen lo mismo: nada marcado
        self.assertEqual(controls[0].content.controls[0].label, "El de su carpeta (ninguno)")
        self.assertTrue(ok())                                     # sin elegir nada no cambia nada
        self.assertEqual(self.changes, 0)
        beat = catalog.builtin_type_id("beat")
        self.labels.choose_type(tracks)
        _t, controls, ok = self.dialogs[-1]
        controls[0].value = str(beat)
        ok()
        self.assertEqual([catalog.get_track(t["id"])["type"] for t in tracks], [beat] * 3)

    def test_tags_of_several_tracks_only_change_what_is_touched(self):
        tracks = self.add_tracks("dos")
        both, one, none_ = catalog.add_tag("a"), catalog.add_tag("b"), catalog.add_tag("c")
        catalog.tag_tracks([t["id"] for t in tracks], both)
        catalog.tag_tracks([tracks[0]["id"]], one)
        self.labels.choose_tags(tracks)
        title, controls, ok = self.dialogs[-1]
        self.assertEqual(title, "Etiquetas de 2 fichas")
        boxes = {c.label: c for c in controls[0].controls}
        self.assertEqual({k: (b.value, b.tristate) for k, b in boxes.items()},
                         {"a": (True, False), "b": (None, True), "c": (False, False)})
        boxes["c"].value = True                                   # «b» se queda a medias: no se toca
        ok()
        self.assertEqual(catalog.track_tag_ids(), {tracks[0]["id"]: {both, one, none_},
                                                   tracks[1]["id"]: {both, none_}})
        self.labels.choose_tags(tracks)
        _t, controls, ok = self.dialogs[-1]
        boxes = {c.label: c for c in controls[0].controls}
        boxes["b"].value = False                                  # ahora sí: se quita a las dos
        boxes["a"].value = False
        ok()
        self.assertEqual(catalog.track_tag_ids(), {tracks[0]["id"]: {none_}, tracks[1]["id"]: {none_}})

    def test_a_catalog_from_a_newer_app_is_not_changed(self):
        with mock.patch.object(catalog, "is_read_only", return_value=True):
            self.labels.choose_type(self.track)
            _t, controls, ok = self.dialogs[-1]
            controls[0].value = "none"
            self.assertFalse(ok())
        self.assertEqual(self.snacks, ["El catálogo es de una versión más nueva de la app: no se puede cambiar."])
        self.assertEqual(self.changes, 0)


if __name__ == "__main__":
    unittest.main()
