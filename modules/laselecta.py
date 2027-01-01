"""
ArtistOS - LaSelecta (Beats & Descargas & Gig Sync)

Pestañas:
  1. Biblioteca  - búsqueda, orden (incl. rueda Camelot), análisis BPM/tonalidad, editor de género.
  2. Géneros     - la música por géneros, clasificar la que no tiene y ordenar las carpetas (modules/genre_view.py).
  3. Tracklist   - listas reutilizables, reproducibles y exportables (M3U8, CSV, Serato .crate).
  4. Gig Sync    - Sincronización inteligente de directos con discos externos o portátiles basada en Tracklists.
  5. Descargas   - YouTube / SoundCloud / Spotify (yt-dlp). Está en modules/downloads.py.
                   Va la última para que quitarla (ADR 0019) no mueva las demás.

El reproductor (con cola, anterior/siguiente) es común a las pestañas.
Escritorio: todo disponible. Android: biblioteca, reproductor, tracklists y sincronización.
"""
import datetime
import os
import sqlite3
import sys
import threading
import time
import subprocess
import importlib.util
import flet as ft
from modules import catalog
from modules import data_store as ds
from modules import downloads
from modules import genre_view
from modules import gig_sync
from modules import legacy_import
from modules import library_labels
from modules import library_samples
from modules import library_sheet
from modules import library_list
from modules import library_view
from modules import library_scan
from modules import m3u_review
from modules import relocate
from modules import serato
from modules import serato_ui
from modules import tracklists as tl
from modules import applog
from modules import i18n
from modules import media_access
from modules import organize
from modules.player import get_player
from modules.musickeys import camelot, detect_key  # noqa: F401
from modules.library_list import filter_tracks, sort_tracks  # noqa: F401  (las usan Tracklist y las pruebas)
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    PAGE_PAD, is_desktop, open_with_system, register_cleanup, snack, fmt_time, badge, content_width,
    btn, field, build_appbar, form_dialog, confirm_dialog,
)

_log = applog.get_logger("laselecta")


def catalog_error_text(error):
    """El texto en pantalla de un catalog.CatalogFileError."""
    texts = {
        "unreadable": lambda: i18n.t("catalog.error_unreadable"),
        "damaged": lambda: i18n.t("catalog.error_damaged"),
        "not_catalog": lambda: i18n.t("catalog.error_not_catalog"),
        "newer": lambda: i18n.t("catalog.error_newer"),
        "migration_failed": lambda: i18n.t("catalog.error_migration_failed"),
        "read_only": lambda: i18n.t("catalog.error_read_only"),
        "same_file": lambda: i18n.t("catalog.error_same_file"),
    }
    return texts.get(error.reason, texts["unreadable"])()

try:
    import mutagen
    from mutagen.id3 import ID3
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".webm")
DEFAULT_GENRES = [
    "Afrotrap", "Hip Hop", "Rap", "Reggaeton", "Trap", "Drill", "Tech House", "Techno", "House",
    "Moombahton", "Dancehall", "R&B", "Pop", "Rock", "Electro", "Latin", "Afrobeats", "Remix",
]
EXPORT_FORMATS = {
    "m3u8": ("M3U8 (Rekordbox, VirtualDJ, Mixxx, Traktor...)", "m3u8",
             "Lista universal con rutas absolutas. Rekordbox: Archivo > Importar playlist."),
    "serato": ("Serato DJ (.crate)", "crate", i18n.t("serato.export_note")),
    "csv": ("CSV (Excel y otros)", "csv",
            "Incluye título, artista, BPM, tonalidad, Camelot, duración, género y ruta."),
}

_PATH_DONE = False


def analyze_file(path, duration_hint=0.0):
    import numpy as np
    import librosa
    offset = max(0.0, duration_hint / 2 - 30) if duration_hint else 0.0
    y, sr = librosa.load(path, sr=22050, mono=True, offset=offset, duration=60)
    tempo, _beats = librosa.beat.beat_track(y=y, sr=sr)
    bpm = int(round(float(np.atleast_1d(tempo)[0])))
    chroma = librosa.feature.chroma_stft(y=y, sr=sr)
    return bpm, detect_key(chroma.mean(axis=1))


def get_cfg(desktop):
    data = ds.get_data()
    cfg = data.setdefault("laselecta", {})
    if desktop:
        default_out = os.path.join(os.path.expanduser("~"), "Music", "ArtistOS", "LaSelecta")
    else:
        default_out = os.path.join(ds.BASE_DIR, "LaSelecta")
    cfg.setdefault("output_dir", default_out)
    cfg.setdefault("library_dir", cfg["output_dir"])
    cfg.setdefault("sync_dest_dir", "")  # Destino para Gig Sync (USB / Disco Externo)
    cfg.setdefault("sync_lists", False)  # Gig Sync: dejar también las listas (ADR 0022)
    cfg.setdefault("quality", "320")
    cfg.setdefault("custom_genres", [])
    # «analysis» y «playlists» ya no se crean: desde la tarea 10 viven en el catálogo (el JSON no se toca)
    cfg.setdefault("active_playlist", None)
    return cfg


def inject_tool_paths():
    global _PATH_DONE
    if _PATH_DONE:
        return
    extra = [d for d in (ds.APP_DIR, os.path.join(ds.APP_DIR, "bin"), ds.BASE_DIR) if os.path.isdir(d)]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(extra)) + os.pathsep + os.environ.get("PATH", "")
    _PATH_DONE = True


def _cache_key(path):
    return ds.to_stored_path(path)


def read_track_info(path, cfg=None):
    fname = os.path.basename(path)
    stem = os.path.splitext(fname)[0]
    artist, title = "", stem
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        artist, title = a.strip(), t.strip()
    info = {"path": path, "file": fname, "title": title, "artist": artist, "album": "",
            "genre": "", "duration": 0.0, "bpm": "", "key": ""}

    if HAVE_MUTAGEN:
        try:
            audio = mutagen.File(path, easy=True)
            if audio is not None:
                def first(k):
                    try:
                        v = audio.get(k)
                    except Exception:
                        _log.debug("No se pudo leer una etiqueta de %s", path, exc_info=True)
                        return ""
                    return str(v[0]).strip() if v else ""

                info["title"] = first("title") or info["title"]
                info["artist"] = first("artist") or info["artist"]
                info["album"] = first("album") or info["album"]
                info["genre"] = first("genre")
                try:
                    info["duration"] = float(audio.info.length)
                except Exception:
                    _log.debug("No se pudo leer la duración de %s", path, exc_info=True)
        except Exception:
            _log.debug("mutagen no pudo abrir %s", path, exc_info=True)
        if path.lower().endswith(".mp3"):
            try:
                tags = ID3(path)
                if "TBPM" in tags:
                    info["bpm"] = str(tags["TBPM"]).split(".")[0].strip()
                if "TKEY" in tags:
                    info["key"] = str(tags["TKEY"]).strip()
            except Exception:
                _log.debug("No se pudieron leer las etiquetas ID3 de %s", path, exc_info=True)

    if cfg:
        cached = cfg.get("analysis", {}).get(_cache_key(path), {})
        info["bpm"] = info["bpm"] or str(cached.get("bpm", ""))
        info["key"] = info["key"] or cached.get("key", "")
        if not info["duration"]:
            info["duration"] = float(cached.get("duration") or 0.0)
    if not str(info["bpm"]).isdigit():
        info["bpm"] = ""
    # El nombre o las etiquetas del archivo también pueden traer la palabra antigua.
    info["artist"], info["album"] = tl.clean_meta(info["artist"]), tl.clean_meta(info["album"])
    return info


def track_from_catalog(rec):
    """Una ficha del catálogo con los campos que usan la biblioteca, las tracklists y el reproductor."""
    return {"id": rec["id"], "path": rec["path"], "file": os.path.basename(rec["path"]),
            "title": rec["title"] or os.path.splitext(os.path.basename(rec["path"]))[0],
            "artist": tl.clean_meta(rec["artist"]), "album": tl.clean_meta(rec["album"]), "genre": rec["genre"],
            "duration": float(rec["duration"] or 0.0), "bpm": str(rec["bpm"] or ""), "key": rec["musical_key"],
            "folder_id": rec["folder_id"], "added_at": rec["added_at"], "missing": bool(rec["missing"]),
            "type": rec.get("type"), "tags": set()}


def prepare_catalog(cfg):
    """La primera vez que se abre LaSelecta con el catálogo (tarea 10): añade la carpeta de la biblioteca de
    antes y trae del JSON las tracklists y el análisis, una sola vez. Devuelve el resumen o None.

    No escanea (eso va en un hilo). Si el catálogo no se puede escribir, lo anota y sigue.
    """
    try:
        if catalog.legacy_import_done() is not None:
            return None
        folder = cfg.get("library_dir") or ""
        if folder and os.path.isdir(folder) and not catalog.folders():
            try:
                catalog.add_folder(folder)
            except catalog.FolderError as ex:
                _log.info("No se añadió la carpeta de la biblioteca %s al catálogo: %s", folder, ex.reason)
        return legacy_import.run(cfg)
    except Exception:
        _log.warning("No se pudieron pasar los datos de LaSelecta al catálogo", exc_info=True)
        return None


def in_catalog(folder):
    """True si `folder` es una carpeta del catálogo o está dentro de una."""
    if not folder:
        return False
    key = catalog.path_key(folder)
    return any(catalog.path_key(f["path"]) == key for f in catalog.folders()) \
        or catalog.folder_for(os.path.join(folder, "_")) is not None


def artist_label(artist):
    """El artista tal como se enseña: si no se conoce, el texto traducido (nunca se guarda)."""
    return artist or i18n.t("common.unknown_artist")


def probe_duration(path):
    """Duración en segundos (mutagen y, si falla, librosa). 0.0 si no se puede leer."""
    if HAVE_MUTAGEN:
        try:
            audio = mutagen.File(path)
            if audio is not None and audio.info.length:
                return float(audio.info.length)
        except Exception:
            _log.debug("mutagen no pudo medir la duración de %s", path, exc_info=True)
    try:
        import librosa
        return float(librosa.get_duration(path=path))
    except Exception:
        _log.debug("librosa no pudo medir la duración de %s", path, exc_info=True)
        return 0.0


def write_analysis(track, bpm, key, duration=None):
    """Guarda el análisis **solo en la ficha del catálogo** (tarea 14, ADR 0013): al archivo llega únicamente con
    «Escribir en los archivos» (`modules/tag_writer.py`)."""
    catalog.set_analysis(track["id"], int(bpm), key, round(float(duration), 2) if duration else None)


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def track_chips(theme, t):
    """BPM, tonalidad, duración y género de una pista, en una sola línea (en una lista: vacía si no hay nada)."""
    key, cam = t.get("key") or "", camelot(t.get("key", ""))
    parts = [f"{t['bpm']} BPM" if t.get("bpm") else "", f"{key} · {cam}" if key and cam else key,
             fmt_time(t["duration"]) if t.get("duration") else "", t.get("genre") or ""]
    text = " · ".join(p for p in parts if p)
    return [ft.Text(text, size=12, color=theme["text_secondary"], max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS)] if text else []


# Posición de cada pestaña. Se abre en la primera.
TAB_LIBRARY, TAB_GENRES, TAB_TRACKLIST, TAB_GIG, TAB_DOWNLOADS = range(5)


def build_laselecta_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("LaSelecta")
    desktop = is_desktop(page)
    # Elegir carpeta: en escritorio y en Android (con permiso de audio, ADR 0015). En otras plataformas, no.
    can_pick = desktop or media_access.is_android(page)
    cfg = get_cfg(desktop)
    inject_tool_paths()
    prepare_catalog(cfg)
    try:
        organize.recover()           # si la app se cerró mientras ordenaba las carpetas
    except Exception:
        _log.warning("No se pudo revisar si quedó algo a medio ordenar", exc_info=True)
    moves_seen = {"n": organize.changes()}
    # Las tracklists viven en el catálogo; la pantalla trabaja con el formato de siempre y las guarda enteras.
    try:
        lists = tl.catalog_load()
    except Exception:
        _log.warning("No se pudieron leer las tracklists del catálogo", exc_info=True)
        lists = {"playlists": []}

    state = {"alive": True, "scanned": False, "analyzing": False, "analysis_cancel": False,
             "scan_cancel": threading.Event(), "scanning": False, "rescan": False}
    lib = {"tracks": []}          # las fichas que están (las no encontradas solo las ve la lista)
    player = get_player(page)
    lib_buttons, pl_buttons = {}, {}
    pick = {"mode": "library"}
    export_ctx = {}

    # Flet atiende cada evento en un hilo distinto. Una lista que está en pantalla no se cambia en el sitio:
    # se prepara otra y se sustituye (si no, Flet 0.25.0 puede dar por enviadas filas que no lo están y esa
    # lista deja de actualizarse). El cerrojo evita además que dos repintados se mezclen.
    lists_lock = threading.RLock()
    lists_store_lock = threading.Lock()      # guardar y releer las tracklists, de uno en uno

    def one_at_a_time(fn):
        def run(*args):
            with lists_lock:
                return fn(*args)
        return run

    have_librosa = importlib.util.find_spec("librosa") is not None

    # ============================================================ DESCARGAS (en modules/downloads.py)
    def after_download(folder):
        if state["alive"] and in_catalog(folder):
            scan_library(again=True)

    def pick_download_folder(title, on_chosen):
        pick.update(mode="download_output", on_chosen=on_chosen)
        file_picker.get_directory_path(dialog_title=title)

    downloader = downloads.DownloadsTab(page, theme, cfg, on_downloaded=after_download,
                                        pick_folder=pick_download_folder if desktop else None)

    # ============================================================ SELECTOR DE CARPETAS
    def on_picker_result(e: ft.FilePickerResultEvent):
        if pick["mode"] == "relocate":              # elegir un archivo devuelve `files`, no `path`
            if e.files:
                relocator.picked(e.files[0].path)
            return
        if pick["mode"] == "catalog_import":
            if e.files:
                catalog_import_picked(e.files[0].path)
            return
        if pick["mode"] == "m3u":                   # importar una lista M3U o M3U8 (tarea 20)
            if e.files and e.files[0].path:
                m3u_picked(e.files[0].path)
            return
        if pick["mode"] == "license_file":          # el justificante de la ficha (tarea 16)
            if e.files and e.files[0].path:
                pick["on_chosen"](e.files[0].path)
            return
        if not e.path:
            return
        if pick["mode"] == "relocate_folder":
            relocator.add_folder(e.path)
        elif pick["mode"] == "export":
            ext = export_ctx["ext"]
            dest = e.path if e.path.lower().endswith("." + ext) else f"{e.path}.{ext}"
            do_export(export_ctx["fmt"], dest, export_ctx["tracks"])
        elif pick["mode"] == "catalog_export":
            catalog_export_to(e.path)
        elif pick["mode"] == "download_output":
            pick["on_chosen"](e.path)
        elif pick["mode"] == "sync_dest":
            cfg["sync_dest_dir"] = e.path
            ds.save_data()
            gig.show_destination()
        else:
            add_library_folder(e.path)

    file_picker.on_result = on_picker_result

    def pick_library(e):
        pick["mode"] = "library"
        allowed = media_access.check(page, ask=True)    # en Android pide el permiso; fuera, no hace nada
        show_access(allowed)
        if allowed == media_access.NONE:
            snack(page, i18n.t("library.no_permission_snack"))
            return
        file_picker.get_directory_path(dialog_title=i18n.t("library.add_folder_title"))

    def pick_sync_dest(e):
        pick["mode"] = "sync_dest"
        file_picker.get_directory_path(dialog_title="Destino de directo (USB / Disco Externo)")

    def pick_license_file(on_chosen):
        pick.update(mode="license_file", on_chosen=on_chosen)
        file_picker.pick_files(dialog_title=i18n.t("library.license_file_pick"), file_type=ft.FilePickerFileType.ANY,
                               allow_multiple=False)

    def pick_original(folder):
        pick["mode"] = "relocate"
        # Lista propia: el filtro «audio» del sistema puede no incluir todos los formatos de la biblioteca.
        file_picker.pick_files(dialog_title=i18n.t("relocate.picker_title"), initial_directory=folder or None,
                               file_type=ft.FilePickerFileType.CUSTOM,
                               allowed_extensions=[ext.lstrip(".") for ext in AUDIO_EXTS])

    # ============================================================ CATÁLOGO: EXPORTAR E IMPORTAR (tarea 7)
    def pick_catalog_export(e):
        # En Android, FilePicker.save_file de Flet 0.25 no puede escribir (como en el Hub): solo en escritorio
        pick["mode"] = "catalog_export"
        file_picker.save_file(dialog_title=i18n.t("catalog.export_title"),
                              file_name=f"artistos-catalogo-{datetime.date.today():%Y-%m-%d}.{catalog.EXPORT_EXT}",
                              allowed_extensions=[catalog.EXPORT_EXT])

    def catalog_export_to(dest):
        try:
            written = catalog.export_to(dest)
        except catalog.CatalogFileError as ex:
            snack(page, catalog_error_text(ex))
            return
        except (OSError, sqlite3.Error) as ex:
            _log.warning("No se pudo exportar el catálogo a %s", dest, exc_info=True)
            snack(page, i18n.t("catalog.export_failed", error=ex))
            return
        snack(page, i18n.t("catalog.exported", path=written))

    def pick_catalog_import(e):
        pick["mode"] = "catalog_import"
        file_picker.pick_files(dialog_title=i18n.t("catalog.import_title"), file_type=ft.FilePickerFileType.ANY,
                               allow_multiple=False)

    def catalog_import_picked(src):
        if not src:
            snack(page, i18n.t("catalog.error_unreadable"))
            return
        try:
            catalog.check_file(src)               # antes de preguntar: un archivo que no sirve ni se ofrece
        except catalog.CatalogFileError as ex:
            snack(page, catalog_error_text(ex))
            return
        except (OSError, sqlite3.Error) as ex:
            _log.warning("No se pudo comprobar el catálogo %s", src, exc_info=True)
            snack(page, i18n.t("catalog.import_failed", error=ex))
            return
        confirm_dialog(page, theme, i18n.t("catalog.confirm_title"),
                       i18n.t("catalog.confirm_text", name=os.path.basename(src)),
                       lambda: catalog_import_apply(src), ok_text=i18n.t("catalog.confirm_ok"))

    def catalog_import_apply(src):
        try:
            backup = catalog.import_from(src)
        except catalog.CatalogFileError as ex:
            snack(page, catalog_error_text(ex))
            return
        except (OSError, sqlite3.Error) as ex:
            _log.warning("No se pudo importar el catálogo %s", src, exc_info=True)
            snack(page, i18n.t("catalog.import_failed", error=ex))
            return
        snack(page, i18n.t("catalog.imported", name=os.path.basename(backup)))

    # ============================================================ REPRODUCTOR GLOBAL
    # La lista de la Biblioteca (búsqueda, orden, filtros y tandas) vive en library_view; aquí se le pasa lo
    # que es de LaSelecta: el cerrojo, los botones de reproducir y el menú de cada fila.
    lib_view = library_view.LibraryList(
        page, theme, lists_lock, chips=lambda th, t: track_chips(th, t),
        play_button=lambda t: library_play_button(t), menu_items=lambda t: library_menu(t),
        on_reset=lib_buttons.clear, artist_label=artist_label, width=content_width(page),
        bulk={"type": lambda ts: labels.choose_type(ts), "tags": lambda ts: labels.choose_tags(ts),
              "tracklist": lambda ts: pick_playlist_dialog(ts), "write": lambda ts: sheet.write_files(ts)},
        on_open=lambda t: sheet.open(t))
    list_view = lib_view.list_view
    labels = library_labels.LabelDialogs(page, theme, on_changed=lambda: load_library())
    samples = library_samples.SampleDialogs(page, theme, on_changed=lambda: load_library())
    sheet = library_sheet.SheetDialogs(page, theme, on_changed=lambda: load_library(),
                                       pick_file=pick_license_file if can_pick else None)
    pl_list = ft.ListView(expand=True, spacing=0, padding=0)

    @one_at_a_time
    def refresh_play_icons():
        current = player.current_path
        for buttons in (lib_buttons, pl_buttons):
            for path, group in buttons.items():
                icon = ft.Icons.PAUSE_CIRCLE if (player.playing and path == current) else ft.Icons.PLAY_CIRCLE
                for b in group:
                    b.icon = icon
        _upd(list_view, pl_list)

    remove_listener = player.add_listener(refresh_play_icons)
    register_cleanup(page, remove_listener)

    # ============================================================ BIBLIOTECA
    count_text = lib_view.count_text
    lib_folder_text = ft.Text("", size=13, color=theme["text_secondary"], max_lines=2,
                              overflow=ft.TextOverflow.ELLIPSIS)
    scan_text = ft.Text("", size=13, color=theme["text_secondary"], visible=False)
    scan_bar = ft.ProgressBar(value=None, color=theme["accent"], bar_height=4, visible=False)
    analysis_text = ft.Text("", size=13, color=theme["text_secondary"])
    analysis_bar = ft.ProgressBar(value=0, color=theme["accent"], bar_height=4, visible=False)
    access = {"level": media_access.ALL}
    access_text = ft.Text("", size=13, color=theme["danger"], visible=False)

    def show_access(level):
        """Avisa de lo que el permiso de Android no deja leer (fuera de Android siempre es ALL)."""
        access["level"] = level
        if level == media_access.NONE:
            access_text.value = i18n.t("library.no_permission")
        elif level == media_access.AUDIO_ONLY:
            access_text.value = i18n.t("library.audio_only")
        access_text.visible = level != media_access.ALL
        _upd(access_text)

    def library_play_button(t):
        """El botón de reproducir de una fila. La cola es lo que se ve (sin las no encontradas)."""
        def play(e):
            queue = lib_view.playable()
            index = next((i for i, x in enumerate(queue) if x is t), 0)
            player.play(t, queue, "Biblioteca", index)

        playing = player.playing and t["path"] == player.current_path
        play_b = ft.IconButton(ft.Icons.PAUSE_CIRCLE if playing else ft.Icons.PLAY_CIRCLE,
                               icon_color=theme["accent"], icon_size=30, on_click=play)
        lib_buttons.setdefault(t["path"], []).append(play_b)
        return play_b

    def library_menu(t):
        use = []
        if lib.get("beat_type") is not None and t.get("type") == lib["beat_type"] and not t.get("missing"):
            use = [ft.PopupMenuItem(text=i18n.t("library.menu_use"), icon=ft.Icons.MUSIC_NOTE,
                                    on_click=lambda e: sheet.use_in_song(t))]
        return [
            ft.PopupMenuItem(text="Añadir a tracklist", icon=ft.Icons.PLAYLIST_ADD,
                             on_click=lambda e: pick_playlist_dialog([t])),
            ft.PopupMenuItem(text=i18n.t("library.menu_type"), icon=ft.Icons.CATEGORY,
                             on_click=lambda e: labels.choose_type(t)),
            ft.PopupMenuItem(text=i18n.t("library.menu_tags"), icon=ft.Icons.LABEL_OUTLINE,
                             on_click=lambda e: labels.choose_tags(t)),
            ft.PopupMenuItem(text=i18n.t("library.menu_sheet"), icon=ft.Icons.EDIT,
                             on_click=lambda e: sheet.open(t)),
            *use,
        ]

    @one_at_a_time
    def render_library():
        lib_view.render()

    def show_folders():
        try:
            paths = [f["path"] for f in catalog.folders()]
        except Exception:
            _log.warning("No se pudieron leer las carpetas del catálogo", exc_info=True)
            paths = []
        lib_folder_text.value = (i18n.t("library.folders", folders=" · ".join(paths)) if paths
                                 else i18n.t("library.no_folders"))
        lib_folder_text.visible = not paths          # con carpetas, están en el botón «Carpetas»
        _upd(lib_folder_text)

    def load_library():
        """Lo que hay en el catálogo (sin mirar el disco). `lib["tracks"]` son las fichas cuyo archivo está; la
        lista recibe también las no encontradas, que solo enseña con su filtro."""
        try:
            every = [track_from_catalog(rec) for rec in catalog.tracks()]
            folders = catalog.folders()
            kinds, tags, tagged = catalog.types(), catalog.tags(), catalog.track_tag_ids()
            permissions = catalog.track_permissions()
            for t in every:
                t["tags"] = tagged.get(t["id"], set())
                t["permissions"] = permissions.get(t["id"], set())
        except Exception:
            _log.warning("No se pudo leer la biblioteca del catálogo", exc_info=True)
            every, folders, kinds, tags = [], [], [], []
        lib["tracks"] = [t for t in every if not t["missing"]]
        # El tipo «Beat», leído una vez por carga: el menú de cada fila lo consulta (tarea 15)
        lib["beat_type"] = next((k["id"] for k in kinds if k.get("builtin") == "beat"), None)
        lib_view.set_data(every, folders, kinds, tags)
        render_library()
        genres.set_data(lib["tracks"])

    def set_scan_ui(running, text=""):
        cancel_scan_btn.visible = scan_bar.visible = running
        scan_text.value, scan_text.visible = text, bool(text)
        _upd(cancel_scan_btn, scan_bar, scan_text)

    progress_seen = {"at": 0.0}

    def on_scan_progress(done, total, path):
        now = datetime.datetime.now().timestamp()
        if done < total and now - progress_seen["at"] < 0.2:     # sin inundar la pantalla
            return
        progress_seen["at"] = now
        scan_bar.value = (done / total) if total else None
        scan_text.value, scan_text.visible = i18n.t("library.scanning", done=done, total=total), True
        _upd(scan_bar, scan_text)

    scan_gate = threading.Lock()

    def on_scan_done(summary, error):
        """Repinta y, lo último, el resumen: cuando se lee, la biblioteca y las tracklists ya están al día."""
        if state["alive"] and not isinstance(error, library_scan.ScanBusy):
            load_library()
            moved = moves_seen["n"] != organize.changes()     # otra vista acabó de ordenar mientras se abría esta
            if moved or summary and (summary["relocated"] or summary["linked_entries"]):
                moves_seen["n"] = organize.changes()
                reload_lists()
            else:
                sync_tracklist_views()      # el BPM y la tonalidad de las tracklists salen de la biblioteca
            if error is not None:
                set_scan_ui(False)
                snack(page, i18n.t("library.scan_failed", error=error))
            else:
                changed = summary["added"] or summary["relocated"] or summary["missing"]
                text = i18n.t("library.scan_cancelled") if summary["cancelled"] else i18n.t(
                    "library.scan_nothing_new") if not changed else i18n.t(
                    "library.scan_done", added=summary["added"], relocated=summary["relocated"],
                    missing=summary["missing"])
                set_scan_ui(False, "" if summary["no_access"] else text)
        with scan_gate:
            state["scanning"] = False
            again, state["rescan"] = state["rescan"], False
        if state["alive"] and (again or isinstance(error, library_scan.ScanBusy)):
            scan_library(again=again)       # una descarga llegó mientras tanto, u otro empezó antes que este

    def scan_library(e=None, again=False):
        """Lee el catálogo y escanea sus carpetas en un hilo (con progreso y «Cancelar»).

        Si ya hay uno en marcha de esta vista, su final repinta; con `again` (una descarga que acaba de llegar,
        y que ese escaneo pudo haber dejado atrás) se repite al terminar. Si es de otra vista (la que se acaba de
        cerrar), se espera a que acabe y se escanea.
        """
        state["scanned"] = True
        show_folders()
        if not lib["tracks"]:
            load_library()

        def run():
            allowed = media_access.check(page)
            show_access(allowed)
            if allowed == media_access.NONE or not state["alive"]:
                return            # sin permiso la carpeta parece vacía sin error: no se toca nada
            with scan_gate:                       # al abrir y «Refrescar» a la vez: un solo escaneo
                if state["scanning"]:
                    state["rescan"] = state["rescan"] or again
                    return
                state["scanning"] = True
            while library_scan.is_running():
                if not state["alive"]:
                    state["scanning"] = False
                    return
                time.sleep(0.2)
            # Primero el aviso de cancelar y luego mirar si sigue abierta: si se sale justo entre medias, la
            # limpieza (que marca `alive` y después avisa al de `scan_cancel`) cancela este antes de leer nada.
            cancel = state["scan_cancel"] = threading.Event()
            if not state["alive"]:
                state["scanning"] = False
                return
            set_scan_ui(True, i18n.t("library.scan_preparing"))
            library_scan.start(access=allowed, progress=on_scan_progress, cancel=cancel, on_done=on_scan_done)

        threading.Thread(target=run, daemon=True).start()

    def cancel_scan(e=None):
        state["scan_cancel"].set()
        scan_text.value = i18n.t("library.scan_cancelling")
        _upd(scan_text)

    cancel_scan_btn = btn(theme, i18n.t("library.scan_cancel"), ft.Icons.CANCEL, cancel_scan,
                          bgcolor=theme["danger"], visible=False)

    def add_library_folder(path):
        try:
            catalog.add_folder(path)
        except catalog.FolderError as ex:
            if ex.reason == "already_added":
                snack(page, i18n.t("library.folder_already_added"))
                scan_library()                 # quien la vuelve a elegir quiere verla al día
            elif ex.reason == "inside_other":
                snack(page, i18n.t("library.folder_inside_other", folder=ex.other))
            elif ex.reason == "read_only":
                snack(page, i18n.t("catalog.error_read_only"))
            else:
                snack(page, i18n.t("library.folder_not_found"))
            return
        except Exception as ex:
            _log.warning("No se pudo añadir la carpeta %s al catálogo", path, exc_info=True)
            snack(page, i18n.t("library.scan_failed", error=ex))
            return
        cfg["library_dir"] = path            # la última elegida: la usan Descargas y «Buscar archivo»
        ds.save_data()
        scan_library()

    def remove_library_folder(folder):
        try:
            impact = catalog.removal_impact(folder["id"])
        except Exception:
            _log.warning("No se pudo calcular qué se pierde al quitar %s", folder["path"], exc_info=True)
            return
        text = i18n.t("library.remove_folder_text", folder=folder["path"], n=impact["tracks"])
        if impact["manual"]:
            text += " " + i18n.t("library.remove_folder_manual", n=impact["manual"])

        def do_remove():
            try:
                catalog.remove_folder(folder["id"])
            except Exception as ex:
                _log.warning("No se pudo quitar la carpeta %s del catálogo", folder["path"], exc_info=True)
                snack(page, i18n.t("library.scan_failed", error=ex))
                return
            show_folders()
            load_library()
            reload_lists()

        confirm_dialog(page, theme, i18n.t("library.remove_folder_title"), text, do_remove,
                       ok_text=i18n.t("library.remove_folder_ok"))

    def folders_dialog(e=None):
        try:
            folders, kinds = catalog.folders(), catalog.types()
        except Exception:
            _log.warning("No se pudieron leer las carpetas del catálogo", exc_info=True)
            folders, kinds = [], []

        def remove(folder):
            page.close(dlg)                 # dos diálogos a la vez no se ven bien en Flet 0.25
            remove_library_folder(folder)

        def add(ev):
            page.close(dlg)
            pick_library(ev)

        rows = [ft.Column([ft.Row([
            ft.Text(f["path"] + (" " + i18n.t("library.folder_missing") if f["missing"] else ""), size=12,
                    color=theme["danger"] if f["missing"] else theme["text_primary"], expand=True, selectable=True),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=theme["danger"],
                          tooltip=i18n.t("library.remove_folder_title"), on_click=lambda ev, f=f: remove(f)),
        ]), labels.folder_type_dropdown(f, kinds)], spacing=4) for f in folders] or [ft.Text(i18n.t("library.no_folders"), size=12, color=theme["text_secondary"])]
        if can_pick:
            rows.append(ft.TextButton(i18n.t("library.add_folder"), icon=ft.Icons.CREATE_NEW_FOLDER, on_click=add))
        dlg = form_dialog(page, theme, i18n.t("library.folders_title"), rows, i18n.t("library.close"),
                          lambda: None, width=560)

    # ---- Análisis de BPM / tonalidad / duración (hilo aparte, cancelable, con caché en el JSON)
    analysis_text.visible = False
    analyze_btn = btn(theme, "Analizar BPM y tonalidad", ft.Icons.GRAPHIC_EQ, None, bgcolor=theme["neutral_btn"])
    cancel_analysis_btn = btn(theme, "Cancelar", ft.Icons.CANCEL, None, bgcolor=theme["danger"], visible=False)
    if not have_librosa:
        analyze_btn.disabled = True
        analyze_btn.tooltip = "Requiere librosa (escritorio): pip install librosa"
        analyze_btn.visible = False      # en el APK no va librosa: un botón que no hace nada solo estorba

    def set_analysis_ui(running):
        analyze_btn.disabled = running or not have_librosa
        cancel_analysis_btn.visible = running
        analysis_bar.visible = running
        _upd(analyze_btn, cancel_analysis_btn, analysis_bar)

    def set_analysis_progress(frac, text):
        analysis_bar.value = frac
        analysis_text.value = text
        analysis_text.visible = bool(text)
        _upd(analysis_bar, analysis_text)

    def _analysis_worker(todo):
        total, done, failed, cancelled = len(todo), 0, 0, False
        for i, t in enumerate(todo, 1):
            if state["analysis_cancel"] or not state["alive"]:
                cancelled = True
                break
            set_analysis_progress((i - 1) / total, f"Analizando {i}/{total}: {t['title']}")
            try:
                duration = t["duration"] or probe_duration(t["path"])
                bpm, key = t["bpm"], t["key"]
                need_tags = not (bpm and key)
                if need_tags:
                    new_bpm, new_key = analyze_file(t["path"], duration)
                    if new_bpm <= 0 or not new_key:
                        raise ValueError("análisis sin resultado")
                    bpm, key = bpm or str(new_bpm), key or new_key
                write_analysis(t, int(bpm), key, duration)
                t["duration"], t["bpm"], t["key"] = duration, str(bpm), key
                done += 1
            except Exception:
                _log.warning("Falló el análisis de %s", t.get("path"), exc_info=True)
                failed += 1
        state.update(analyzing=False, analysis_cancel=False)
        if not state["alive"]:
            return
        msg = (f"Análisis cancelado: {done} de {total} pistas" if cancelled
               else f"✔ Análisis completado: {done} de {total} pistas")
        set_analysis_progress(1.0, msg + (f" · {failed} con error" if failed else ""))
        set_analysis_ui(False)
        render_library()
        render_playlist()  # las tracklists leen BPM/tonalidad de la biblioteca

    def start_analysis(e=None):
        if state["analyzing"]:
            return
        if not have_librosa:
            snack(page, "Instala librosa para analizar BPM y tonalidad (pip install librosa).")
            return
        todo = [t for t in lib_view.playable() if not (t["bpm"] and t["key"] and t["duration"])]
        if not todo:
            snack(page, "Las pistas mostradas ya tienen BPM, tonalidad y duración.")
            return
        state.update(analyzing=True, analysis_cancel=False)
        set_analysis_ui(True)
        set_analysis_progress(0, f"Preparando análisis de {len(todo)} pistas...")
        threading.Thread(target=_analysis_worker, args=(todo,), daemon=True).start()

    def cancel_analysis(e=None):
        state["analysis_cancel"] = True
        analysis_text.value = "Cancelando al terminar la pista actual..."
        _upd(analysis_text)

    analyze_btn.on_click = start_analysis
    cancel_analysis_btn.on_click = cancel_analysis

    # ============================================================ TRACKLIST
    pl_info = ft.Text("", size=13, color=theme["text_secondary"])
    pl_dd = ft.Dropdown(options=[], width=260 if (page.width or 1000) >= 600 else max(150, page.width - 2 * PAGE_PAD - 196),
                        content_padding=10, height=48, text_size=14, bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

    def save_lists():
        """Guarda las tracklists en el catálogo (y la elegida, que es un ajuste, en el JSON)."""
        with lists_store_lock:
            try:
                tl.catalog_save(lists)
            except Exception as ex:
                _log.warning("No se pudieron guardar las tracklists en el catálogo", exc_info=True)
                snack(page, i18n.t("library.lists_not_saved", error=ex))
        ds.save_data()

    def reload_lists():
        """Vuelve a leer las tracklists: tras un escaneo pueden apuntar a archivos movidos.

        Antes guarda lo que haya en pantalla, para no perder un cambio hecho mientras se escaneaba.
        """
        with lists_store_lock:
            try:
                tl.catalog_save(lists)
                lists["playlists"] = tl.catalog_load()["playlists"]
            except Exception:
                _log.warning("No se pudieron releer las tracklists del catálogo", exc_info=True)
                return
        sync_tracklist_views()

    def active_playlist():
        pls = tl.get_playlists(lists)
        p = tl.find_playlist(lists, cfg.get("active_playlist"))
        if p is None and pls:
            p = pls[0]
            cfg["active_playlist"] = p["id"]
        return p

    def refresh_playlist_dd():
        pls = tl.get_playlists(lists)
        pl_dd.options = [ft.dropdown.Option(key=p["id"], text=f"{p['name']} ({len(p['tracks'])})") for p in pls]
        p = active_playlist()
        pl_dd.value = p["id"] if p else None
        _upd(pl_dd)

    pl_dd.on_change = lambda e: (cfg.update(active_playlist=pl_dd.value), ds.save_data(), render_playlist(), gig.render())

    # De todas las tracklists, no solo de la que se está viendo.
    find_all_btn = btn(theme, i18n.t("relocate.find_all", n=0), ft.Icons.SEARCH,
                       lambda e: relocator.start_all(), bgcolor=theme["neutral_btn"], visible=False,
                       tooltip=i18n.t("relocate.find_all_tooltip"))

    def missing_count():
        return len(tl.missing_originals(lists))

    def runtime_tracks(playlist):
        index = {_cache_key(t["path"]): t for t in lib["tracks"]}
        out = []
        for e in playlist["tracks"]:
            live = index.get(e["path"], {})
            # Sin buscar por nombre: otro archivo que se llame igual no es este (ADR 0020).
            t = {"path": ds.resolve_path(e["path"], by_name=False), "stored": e["path"],
                 "file": os.path.basename(e["path"]),
                 "title": live.get("title") or e.get("title") or os.path.basename(e["path"]),
                 # Si el tema está en la biblioteca manda ella, aunque no sepa el artista.
                 "artist": tl.clean_meta(live["artist"] if live else e.get("artist")),
                 "album": tl.clean_meta(live["album"] if live else e.get("album")),
                 "genre": live.get("genre") or e.get("genre", ""),
                 "duration": live.get("duration") or e.get("duration", 0.0),
                 "bpm": live.get("bpm") or e.get("bpm", ""),
                 "key": live.get("key") or e.get("key", "")}
            t["missing"] = not t["path"]
            out.append(t)
        return out

    def playlist_row(i, last, t, playlist):
        missing = t["missing"]
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=30, disabled=missing,
                               tooltip="Reproducir desde aquí",
                               on_click=lambda e: player.play(t, runtime_tracks(playlist),
                                                              f"Tracklist: {playlist['name']}", i))
        if not missing:
            pl_buttons.setdefault(t["path"], []).append(play_b)
        chips = track_chips(theme, t)
        find = [ft.TextButton(text=i18n.t("relocate.find"), icon=ft.Icons.SEARCH,
                              on_click=lambda e: relocator.start(t["stored"]))] if missing and desktop else []

        def move(delta):
            if tl.move_entry(playlist, i, delta):
                save_lists()
                render_playlist()

        def remove():
            tl.remove_entry(playlist, i)
            save_lists()
            sync_tracklist_views()

        def drop(e):
            # Solo el asa se arrastra (tarea 4: arrastrando la fila entera se movía sin querer).
            src = page.get_control(e.src_id)
            data = getattr(src, "data", None)
            if not (isinstance(data, tuple) and data[0] == playlist["id"]):
                return  # un asa de otra tracklist o de un repintado anterior
            if tl.move_entry_to(playlist, data[1], i):
                save_lists()
                render_playlist()

        handle = ft.Draggable(
            group="tracklist", axis=ft.Axis.VERTICAL, data=(playlist["id"], i),
            content=ft.Icon(ft.Icons.DRAG_INDICATOR, size=20, color=theme["text_secondary"],
                            tooltip=i18n.t("tracklist.drag")),
            content_feedback=ft.Container(
                content=ft.Text(t["title"], size=13, color=theme["text_primary"], max_lines=1),
                padding=8, bgcolor=theme["card_bg"], border_radius=4,
                border=ft.border.all(1, theme["accent"])),
        )

        return ft.DragTarget(group="tracklist", on_accept=drop, content=ft.Container(
            content=ft.Row([
                handle,
                ft.Text(f"{i + 1}", size=12, color=theme["text_secondary"], width=24,
                        text_align=ft.TextAlign.CENTER),
                play_b,
                ft.Column([
                    ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text("⚠️ Archivo no encontrado" if missing else artist_label(t["artist"]), size=12,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            color=theme["danger"] if missing else theme["text_secondary"]),
                    *chips,
                    *find,
                ], spacing=2, expand=True),
                ft.IconButton(ft.Icons.ARROW_UPWARD, icon_size=18, width=36, disabled=(i == 0), tooltip="Subir",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(-1)),
                ft.IconButton(ft.Icons.ARROW_DOWNWARD, icon_size=18, width=36, disabled=last, tooltip="Bajar",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(1)),
                ft.IconButton(ft.Icons.CLOSE, icon_size=18, width=36, tooltip="Quitar de la tracklist",
                              icon_color=theme["text_secondary"], on_click=lambda e: remove()),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
            padding=ft.padding.symmetric(horizontal=6, vertical=5),
            border=ft.border.only(bottom=ft.BorderSide(1, theme["border_color"])),
        ))

    @one_at_a_time
    def render_playlist():
        rows = []
        pl_buttons.clear()
        p = active_playlist()
        if p is None:
            pl_info.value = "No hay tracklists creadas."
            rows.append(ft.Text("Pulsa «+» para crear la primera tracklist.", size=14, color=theme["text_secondary"]))
        else:
            tracks = runtime_tracks(p)
            n_missing = sum(1 for t in tracks if t["missing"])
            pl_info.value = (f"{len(tracks)} temas · {tl.fmt_hms(tl.total_duration(tracks))}"
                             + (f" · ⚠️ {n_missing} sin archivo" if n_missing else ""))
            if not tracks:
                rows.append(ft.Text("Lista vacía. Usa «Añadir temas» o el menú ⋮ de la biblioteca.",
                                    size=14, color=theme["text_secondary"]))
            for i, t in enumerate(tracks):
                rows.append(playlist_row(i, i == len(tracks) - 1, t, p))
        pl_list.controls = rows
        if desktop:
            n = missing_count()
            find_all_btn.text = i18n.t("relocate.find_all", n=n)
            find_all_btn.visible = n > 0
        refresh_play_icons()
        _upd(pl_list, pl_info, find_all_btn)

    def sync_tracklist_views():
        """Tras cualquier cambio en las tracklists: selector, lista y panel Gig Sync quedan coherentes."""
        refresh_playlist_dd()
        render_playlist()
        gig.refresh_playlists()
        gig.render()

    # ---------------- botones de la pestaña Tracklist
    def play_playlist(start=0, restart=False):
        p = active_playlist()
        if p is None or not p["tracks"]:
            snack(page, "La tracklist está vacía.")
            return
        tracks = runtime_tracks(p)
        start = min(max(start, 0), len(tracks) - 1)
        first = next((i for i in range(start, len(tracks)) if not tracks[i]["missing"]), None)
        if first is None:
            snack(page, "Ningún archivo de la tracklist existe en disco.")
            return
        if not player.play(tracks[first], tracks, f"Tracklist: {p['name']}", first, restart=restart):
            snack(page, "No se pudo reproducir el tema.")

    def new_playlist_dialog(e=None):
        name_in = field(theme, "Nombre (p. ej. Set sábado, Calentamiento...)", autofocus=True)

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                _upd(name_in)
                return False
            p = tl.create_playlist(lists, name)
            cfg["active_playlist"] = p["id"]
            save_lists()
            sync_tracklist_views()

        form_dialog(page, theme, "Nueva tracklist", [name_in], "Crear", ok)

    def rename_playlist_dialog(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "No hay ninguna tracklist seleccionada.")
            return
        name_in = field(theme, "Nuevo nombre...", value=p["name"], autofocus=True)

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                _upd(name_in)
                return False
            p["name"] = name
            save_lists()
            sync_tracklist_views()

        form_dialog(page, theme, "Renombrar tracklist", [name_in], "Guardar", ok)

    def duplicate_playlist_dialog(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "No hay ninguna tracklist seleccionada.")
            return
        taken = [x["name"] for x in tl.get_playlists(lists)]
        proposed = tl.copy_name(p["name"], taken, lambda n: i18n.t("tracklist.copy_name", n=n, name=p["name"]))
        name_in = field(theme, i18n.t("tracklist.duplicate_name"), value=proposed, autofocus=True)

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = i18n.t("tracklist.name_required")
                _upd(name_in)
                return False
            clone = tl.duplicate_playlist(lists, p, name)
            cfg["active_playlist"] = clone["id"]
            save_lists()
            sync_tracklist_views()

        form_dialog(page, theme, i18n.t("tracklist.duplicate_title", name=p["name"]), [name_in],
                    i18n.t("tracklist.duplicate_ok"), ok)

    def delete_playlist(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "No hay ninguna tracklist seleccionada.")
            return

        def do_delete():
            tl.get_playlists(lists).remove(p)
            cfg["active_playlist"] = None  # active_playlist() elegirá la primera que quede
            save_lists()
            sync_tracklist_views()

        confirm_dialog(page, theme, "Eliminar tracklist",
                       f"¿Eliminar «{p['name']}»? Los archivos de música no se borran.", do_delete)

    def add_tracks_dialog(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "Crea primero una tracklist con «+».")
            return
        if not lib["tracks"]:
            load_library()
        if access["level"] == media_access.NONE:
            snack(page, i18n.t("library.no_permission_snack"))
            return
        if not lib["tracks"]:
            snack(page, "La biblioteca está vacía. Descarga música o carga una carpeta.")
            return
        selected = set()
        visible = []
        sel_text = ft.Text("0 seleccionados", size=12, color=theme["accent"])
        rows = ft.ListView(spacing=0, padding=0)
        search = field(theme, "Buscar...", text_size=13, prefix_icon=ft.Icons.SEARCH, content_padding=8)

        def toggle(path, val):
            (selected.add if val else selected.discard)(path)
            sel_text.value = f"{len(selected)} seleccionados"
            _upd(sel_text)

        @one_at_a_time
        def build(e=None):
            visible[:] = sort_tracks(filter_tracks(lib["tracks"], search.value), "title", True)[:250]
            checks = []
            for t in visible:
                label = f"{t['artist']} — {t['title']}" if t["artist"] else t["title"]
                extra = " · ".join(x for x in (f"{t['bpm']} BPM" if t["bpm"] else "", t["key"]) if x)
                checks.append(ft.Checkbox(
                    label=label + (f"   [{extra}]" if extra else ""), value=t["path"] in selected,
                    label_style=ft.TextStyle(size=12, color=theme["text_primary"]),
                    on_change=lambda ev, pth=t["path"]: toggle(pth, ev.control.value)))
            rows.controls = checks
            _upd(rows)

        def select_visible(e):
            for t in visible:
                selected.add(t["path"])
            sel_text.value = f"{len(selected)} seleccionados"
            build()
            _upd(sel_text)

        search.on_change = build
        build()

        def ok():
            chosen = [t for t in sort_tracks(lib["tracks"], "title", True) if t["path"] in selected]
            if not chosen:
                snack(page, "No has seleccionado ningún tema.")
                return False
            added, skipped = tl.add_tracks(p, chosen)
            save_lists()
            sync_tracklist_views()
            snack(page, f"{added} temas añadidos" + (f" ({skipped} ya estaban)" if skipped else ""))

        form_dialog(page, theme, f"Añadir a «{p['name']}»", [
            search,
            ft.Row([sel_text, ft.TextButton("Seleccionar todo lo visible", on_click=select_visible)], wrap=True),
            ft.Container(rows, height=300, border=ft.border.all(1, theme["border_color"]), border_radius=6),
        ], "Añadir", ok, width=520)

    # ---------------- importar M3U y M3U8 (tarea 20; la revisión está en m3u_review)
    def import_m3u(name, tracks):
        p = tl.create_playlist(lists, name)
        tl.add_tracks(p, tracks)
        cfg["active_playlist"] = p["id"]
        save_lists()
        sync_tracklist_views()

    m3u_importer = m3u_review.ImportReview(page, theme, on_import=import_m3u)

    def pick_m3u(e=None):
        pick["mode"] = "m3u"
        # En Android, el filtro por extensión depende de que el sistema conozca el tipo del archivo: se enseña todo.
        if desktop:
            file_picker.pick_files(dialog_title=i18n.t("m3u.picker_title"), file_type=ft.FilePickerFileType.CUSTOM,
                                   allowed_extensions=["m3u", "m3u8"], allow_multiple=False)
        else:
            file_picker.pick_files(dialog_title=i18n.t("m3u.picker_title"), file_type=ft.FilePickerFileType.ANY,
                                   allow_multiple=False)

    def m3u_picked(path):
        if not lib["tracks"]:
            load_library()
        m3u_importer.open(path, lib["tracks"], [p["name"] for p in tl.get_playlists(lists)],
                          read_info=lambda f: read_track_info(f, cfg))

    def do_export(fmt, dest, tracks):
        try:
            if fmt == "m3u8":
                n = tl.export_m3u8(tracks, dest)
            elif fmt == "csv":
                n = tl.export_csv(tracks, dest)
            else:
                n = serato.write_file([t["path"] for t in tracks], dest)
        except OSError as ex:
            snack(page, f"No se pudo exportar: {ex}")
            return False
        message = f"Exportados {n} temas → {dest}"
        if fmt == "serato" and len({serato.drive_of(t["path"]) for t in tracks}) > 1:
            message += "\n" + i18n.t("serato.single_file_mixed")
        snack(page, message)
        return True

    def export_dialog(e=None):
        p = active_playlist()
        if p is None or not p["tracks"]:
            snack(page, "Selecciona una tracklist con temas para exportar.")
            return
        fmt_dd = ft.Dropdown(
            options=[ft.dropdown.Option(key=k, text=v[0]) for k, v in EXPORT_FORMATS.items()],
            value="m3u8", bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
            border_color=theme["border_color"])
        note = ft.Text(EXPORT_FORMATS["m3u8"][2], size=12, color=theme["text_secondary"])

        def on_fmt(ev):
            note.value = EXPORT_FORMATS[fmt_dd.value][2]
            _upd(note)

        fmt_dd.on_change = on_fmt

        def ok():
            fmt = fmt_dd.value
            ext = EXPORT_FORMATS[fmt][1]
            tracks = [t for t in runtime_tracks(p) if not t["missing"]]
            if not tracks:
                snack(page, "Ningún archivo de la tracklist existe en disco.")
                return False
            skipped = len(p["tracks"]) - len(tracks)
            base = ds.safe_name(p["name"])
            if fmt == "serato" and desktop:
                main_dir = serato.main_subcrates_dir()
                if main_dir:
                    plan = serato.plan_export([t["path"] for t in tracks], base, main_dir,
                                              drives=serato.connected_drives())
                    # Este diálogo se cierra antes de que pueda abrirse la pregunta de reemplazar.
                    page.close(dlg)
                    notes = [i18n.t("serato.missing_skipped", n=skipped)] if skipped else []
                    serato_ui.export(page, theme, plan, notes)
                    return False
            if desktop:
                export_ctx.update(fmt=fmt, ext=ext, tracks=tracks)
                pick["mode"] = "export"
                file_picker.save_file(dialog_title="Exportar tracklist", file_name=f"{base}.{ext}",
                                      allowed_extensions=[ext])
            else:
                folder = os.path.join(ds.BASE_DIR, "Exportaciones")
                ds.ensure_folder(folder)
                do_export(fmt, os.path.join(folder, f"{base}.{ext}"), tracks)
            if skipped:
                snack(page, f"{skipped} temas sin archivo no se incluyen en la exportación.")

        dlg = form_dialog(page, theme, f"Exportar «{p['name']}»", [fmt_dd, note], "Exportar", ok)

    def pick_playlist_dialog(tracks):
        pls = tl.get_playlists(lists)
        options = [ft.dropdown.Option(key=p["id"], text=p["name"]) for p in pls]
        options.append(ft.dropdown.Option(key="__new__", text="➕ Nueva tracklist..."))
        current = active_playlist()
        dd = ft.Dropdown(options=options, value=current["id"] if current else "__new__",
                         bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                         border_color=theme["border_color"])
        name_in = field(theme, "Nombre de la nueva tracklist", visible=(dd.value == "__new__"))

        def on_dd(ev):  # sin esto el campo de nombre no aparecía al elegir «Nueva tracklist»
            name_in.visible = dd.value == "__new__"
            _upd(name_in)

        dd.on_change = on_dd

        def ok():
            if dd.value == "__new__":
                name = (name_in.value or "").strip()
                if not name:
                    name_in.error_text = "Obligatorio"
                    _upd(name_in)
                    return False
                p = tl.create_playlist(lists, name)
            else:
                p = tl.find_playlist(lists, dd.value)
            added, skipped = tl.add_tracks(p, tracks)
            cfg["active_playlist"] = p["id"]
            save_lists()
            sync_tracklist_views()
            snack(page, f"{added} añadido(s) a «{p['name']}»" + (" (ya estaba)" if skipped and not added else ""))

        form_dialog(page, theme, "Añadir a tracklist", [dd, name_in], "Añadir", ok)

    # ============================================================ BUSCAR ARCHIVO (en modules/relocate.py)
    def pick_original_folder():
        pick["mode"] = "relocate_folder"
        file_picker.get_directory_path(dialog_title=i18n.t("relocate.folder_title"))

    def after_relocate(new_paths):
        if new_paths:
            save_lists()                   # el buscador cambia las rutas en `lists`; el catálogo, aquí
        def same(path):
            return os.path.normcase(os.path.normpath(path))
        new = {same(path) for path in new_paths}
        moved = [t for t in lib["tracks"] if same(t["path"]) in new]
        for t in moved:
            t.update(read_track_info(t["path"], cfg))      # puede haberle llegado el análisis guardado
        if moved:
            render_library()
        sync_tracklist_views()

    relocator = relocate.Relocator(
        page, theme, lists, folders=lambda: [ds.MUSIC_DIR] + [f["path"] for f in catalog.folders()],
        extensions=AUDIO_EXTS,
        read_info=lambda path: read_track_info(path, cfg), pick_file=pick_original,
        pick_folder=pick_original_folder, on_done=after_relocate)

    # ============================================================ GIG SYNC (en modules/gig_sync.py)
    def sync_playlist(pid):
        return tl.find_playlist(lists, pid) if pid else active_playlist()

    gig = gig_sync.GigSyncTab(
        page, theme, cfg, playlists=lambda: tl.get_playlists(lists), playlist=sync_playlist,
        tracks_of=runtime_tracks, artist_label=artist_label, pill=badge, pick_destination=pick_sync_dest,
        find_original=relocator.start if desktop else None,
        find_all=relocator.start_all if desktop else None, missing_count=missing_count)

    # ============================================================ GÉNEROS (en modules/genre_view.py)
    tab_pad = ft.padding.only(left=PAGE_PAD, right=PAGE_PAD, top=14, bottom=8)

    def after_organize():
        """Los archivos han cambiado de sitio: las fichas y las tracklists se releen del catálogo."""
        if state["alive"]:
            moves_seen["n"] = organize.changes()
            load_library()
            reload_lists()

    genres = genre_view.GenreTab(
        page, theme, player, suggested=DEFAULT_GENRES, artist_label=artist_label, can_move=desktop,
        on_changed=lambda: load_library(), on_moved=after_organize, padding=tab_pad,
        busy=lambda: i18n.t("genres.analysis_busy") if state["analyzing"] else "")

    # ============================================================ MONTAJE DE VISTAS
    # Las carpetas van siempre a la vista: dentro de «Más» el usuario no las encontraba. El recuento comparte su fila.
    folders_row = ft.Row([
        btn(theme, i18n.t("library.add_folder"), ft.Icons.CREATE_NEW_FOLDER, pick_library, visible=can_pick),
        btn(theme, i18n.t("library.folders_button"), ft.Icons.FOLDER_OPEN, folders_dialog,
            bgcolor=theme["neutral_btn"], tooltip=i18n.t("library.folders_tooltip")),
        count_text,
    ], spacing=8, run_spacing=6, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    lib_view.set_actions(
            ft.Row([btn(theme, i18n.t("library.labels_button"), ft.Icons.LABEL_OUTLINE, labels.manage,
                        bgcolor=theme["neutral_btn"]),
                    btn(theme, i18n.t("samples.manage_button"), ft.Icons.LIBRARY_MUSIC, samples.manage,
                        bgcolor=theme["neutral_btn"]),
                    btn(theme, "Refrescar", ft.Icons.REFRESH, scan_library, bgcolor=theme["neutral_btn"]),
                    analyze_btn,
                    btn(theme, i18n.t("catalog.export"), ft.Icons.UPLOAD_FILE, pick_catalog_export,
                        bgcolor=theme["neutral_btn"], disabled=not desktop,
                        tooltip=i18n.t("catalog.export_tooltip") if desktop
                        else i18n.t("catalog.export_desktop_only")),
                    btn(theme, i18n.t("catalog.import"), ft.Icons.DOWNLOAD, pick_catalog_import,
                        bgcolor=theme["neutral_btn"], tooltip=i18n.t("catalog.import_tooltip"))],
                   spacing=8, run_spacing=6, wrap=True))
    library_tab = ft.Container(
        content=ft.Column([
            lib_view.top, folders_row, lib_folder_text,
            analysis_text, analysis_bar, access_text, scan_text, scan_bar,
            ft.Row([cancel_scan_btn, cancel_analysis_btn], spacing=8, wrap=True),   # solo mientras hay algo en marcha
            lib_view.selection_bar, lib_view.header,
            list_view,
        ], spacing=8), padding=tab_pad, expand=True)

    tracklist_tab = ft.Container(
        content=ft.Column([
            ft.Row([
                pl_dd,
                ft.IconButton(ft.Icons.ADD, width=40, icon_color=theme["accent"], tooltip="Nueva tracklist",
                              on_click=new_playlist_dialog),
                ft.IconButton(ft.Icons.EDIT, width=40, icon_color=theme["text_secondary"], tooltip="Renombrar tracklist",
                              on_click=rename_playlist_dialog),
                ft.IconButton(ft.Icons.CONTENT_COPY, width=40, icon_color=theme["text_secondary"],
                              tooltip=i18n.t("tracklist.duplicate"), on_click=duplicate_playlist_dialog),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, width=40, icon_color=theme["text_secondary"], tooltip="Eliminar tracklist",
                              on_click=delete_playlist),
            ], wrap=True, spacing=8, run_spacing=6),
            ft.Row([
                btn(theme, "Reproducir lista", ft.Icons.PLAY_ARROW, lambda e: play_playlist(0, restart=True)),
                btn(theme, "Añadir temas", ft.Icons.PLAYLIST_ADD, add_tracks_dialog, bgcolor=theme["neutral_btn"]),
                btn(theme, "Exportar", ft.Icons.IOS_SHARE, export_dialog, bgcolor=theme["neutral_btn"]),
                btn(theme, i18n.t("m3u.import"), ft.Icons.FILE_OPEN, pick_m3u, bgcolor=theme["neutral_btn"],
                    tooltip=i18n.t("m3u.import_tooltip")),
                find_all_btn,
            ], wrap=True, spacing=8, run_spacing=6),
            pl_info, pl_list,
        ], spacing=8), padding=tab_pad, expand=True)

    def show_tab(idx):
        ds.STATE["laselecta_tab"] = idx          # solo en memoria: para volver aquí tras pasar por Ajustes
        if idx != TAB_DOWNLOADS and not state["scanned"]:     # las demás usan la biblioteca
            scan_library()
        genres.visible = idx == TAB_GENRES
        if idx == TAB_GENRES:
            genres.show()
        if idx == TAB_TRACKLIST:
            render_playlist()
        if idx == TAB_GIG:
            gig.refresh_playlists()
            gig.render()

    def on_tab_change(e):
        show_tab(e.control.selected_index)

    # Venimos de Ajustes: la misma pestaña que estabas viendo. Si no, se empieza en Biblioteca.
    restoring = ds.STATE.get("restore_view") == "/laselecta"
    start_tab = ds.STATE.get("laselecta_tab", TAB_LIBRARY) if restoring else TAB_LIBRARY
    start_tab = start_tab if start_tab in (TAB_LIBRARY, TAB_GENRES, TAB_TRACKLIST, TAB_GIG, TAB_DOWNLOADS) else TAB_LIBRARY
    ds.STATE["laselecta_tab"] = start_tab
    tabs = ft.Tabs(
        selected_index=start_tab, animation_duration=200, expand=True, on_change=on_tab_change,
        indicator_color=theme["accent"], label_color=theme["accent"],
        unselected_label_color=theme["text_secondary"], divider_color=theme["border_color"],
        tabs=[
            ft.Tab(text="Biblioteca", content=library_tab),
            ft.Tab(text=i18n.t("genres.tab"), content=genres.container),
            ft.Tab(text="Tracklist", content=tracklist_tab),
            ft.Tab(text="Gig Sync", content=gig.container),
            ft.Tab(text="Descargas", content=downloader.container),
        ],
    )

    show_tab(start_tab)                          # carga lo mismo que si se hubiera tocado esa pestaña
    downloader.log("🎧 LaSelecta lista.", theme["text_secondary"])
    downloader.attach()                          # puede haber una descarga en marcha de antes
    refresh_playlist_dd()
    render_playlist()
    gig.refresh_playlists()

    def on_resized(e=None):
        lib_view.set_width(content_width(page))       # filas con columnas o sencillas; solo repinta si cambia

    # main.run_cleanups lo anula al cambiar de ruta, y Player.decorate_view se encadena después
    page.on_resized = on_resized

    register_cleanup(page, lambda: (state.update(alive=False), state["scan_cancel"].set()))
    register_cleanup(page, genres.close)
    register_cleanup(page, gig.close)
    register_cleanup(page, relocator.close)
    register_cleanup(page, downloader.close)

    return ft.View(
        route="/laselecta", bgcolor=theme["bg_main"], padding=0,
        appbar=build_appbar(page, theme, "LaSelecta", subtitle="Tu música, tus beats y tus sesiones"),
        controls=[ft.Container(content=tabs, expand=True)],
    )