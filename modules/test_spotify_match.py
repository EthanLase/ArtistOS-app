"""Pruebas de spotify_match: ficha de Spotify y puntuación de candidatos. Sin red ni Flet."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(tempfile.mkdtemp(), "store")

from modules import spotify_match as sm  # noqa: E402

TID = "4cOdK2wGLETKBW3PvgPWqT"
PAGE = f"""<html><head>
<meta property="og:title" content="Never Gonna Give You Up"/>
<meta property="og:description" content="Rick Astley · Whenever You Need Somebody · Song · 1987"/>
<meta name="music:duration" content="214"/>
<meta name="music:musician_description" content="Rick Astley"/>
</head></html>"""
INFO = {"title": "Never Gonna Give You Up", "artist": "Rick Astley", "album": "", "duration": 214}


def entry(vid, title, duration, channel="Algún canal"):
    return {"id": vid, "title": title, "duration": duration, "channel": channel}


class TrackIdTests(unittest.TestCase):
    def test_accepts_links_and_uris(self):
        for u in (f"https://open.spotify.com/track/{TID}", f"https://open.spotify.com/track/{TID}?si=abc",
                  f"https://open.spotify.com/intl-es/track/{TID}", f"spotify:track:{TID}"):
            self.assertEqual(sm.track_id(u), TID, u)

    def test_rejects_other_links(self):
        for u in ("https://open.spotify.com/album/5Z9iiGl2FcIfa3BMiv6OIw", "https://youtu.be/dQw4w9WgXcQ", "",
                  None, "https://open.spotify.com/track/corto"):
            self.assertIsNone(sm.track_id(u), u)


class ParseTests(unittest.TestCase):
    def test_reads_title_artist_album_and_duration(self):
        info = sm.parse_track_page(PAGE)
        self.assertEqual(info["title"], "Never Gonna Give You Up")
        self.assertEqual(info["artist"], "Rick Astley")
        self.assertEqual(info["album"], "Whenever You Need Somebody")
        self.assertEqual(info["duration"], 214)

    def test_meta_attribute_order_and_entities(self):
        page = '<meta content="Tom &amp; Jerry" property="og:title"><meta content="Los Chikos · Disco · Song" name="og:description">'
        info = sm.parse_track_page(page)
        self.assertEqual(info["title"], "Tom & Jerry")
        self.assertEqual(info["artist"], "Los Chikos")   # sin music:musician_description, sale de la descripción
        self.assertIsNone(info["duration"])

    def test_page_without_title_is_none(self):
        self.assertIsNone(sm.parse_track_page("<html></html>"))


class RankTests(unittest.TestCase):
    def test_exact_version_wins_and_is_recommended(self):
        r = sm.rank_candidates(INFO, [
            entry("live", "Rick Astley - Never Gonna Give You Up (Live)", 214),
            entry("cover", "Never Gonna Give You Up (cover)", 190, "Otro"),
            entry("ok", "Rick Astley - Never Gonna Give You Up", 213, "Rick Astley"),
            entry("topic", "Never Gonna Give You Up", 214, "Rick Astley - Topic"),
        ])
        self.assertEqual(r[0]["entry"]["id"], "topic")
        self.assertTrue(r[0]["best"])
        self.assertEqual(r[1]["entry"]["id"], "ok")
        self.assertFalse(r[1]["best"])                      # solo el primero se recomienda
        self.assertLess(r[-1]["score"], r[0]["score"])

    def test_live_and_remix_are_penalised_unless_the_song_is_that(self):
        live = sm.score_candidate(INFO, entry("a", "Rick Astley - Never Gonna Give You Up (Live)", 214))
        studio = sm.score_candidate(INFO, entry("b", "Rick Astley - Never Gonna Give You Up", 214))
        self.assertLess(live["score"], studio["score"])
        remix_info = dict(INFO, title="Never Gonna Give You Up (Remix)")
        c = sm.score_candidate(remix_info, entry("c", "Never Gonna Give You Up (Remix) Rick Astley", 214))
        self.assertNotIn("parece «remix»", c["reasons"])

    def test_artist_channel_beats_fan_upload_with_same_title(self):
        r = sm.rank_candidates(INFO, [
            entry("fan", "Rick Astley - Never Gonna Give You Up", 214, "Amazing Lyrics"),
            entry("oficial", "Rick Astley - Never Gonna Give You Up", 214, "Rick Astley")])
        self.assertEqual([c["entry"]["id"] for c in r], ["oficial", "fan"])

    def test_version_words_must_be_whole_words(self):
        info = {"title": "Alive", "artist": "Pearl Jam", "duration": 341}
        c = sm.score_candidate(info, entry("a", "Pearl Jam - Alive", 341))
        self.assertEqual([r for r in c["reasons"] if r.startswith("parece")], [])
        d = sm.score_candidate(dict(info, title="Black"), entry("b", "Pearl Jam - Black alive", 341))
        self.assertEqual([r for r in d["reasons"] if r.startswith("parece")], [])
        e = sm.score_candidate(dict(info, title="Black"), entry("c", "Pearl Jam - Black (Live)", 341))
        self.assertIn("parece «live»", e["reasons"])

    def test_nothing_recommended_when_duration_does_not_match(self):
        r = sm.rank_candidates(INFO, [entry("x", "Rick Astley - Never Gonna Give You Up", 300)])
        self.assertFalse(r[0]["best"])
        self.assertEqual(r[0]["delta"], 86)

    def test_missing_duration_never_recommends(self):
        r = sm.rank_candidates(dict(INFO, duration=None), [entry("x", "Rick Astley - Never Gonna Give You Up", 214)])
        self.assertIsNone(r[0]["delta"])
        self.assertFalse(r[0]["best"])

    def test_dedupes_limits_and_ignores_entries_without_id(self):
        entries = [entry(f"v{i}", "Never Gonna Give You Up", 214) for i in range(9)]
        entries += [entry("v0", "repetido", 214), {"title": "sin id", "duration": 214}]
        r = sm.rank_candidates(INFO, entries)
        self.assertEqual(len(r), sm.SHOWN)
        self.assertEqual(len({c["entry"]["id"] for c in r}), sm.SHOWN)

    def test_accents_and_punctuation_do_not_break_matching(self):
        info = {"title": "Canción: Nº 1!", "artist": "Niño", "duration": 100}
        c = sm.score_candidate(info, entry("a", "NIÑO - cancion no 1", 100))
        self.assertTrue(c["good"])

    def test_watch_url(self):
        self.assertEqual(sm.watch_url({"id": "abc"}), "https://www.youtube.com/watch?v=abc")


class FindTests(unittest.TestCase):
    def test_find_candidates_with_injected_network(self):
        calls = []
        info, ranked = sm.find_candidates(
            f"https://open.spotify.com/track/{TID}",
            fetch=lambda u: INFO,
            search=lambda i: calls.append(i) or [entry("a", "Never Gonna Give You Up", 214, "Rick Astley - Topic")])
        self.assertEqual(info, INFO)
        self.assertTrue(ranked[0]["best"])
        self.assertEqual(calls, [INFO])

    def test_non_track_link_fails_before_any_network(self):
        def boom(*a):
            raise AssertionError("no debe haber red")
        with self.assertRaises(ValueError):
            sm.find_candidates("https://open.spotify.com/album/5Z9iiGl2FcIfa3BMiv6OIw", fetch=boom, search=boom)

    def test_network_errors_become_readable_messages(self):
        def down(*a):
            raise OSError("sin conexión")
        with self.assertRaises(ValueError) as cm:
            sm.find_candidates(f"spotify:track:{TID}", fetch=down)
        self.assertIn("sin conexión", str(cm.exception))
        with self.assertRaises(ValueError):
            sm.find_candidates(f"spotify:track:{TID}", fetch=lambda u: INFO, search=down)
        with self.assertRaises(ValueError):
            sm.find_candidates(f"spotify:track:{TID}", fetch=lambda u: None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
