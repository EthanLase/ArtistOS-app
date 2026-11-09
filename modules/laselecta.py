"""
ArtistOS - LaSelecta (Beats & Descargas & Gig Sync)

Pestañas:
  1. Descargas   - YouTube / SoundCloud (yt-dlp) y Spotify (spotdl).
  2. Biblioteca  - búsqueda, orden (incl. rueda Camelot), análisis BPM/tonalidad, editor de género.
  3. Tracklist   - listas reutilizables, reproducibles y exportables (M3U8, CSV, Serato .crate).
  4. Gig Sync    - Sincronización inteligente de directos con discos externos o portátiles basada en Tracklists.

El reproductor (con cola, anterior/siguiente) es común a las pestañas.
Escritorio: todo disponible. Android: biblioteca, reproductor, tracklists y sincronización.
"""
import os
import re
import sys
import shutil
import threading
import subprocess
import importlib.util
import flet as ft
from modules import data_store as ds
from modules import tracklists as tl
from modules.player import get_player
from modules.musickeys import camelot, detect_key  # noqa: F401
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    is_desktop, open_with_system, register_cleanup, snack,
    btn, field, build_appbar, form_dialog, confirm_dialog,
)

try:
    import mutagen
    from mutagen.id3 import ID3, ID3NoHeaderError, TBPM, TKEY, TCON
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".webm")
PLATFORM_COLORS = {"youtube": "#ff0000", "spotify": "#1db954", "soundcloud": "#ff5500"}
BLUE = "#1f6aa5"
DEFAULT_GENRES = [
    "Afrotrap", "Hip Hop", "Rap", "Reggaeton", "Trap", "Drill", "Tech House", "Techno", "House",
    "Moombahton", "Dancehall", "R&B", "Pop", "Rock", "Electro", "Latin", "Afrobeats", "Remix",
]
SORT_OPTIONS = [
    ("title", "Título"), ("artist", "Artista"), ("bpm", "BPM"), ("key", "Tonalidad (Camelot)"),
    ("duration", "Duración"), ("genre", "Género"), ("album", "Álbum"),
]
EXPORT_FORMATS = {
    "m3u8": ("M3U8 (Rekordbox, VirtualDJ, Mixxx, Traktor...)", "m3u8",
             "Lista universal con rutas absolutas. Rekordbox: Archivo > Importar playlist."),
    "serato": ("Serato DJ (.crate)", "crate",
               "Se guarda en _Serato_/Subcrates si existe. Cierra Serato antes."),
    "csv": ("CSV (Excel y otros)", "csv",
            "Incluye título, artista, BPM, tonalidad, Camelot, duración, género y ruta."),
}

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_DL = {"running": False, "cancel": False, "proc": None}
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


def detect_platform(url):
    u = (url or "").strip().lower()
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "spotify.com" in u or u.startswith("spotify:"):
        return "spotify"
    if "soundcloud.com" in u:
        return "soundcloud"
    return None


def fmt_time(seconds):
    m, s = divmod(int(seconds or 0), 60)
    return f"{m}:{s:02d}"


def filter_tracks(tracks, text):
    text = (text or "").strip().lower()
    if not text:
        return list(tracks)
    return [t for t in tracks
            if text in " ".join((t["title"], t["artist"], t["album"], t["genre"])).lower()]


def sort_tracks(tracks, key, ascending=True):
    def val(t):
        if key == "bpm":
            return int(t["bpm"]) if str(t["bpm"]).isdigit() else None
        if key == "duration":
            return t["duration"] or None
        if key == "key":
            c = camelot(t["key"])
            return (int(c[:-1]), c[-1]) if c else None
        s = t.get(key, "")
        return s.lower() if s and s != "Desconocido" else None

    pairs = [(val(t), t) for t in tracks]
    with_v = [p for p in pairs if p[0] is not None]
    without = [t for v, t in pairs if v is None]
    with_v.sort(key=lambda p: p[0], reverse=not ascending)
    return [t for _v, t in with_v] + without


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
    cfg.setdefault("quality", "320")
    cfg.setdefault("custom_genres", [])
    cfg.setdefault("analysis", {})
    cfg.setdefault("playlists", [])
    cfg.setdefault("active_playlist", None)
    return cfg


def inject_tool_paths():
    global _PATH_DONE
    if _PATH_DONE:
        return
    extra = [d for d in (ds.APP_DIR, os.path.join(ds.APP_DIR, "bin"), ds.BASE_DIR) if os.path.isdir(d)]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(extra)) + os.pathsep + os.environ.get("PATH", "")
    _PATH_DONE = True


def cookie_file():
    for d in (ds.BASE_DIR, ds.APP_DIR):
        p = os.path.join(d, "cookies.txt")
        if os.path.isfile(p):
            return p
    return ""


def _cache_key(path):
    return ds.to_stored_path(path)


def read_track_info(path, cfg=None):
    fname = os.path.basename(path)
    stem = os.path.splitext(fname)[0]
    artist, title = "Desconocido", stem
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        artist, title = a.strip(), t.strip()
    info = {"path": path, "file": fname, "title": title, "artist": artist, "album": "Desconocido",
            "genre": "", "duration": 0.0, "bpm": "", "key": ""}

    if HAVE_MUTAGEN:
        try:
            audio = mutagen.File(path, easy=True)
            if audio is not None:
                def first(k):
                    try:
                        v = audio.get(k)
                    except Exception:
                        return ""
                    return str(v[0]).strip() if v else ""

                info["title"] = first("title") or info["title"]
                info["artist"] = first("artist") or info["artist"]
                info["album"] = first("album") or info["album"]
                info["genre"] = first("genre")
                try:
                    info["duration"] = float(audio.info.length)
                except Exception:
                    pass
        except Exception:
            pass
        if path.lower().endswith(".mp3"):
            try:
                tags = ID3(path)
                if "TBPM" in tags:
                    info["bpm"] = str(tags["TBPM"]).split(".")[0].strip()
                if "TKEY" in tags:
                    info["key"] = str(tags["TKEY"]).strip()
            except Exception:
                pass

    if cfg:
        cached = cfg.get("analysis", {}).get(_cache_key(path), {})
        info["bpm"] = info["bpm"] or str(cached.get("bpm", ""))
        info["key"] = info["key"] or cached.get("key", "")
    if not str(info["bpm"]).isdigit():
        info["bpm"] = ""
    return info


def write_genre(path, genre):
    if not HAVE_MUTAGEN:
        raise RuntimeError("mutagen no está instalado")
    if path.lower().endswith(".mp3"):
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.delall("TCON")
        tags.add(TCON(encoding=3, text=[genre]))
        tags.save(path, v2_version=3)
    else:
        audio = mutagen.File(path, easy=True)
        if audio is None:
            raise ValueError("Formato no compatible con etiquetas")
        if audio.tags is None:
            audio.add_tags()
        audio["genre"] = [genre]
        audio.save()


def write_analysis(cfg, path, bpm, key):
    cfg["analysis"][_cache_key(path)] = {"bpm": bpm, "key": key}
    if HAVE_MUTAGEN and path.lower().endswith(".mp3"):
        try:
            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                tags = ID3()
            tags.delall("TBPM")
            tags.delall("TKEY")
            tags.add(TBPM(encoding=3, text=[str(bpm)]))
            tags.add(TKEY(encoding=3, text=[key]))
            tags.save(path, v2_version=3)
        except Exception:
            pass


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            pass


def pill(theme, text, color):
    return ft.Container(
        content=ft.Text(text, size=11, color=theme["text_primary"], weight=ft.FontWeight.BOLD),
        padding=ft.padding.symmetric(horizontal=8, vertical=2),
        bgcolor=ft.Colors.with_opacity(0.18, color), border_radius=10,
    )


def track_chips(theme, t):
    cam = camelot(t.get("key", ""))
    chips = []
    if t.get("bpm"):
        chips.append(pill(theme, f"{t['bpm']} BPM", theme["accent"]))
    if t.get("key"):
        chips.append(pill(theme, f"{t['key']} · {cam}" if cam else t["key"], theme["warn"]))
    if t.get("duration"):
        chips.append(pill(theme, fmt_time(t["duration"]), theme["text_secondary"]))
    if t.get("genre"):
        chips.append(pill(theme, t["genre"], theme["dark_accent"]))
    return chips


def build_laselecta_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("LaSelecta")
    desktop = is_desktop(page)
    cfg = get_cfg(desktop)
    inject_tool_paths()

    state = {"alive": True, "scanned": False, "analyzing": False, "analysis_cancel": False}
    lib = {"tracks": [], "shown": [], "sort": "title", "asc": True, "filter": ""}
    player = get_player(page)
    lib_buttons, pl_buttons = {}, {}
    pick = {"mode": "output"}
    export_ctx = {}

    have_ffmpeg = shutil.which("ffmpeg") is not None
    have_librosa = importlib.util.find_spec("librosa") is not None

    # ============================================================ DESCARGAS
    url_state = {"v": ""}
    url_field = field(theme, "Pega enlace de YouTube, Spotify o SoundCloud...", text_size=14,
                      border=ft.InputBorder.NONE, filled=True, bgcolor=theme["surface_bg"])
    url_box = ft.Container(url_field, border=ft.border.all(2, theme["border_color"]), border_radius=8)
    platform_text = ft.Text("", size=12, color=theme["text_secondary"])

    def on_url_change(e):
        url_state["v"] = e.data if isinstance(e.data, str) else (url_field.value or "")
        p = detect_platform(url_state["v"])
        url_box.border = ft.border.all(2, PLATFORM_COLORS.get(p, theme["border_color"]))
        names = {"youtube": "YouTube detectado", "soundcloud": "SoundCloud detectado",
                 "spotify": "Spotify detectado"}
        platform_text.value = names.get(p, "")
        _upd(url_box, platform_text)

    url_field.on_change = on_url_change

    def on_quality_change(e):
        cfg["quality"] = quality_dd.value
        ds.save_data()

    quality_dd = ft.Dropdown(
        options=[ft.dropdown.Option(key=qv, text=f"{qv} kbps") for qv in ("128", "192", "320")],
        value=cfg["quality"], width=140, content_padding=8, bgcolor=theme["dropdown_bg"],
        color=theme["text_primary"], border_color=theme["border_color"], on_change=on_quality_change)
    full_playlist_sw = ft.Switch(label="Descargar lista de reproducción completa", value=False,
                                 active_color=theme["accent"],
                                 label_style=ft.TextStyle(size=13, color=theme["text_primary"]))

    out_label = ft.Text(f"Guardando en: {cfg['output_dir']}", size=12, color=theme["text_secondary"])
    cookie_text = ft.Text("", size=12, weight=ft.FontWeight.BOLD)
    ffmpeg_text = ft.Text(
        "ffmpeg detectado: se convierte a MP3" if have_ffmpeg
        else "Sin ffmpeg: se guarda en el formato original.", size=12,
        color=theme["ok"] if have_ffmpeg else theme["warn"])
    if cookie_file():
        cookie_text.value = "🟢 Cookies activas (modo privado)"
        cookie_text.color = theme["ok"]
    else:
        cookie_text.value = "⚪ Sin cookies (modo público)"
        cookie_text.color = theme["text_secondary"]

    progress_bar = ft.ProgressBar(value=0, color=BLUE, bgcolor=ft.Colors.with_opacity(0.15, BLUE), bar_height=10)
    progress_text = ft.Text("", size=12, color=theme["text_secondary"])
    log_list = ft.ListView(spacing=2, auto_scroll=True, padding=8)
    log_box = ft.Container(log_list, height=260, bgcolor=theme["surface_bg"], border_radius=8,
                           border=ft.border.all(1, theme["border_color"]))

    def log(msg, color=None):
        log_list.controls.append(ft.Text(msg, size=13, color=color or theme["ok"],
                                         font_family="monospace", selectable=True))
        if len(log_list.controls) > 300:
            del log_list.controls[:50]
        _upd(log_list)

    def set_progress(frac, text=None, color=None):
        progress_bar.value = frac
        if color:
            progress_bar.color = color
            progress_bar.bgcolor = ft.Colors.with_opacity(0.15, color)
        if text is not None:
            progress_text.value = text
        _upd(progress_bar, progress_text)

    download_btn = btn(theme, "INICIAR DESCARGA", ft.Icons.CLOUD_DOWNLOAD, None, height=44)
    cancel_btn = btn(theme, "Cancelar", ft.Icons.CANCEL, None, bgcolor=theme["danger"], height=44, visible=False)

    def set_running(flag):
        download_btn.disabled = flag
        cancel_btn.visible = flag
        _upd(download_btn, cancel_btn)

    def worker(url, platform, out_dir, quality, full_playlist):
        result = "error"
        try:
            import yt_dlp
            convert = shutil.which("ffmpeg") is not None
            cookies = cookie_file() if platform == "youtube" else ""
            noplaylist = (platform == "youtube") and not full_playlist
            outtmpl = os.path.join(out_dir, "%(title)s.%(ext)s")
            opts = {
                "format": "bestaudio/best" if convert else "bestaudio[ext=m4a]/bestaudio/best",
                "noplaylist": noplaylist, "outtmpl": outtmpl, "quiet": True, "no_warnings": True,
            }
            if convert:
                opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality}]
            if cookies:
                opts["cookiefile"] = cookies
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            result = "ok"
        except Exception as ex:
            log(f"❌ Error: {ex}", theme["danger"])
        finally:
            _DL.update(running=False, cancel=False, proc=None)
            set_running(False)
            if result == "ok":
                set_progress(1.0, "✔ Completado", theme["ok"])
                log("✨ Descarga completada con éxito.\n")
                if state["alive"] and cfg["library_dir"] == out_dir:
                    scan_library()

    def start_download(e=None):
        if _DL["running"]:
            return
        url = (url_field.value or url_state["v"] or "").strip()
        platform = detect_platform(url)
        if not url or platform is None:
            snack(page, "Introduce un enlace válido de YouTube, Spotify o SoundCloud.")
            return
        out_dir = cfg["output_dir"]
        ds.ensure_folder(out_dir)
        _DL.update(running=True, cancel=False)
        set_progress(0, "Iniciando...", BLUE)
        set_running(True)
        threading.Thread(target=worker, args=(url, platform, out_dir, quality_dd.value, full_playlist_sw.value),
                         daemon=True).start()

    download_btn.on_click = start_download
    url_field.on_submit = start_download

    # ============================================================ SELECTOR DE CARPETAS
    def on_picker_result(e: ft.FilePickerResultEvent):
        if not e.path:
            return
        if pick["mode"] == "export":
            ext = export_ctx["ext"]
            dest = e.path if e.path.lower().endswith("." + ext) else f"{e.path}.{ext}"
            do_export(export_ctx["fmt"], dest, export_ctx["tracks"])
        elif pick["mode"] == "output":
            cfg["output_dir"] = e.path
            out_label.value = f"Guardando en: {e.path}"
            _upd(out_label)
            ds.save_data()
        elif pick["mode"] == "sync_dest":
            cfg["sync_dest_dir"] = e.path
            sync_dest_text.value = e.path
            _upd(sync_dest_text)
            ds.save_data()
            render_sync()
        else:
            cfg["library_dir"] = e.path
            lib_folder_text.value = e.path
            _upd(lib_folder_text)
            ds.save_data()
            scan_library()

    file_picker.on_result = on_picker_result

    def pick_output(e):
        pick["mode"] = "output"
        file_picker.get_directory_path(dialog_title="Carpeta de salida")

    def pick_library(e):
        pick["mode"] = "library"
        file_picker.get_directory_path(dialog_title="Carpeta de biblioteca principal")

    def pick_sync_dest(e):
        pick["mode"] = "sync_dest"
        file_picker.get_directory_path(dialog_title="Destino de directo (USB / Disco Externo)")

    # ============================================================ REPRODUCTOR GLOBAL
    list_view = ft.ListView(expand=True, spacing=6, padding=4)
    pl_list = ft.ListView(expand=True, spacing=6, padding=4)

    def refresh_play_icons():
        current = player.current_path
        for buttons in (lib_buttons, pl_buttons):
            for path, group in buttons.items():
                icon = ft.Icons.PAUSE_CIRCLE if (player.playing and path == current) else ft.Icons.PLAY_CIRCLE
                for b in group:
                    b.icon = icon
        _upd(list_view, pl_list)

    remove_listener = player.add_listener(refresh_play_icons)

    # ============================================================ BIBLIOTECA
    count_text = ft.Text("", size=12, color=theme["text_secondary"])
    lib_folder_text = ft.Text(cfg["library_dir"], size=11, color=theme["text_secondary"], max_lines=1,
                              overflow=ft.TextOverflow.ELLIPSIS)
    analysis_text = ft.Text("", size=12, color=theme["accent"])
    analysis_bar = ft.ProgressBar(value=0, color=theme["accent"], bar_height=6, visible=False)

    def track_row(t, index):
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=34,
                               on_click=lambda e: player.play(t, lib["shown"], "Biblioteca", index))
        lib_buttons.setdefault(t["path"], []).append(play_b)
        chips = track_chips(theme, t)
        items = [
            ft.PopupMenuItem(text="Añadir a tracklist", icon=ft.Icons.PLAYLIST_ADD,
                             on_click=lambda e: pick_playlist_dialog([t])),
            ft.PopupMenuItem(text="Editar género", icon=ft.Icons.EDIT, on_click=lambda e: edit_genre(t)),
        ]
        return ft.Container(
            content=ft.Row([
                play_b,
                ft.Column([
                    ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(t["artist"], size=12, color=theme["text_secondary"], max_lines=1),
                    ft.Row(chips, wrap=True, spacing=6) if chips else ft.Container(height=0),
                ], spacing=2, expand=True),
                ft.PopupMenuButton(items=items, icon=ft.Icons.MORE_VERT),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=6, bgcolor=theme["card_bg"], border_radius=8,
            border=ft.border.all(1, theme["border_color"]),
        )

    def render_library():
        shown = sort_tracks(filter_tracks(lib["tracks"], lib["filter"]), lib["sort"], lib["asc"])
        lib["shown"] = shown
        list_view.controls.clear()
        lib_buttons.clear()
        for i, t in enumerate(shown):
            list_view.controls.append(track_row(t, i))
        count_text.value = f"{len(shown)} / {len(lib['tracks'])} pistas"
        refresh_play_icons()
        _upd(list_view, count_text)

    def _scan(folder):
        try:
            tracks = []
            for root, _dirs, files in os.walk(folder):
                for f in sorted(files):
                    if f.lower().endswith(AUDIO_EXTS):
                        tracks.append(read_track_info(os.path.join(root, f), cfg))
            lib["tracks"] = tracks
        except Exception:
            lib["tracks"] = []
        render_library()

    def scan_library(e=None):
        folder = cfg["library_dir"]
        state["scanned"] = True
        if not os.path.isdir(folder):
            lib["tracks"] = []
            render_library()
            return
        threading.Thread(target=_scan, args=(folder,), daemon=True).start()

    search_field = field(theme, "Buscar...", text_size=13, width=300, prefix_icon=ft.Icons.SEARCH,
                         on_change=lambda e: (lib.update(filter=search_field.value), render_library()))
    sort_dd = ft.Dropdown(options=[ft.dropdown.Option(k, v) for k, v in SORT_OPTIONS], value="title", width=190,
                          on_change=lambda e: (lib.update(sort=sort_dd.value), render_library()))

    def edit_genre(t):
        genre_in = field(theme, "Género...", value=t["genre"], autofocus=True)
        def ok():
            g = (genre_in.value or "").strip()
            write_genre(t["path"], g)
            t["genre"] = g
            render_library()
        form_dialog(page, theme, f"Editar género: {t['title']}", [genre_in], "Guardar", ok)

    # ============================================================ TRACKLIST
    pl_info = ft.Text("", size=12, color=theme["text_secondary"])
    pl_dd = ft.Dropdown(options=[], width=260, content_padding=8, bgcolor=theme["dropdown_bg"],
                        color=theme["text_primary"], border_color=theme["border_color"])

    def active_playlist():
        pls = tl.get_playlists(cfg)
        p = tl.find_playlist(cfg, cfg.get("active_playlist"))
        if p is None and pls:
            p = pls[0]
            cfg["active_playlist"] = p["id"]
        return p

    def refresh_playlist_dd():
        pls = tl.get_playlists(cfg)
        pl_dd.options = [ft.dropdown.Option(key=p["id"], text=f"{p['name']} ({len(p['tracks'])})") for p in pls]
        p = active_playlist()
        pl_dd.value = p["id"] if p else None
        _upd(pl_dd)

    pl_dd.on_change = lambda e: (cfg.update(active_playlist=pl_dd.value), ds.save_data(), render_playlist(), render_sync())

    def runtime_tracks(playlist):
        index = {_cache_key(t["path"]): t for t in lib["tracks"]}
        out = []
        for e in playlist["tracks"]:
            live = index.get(e["path"], {})
            t = {"path": ds.resolve_path(e["path"]), "file": os.path.basename(e["path"]),
                 "title": live.get("title") or e.get("title") or os.path.basename(e["path"]),
                 "artist": live.get("artist") or e.get("artist") or "Desconocido",
                 "album": live.get("album") or e.get("album", ""),
                 "genre": live.get("genre") or e.get("genre", ""),
                 "duration": live.get("duration") or e.get("duration", 0.0),
                 "bpm": live.get("bpm") or e.get("bpm", ""),
                 "key": live.get("key") or e.get("key", "")}
            t["missing"] = not t["path"]
            out.append(t)
        return out

    def playlist_row(i, last, t, playlist):
        missing = t["missing"]
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=34, disabled=missing,
                               on_click=lambda e: player.play(t, runtime_tracks(playlist), f"Tracklist: {playlist['name']}", i))
        if not missing:
            pl_buttons.setdefault(t["path"], []).append(play_b)
        return ft.Container(
            content=ft.Row([
                ft.Text(f"{i + 1}", size=12, color=theme["text_secondary"], width=24),
                play_b,
                ft.Column([
                    ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
                    ft.Text("⚠️ Archivo no encontrado" if missing else t["artist"], size=12,
                            color=theme["danger"] if missing else theme["text_secondary"]),
                ], spacing=2, expand=True),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=6, bgcolor=theme["card_bg"], border_radius=8, border=ft.border.all(1, theme["border_color"]),
        )

    def render_playlist():
        pl_list.controls.clear()
        pl_buttons.clear()
        p = active_playlist()
        if p is None:
            pl_info.value = "No hay tracklists creadas."
        else:
            tracks = runtime_tracks(p)
            pl_info.value = f"{len(tracks)} temas · {tl.fmt_hms(tl.total_duration(tracks))}"
            for i, t in enumerate(tracks):
                pl_list.controls.append(playlist_row(i, i == len(tracks) - 1, t, p))
        refresh_play_icons()
        _upd(pl_list, pl_info)

    def pick_playlist_dialog(tracks):
        pls = tl.get_playlists(cfg)
        options = [ft.dropdown.Option(key=p["id"], text=p["name"]) for p in pls]
        options.append(ft.dropdown.Option(key="__new__", text="➕ Nueva tracklist..."))
        dd = ft.Dropdown(options=options, value=options[0].key if options else "__new__",
                         bgcolor=theme["dropdown_bg"], color=theme["text_primary"])
        name_in = field(theme, "Nombre de la tracklist", visible=not options or dd.value == "__new__")

        def ok():
            if dd.value == "__new__":
                p = tl.create_playlist(cfg, (name_in.value or "Nueva").strip())
            else:
                p = tl.find_playlist(cfg, dd.value)
            tl.add_tracks(p, tracks)
            ds.save_data()
            refresh_playlist_dd()
            render_playlist()
            render_sync()
            snack(page, f"Añadido a «{p['name']}»")
        form_dialog(page, theme, "Añadir a tracklist", [dd, name_in], "Añadir", ok)

    # ============================================================ GIG SYNC (Sincronización de Directos)
    sync_list = ft.ListView(expand=True, spacing=6, padding=4)
    sync_dest_text = ft.Text(cfg["sync_dest_dir"] or "No configurado (Selecciona USB/Disco)", size=11,
                             color=theme["text_secondary"] if cfg["sync_dest_dir"] else theme["warn"])
    sync_status_text = ft.Text("", size=12, color=theme["accent"])
    sync_pl_dd = ft.Dropdown(options=[], width=260, content_padding=8, bgcolor=theme["dropdown_bg"],
                             color=theme["text_primary"], border_color=theme["border_color"],
                             hint_text="Selecciona Tracklist para sincronizar")

    def refresh_sync_dd():
        pls = tl.get_playlists(cfg)
        sync_pl_dd.options = [ft.dropdown.Option(key=p["id"], text=f"{p['name']} ({len(p['tracks'])})") for p in pls]
        p = active_playlist()
        if p and not sync_pl_dd.value:
            sync_pl_dd.value = p["id"]
        _upd(sync_pl_dd)

    def render_sync(e=None):
        sync_list.controls.clear()
        dest_dir = cfg["sync_dest_dir"]
        p_id = sync_pl_dd.value
        p = tl.find_playlist(cfg, p_id) if p_id else active_playlist()

        if not dest_dir or not os.path.isdir(dest_dir):
            sync_status_text.value = "⚠️ Configura una carpeta de destino válida (USB / Disco Externo)."
            sync_list.controls.append(ft.Text("Define el disco externo arriba para iniciar la comparación.", size=12, italic=True, color=theme["text_secondary"]))
            _upd(sync_list, sync_status_text)
            return

        if not p or not p["tracks"]:
            sync_status_text.value = "Selecciona una tracklist con temas."
            sync_list.controls.append(ft.Text("La tracklist seleccionada está vacía.", size=12, italic=True, color=theme["text_secondary"]))
            _upd(sync_list, sync_status_text)
            return

        tracks = runtime_tracks(p)
        missing_count = 0
        ok_count = 0

        for t in tracks:
            src_path = t["path"]
            filename = t["file"]
            dest_path = os.path.join(dest_dir, filename)
            exists_in_usb = os.path.isfile(dest_path)

            if exists_in_usb:
                ok_count += 1
                status_chip = pill(theme, "🟢 En USB / Actualizado", theme["ok"])
            else:
                missing_count += 1
                status_chip = pill(theme, "🟡 Falta en el USB", theme["warn"])

            sync_list.controls.append(
                ft.Container(
                    content=ft.Row([
                        ft.Column([
                            ft.Text(t["title"], size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
                            ft.Text(f"{t['artist']} · {filename}", size=11, color=theme["text_secondary"]),
                        ], spacing=2, expand=True),
                        status_chip,
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    padding=6, bgcolor=theme["card_bg"], border_radius=8,
                    border=ft.border.all(1, theme["border_color"]),
                )
            )

        sync_status_text.value = f"Estado Gig Sync: {ok_count} en USB, {missing_count} pendientes de copiar."
        _upd(sync_list, sync_status_text)

    sync_pl_dd.on_change = render_sync

    def execute_sync(e=None):
        dest_dir = cfg["sync_dest_dir"]
        p_id = sync_pl_dd.value
        p = tl.find_playlist(cfg, p_id) if p_id else active_playlist()

        if not dest_dir or not os.path.isdir(dest_dir):
            snack(page, "Selecciona una carpeta de destino válida para el USB.")
            return
        if not p or not p["tracks"]:
            snack(page, "No hay temas en la tracklist seleccionada.")
            return

        tracks = runtime_tracks(p)
        copied = 0
        errors = 0

        for t in tracks:
            src_path = t["path"]
            if not src_path or not os.path.isfile(src_path):
                continue
            dest_path = os.path.join(dest_dir, t["file"])
            if not os.path.isfile(dest_path):
                try:
                    shutil.copy2(src_path, dest_path)
                    copied += 1
                except OSError:
                    errors += 1

        render_sync()
        snack(page, f"Sincronización completada: {copied} archivos copiados al USB" + (f" ({errors} errores)" if errors else ""))

    # ============================================================ MONTAJE DE VISTAS
    downloads_tab = ft.Container(
        content=ft.Column([url_box, platform_text, full_playlist_sw, quality_dd, out_label, cookie_text,
                           ffmpeg_text, ft.Row([download_btn, cancel_btn]), progress_bar, progress_text, log_box],
                          spacing=10, scroll=ft.ScrollMode.AUTO), padding=15, expand=True)

    library_tab = ft.Container(
        content=ft.Column([
            ft.Row([btn(theme, "Cargar carpeta", ft.Icons.FOLDER_OPEN, pick_library, visible=desktop),
                    btn(theme, "Refrescar", ft.Icons.REFRESH, scan_library)], spacing=8),
            ft.Row([search_field, sort_dd], spacing=8), lib_folder_text, count_text, analysis_bar, list_view,
        ], spacing=8), padding=15, expand=True)

    tracklist_tab = ft.Container(
        content=ft.Column([
            ft.Row([pl_dd, btn(theme, "Nueva", ft.Icons.ADD, lambda _: new_playlist_dialog())], spacing=8),
            ft.Row([btn(theme, "Añadir temas", ft.Icons.PLAYLIST_ADD, lambda _: add_tracks_dialog()),
                    btn(theme, "Reproducir", ft.Icons.PLAY_ARROW, lambda _: play_playlist(0))], spacing=8),
            pl_info, pl_list,
        ], spacing=8), padding=15, expand=True)

    gig_sync_tab = ft.Container(
        content=ft.Column([
            ft.Text("Sincronización de Directos (Gig Sync)", size=16, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
            ft.Text("Compara tu biblioteca principal contra tu disco externo o portátil de bolos filtrando por Tracklist.", size=12, color=theme["text_secondary"]),
            ft.Divider(height=10, color=theme["border_color"]),
            ft.Row([
                sync_pl_dd,
                btn(theme, "Destino USB / Disco", ft.Icons.USB, pick_sync_dest, bgcolor=theme["neutral_btn"]),
                btn(theme, "Sincronizar Tracklist", ft.Icons.SYNC, execute_sync, bgcolor=theme["accent"]),
            ], wrap=True, spacing=8),
            ft.Row([ft.Text("Ruta Destino:", size=11, weight=ft.FontWeight.BOLD, color=theme["text_secondary"]), sync_dest_text], wrap=True),
            sync_status_text,
            ft.Divider(height=5, color=theme["border_color"]),
            sync_list,
        ], spacing=10, expand=True), padding=15, expand=True,
    )

    def on_tab_change(e):
        idx = e.control.selected_index
        if idx in (1, 2, 3) and not state["scanned"]:
            scan_library()
        if idx == 2:
            render_playlist()
        if idx == 3:
            refresh_sync_dd()
            render_sync()

    tabs = ft.Tabs(
        selected_index=0, animation_duration=200, expand=True, on_change=on_tab_change,
        indicator_color=theme["accent"], label_color=theme["accent"],
        unselected_label_color=theme["text_secondary"],
        tabs=[
            ft.Tab(text="Descargas", icon=ft.Icons.CLOUD_DOWNLOAD, content=downloads_tab),
            ft.Tab(text="Biblioteca", icon=ft.Icons.LIBRARY_MUSIC, content=library_tab),
            ft.Tab(text="Tracklist", icon=ft.Icons.QUEUE_MUSIC, content=tracklist_tab),
            ft.Tab(text="Gig Sync", icon=ft.Icons.USB, content=gig_sync_tab),
        ],
    )

    log("🎧 LaSelecta lista.", theme["text_secondary"])
    refresh_playlist_dd()
    render_playlist()
    refresh_sync_dd()

    register_cleanup(page, lambda: state.update(alive=False))

    return ft.View(
        route="/laselecta", bgcolor=theme["bg_main"], padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - LaSelecta (Beats, Descargas & Gig Sync)"),
        controls=[ft.Container(content=tabs, expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]))],
    )