"""
ArtistOS - LaSelecta (Beats & Descargas & Gig Sync)

Pestañas:
  1. Descargas   - YouTube / SoundCloud / Spotify (yt-dlp).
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
from modules import spotify_match as sm
from modules import applog
from modules import i18n
from modules.player import get_player
from modules.musickeys import camelot, detect_key  # noqa: F401
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    is_desktop, open_with_system, register_cleanup, snack,
    btn, field, build_appbar, form_dialog, confirm_dialog,
)

_log = applog.get_logger("laselecta")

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
        return s.lower() if s else None        # sin dato: al final, en cualquier sentido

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


def artist_label(artist):
    """El artista tal como se enseña: si no se conoce, el texto traducido (nunca se guarda)."""
    return artist or i18n.t("common.unknown_artist")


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


def write_analysis(cfg, path, bpm, key, duration=None, tag=True):
    entry = dict(cfg["analysis"].get(_cache_key(path), {}))
    entry.update(bpm=bpm, key=key)
    if duration:
        entry["duration"] = round(float(duration), 2)
    cfg["analysis"][_cache_key(path)] = entry
    if tag and HAVE_MUTAGEN and path.lower().endswith(".mp3"):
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
            _log.warning("No se pudieron escribir las etiquetas BPM/tonalidad en %s", path, exc_info=True)


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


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
                 "spotify": "Spotify detectado: se buscarán versiones en YouTube para que elijas"}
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
            _log.warning("Falló la descarga", exc_info=True)
            log(f"❌ Error: {ex}", theme["danger"])
        finally:
            _DL.update(running=False, cancel=False, proc=None)
            set_running(False)
            if result == "ok":
                set_progress(1.0, "✔ Completado", theme["ok"])
                log("✨ Descarga completada con éxito.\n")
                if state["alive"] and cfg["library_dir"] == out_dir:
                    scan_library()

    def begin_download(url, platform, full_playlist):
        out_dir = cfg["output_dir"]
        ds.ensure_folder(out_dir)
        _DL.update(running=True, cancel=False)
        set_progress(0, "Iniciando...", BLUE)
        set_running(True)
        threading.Thread(target=worker, args=(url, platform, out_dir, quality_dd.value, full_playlist),
                         daemon=True).start()

    # ---- Spotify: su audio lleva DRM y no se descarga; se lee la ficha de la canción y el usuario
    # elige entre versiones de YouTube (modules/spotify_match.py puntúa duración, canal y título)
    cand_title = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"])
    cand_list = ft.Column([], spacing=2)
    cand_box = ft.Container(
        ft.Column([cand_title, cand_list], spacing=6), visible=False, padding=10, border_radius=8,
        border=ft.border.all(2, PLATFORM_COLORS["spotify"]), bgcolor=theme["surface_bg"])

    def hide_candidates():
        cand_box.visible = False
        cand_list.controls = []
        _upd(cand_box)

    def choose_candidate(url):
        if _DL["running"]:
            return
        hide_candidates()
        begin_download(url, "youtube", False)

    def candidate_tile(c):
        entry = c["entry"]
        diff = "" if c["delta"] is None else ("misma duración" if c["delta"] == 0 else f"{c['delta']} s de diferencia")
        channel = entry.get("channel") or entry.get("uploader") or "canal desconocido"
        detail = " · ".join(p for p in (channel, fmt_time(entry.get("duration")) if entry.get("duration") else "", diff) if p)
        if c["best"]:
            detail = "Recomendada · " + detail
        return ft.ListTile(
            dense=True, on_click=lambda e, u=sm.watch_url(entry): choose_candidate(u),
            leading=ft.Icon(ft.Icons.CHECK_CIRCLE if c["best"] else (ft.Icons.HELP_OUTLINE if c["good"] else ft.Icons.WARNING_AMBER),
                            color=theme["ok"] if c["good"] else theme["warn"]),
            title=ft.Text(entry.get("title", ""), size=13, color=theme["text_primary"], max_lines=2,
                          overflow=ft.TextOverflow.ELLIPSIS,
                          weight=ft.FontWeight.BOLD if c["best"] else ft.FontWeight.NORMAL),
            subtitle=ft.Text(detail, size=11, color=theme["text_secondary"], max_lines=1,
                             overflow=ft.TextOverflow.ELLIPSIS))

    def show_candidates(info, ranked):
        dur = f" ({fmt_time(info['duration'])})" if info.get("duration") else ""
        head = f"Spotify: {info.get('artist', '')} — {info.get('title', '')}{dur}"
        if any(c["best"] for c in ranked):
            cand_title.value = head + ". Elige la versión que quieres descargar:"
        else:
            cand_title.value = head + ". Ninguna coincide con seguridad en duración: revisa antes de elegir."
        cand_list.controls = [candidate_tile(c) for c in ranked]
        cand_box.visible = True
        _upd(cand_title, cand_list, cand_box)

    def lookup_spotify(url):
        if state.get("looking"):
            return
        state["looking"] = True
        hide_candidates()
        download_btn.disabled = True
        set_progress(0, "Leyendo la canción de Spotify y buscando versiones en YouTube...", BLUE)
        _upd(download_btn)

        def run():
            try:
                info, ranked = sm.find_candidates(url)
                if not state["alive"]:
                    return
                if not ranked:
                    log("❌ No se encontró ninguna versión en YouTube.", theme["danger"])
                    set_progress(0, "")
                else:
                    set_progress(0, "Elige una versión en la lista.")
                    show_candidates(info, ranked)
            except ValueError as ex:
                log(f"❌ {ex}", theme["danger"])
                set_progress(0, "")
            except Exception as ex:
                _log.warning("Falló la búsqueda de candidatos de Spotify", exc_info=True)
                log(f"❌ Error: {ex}", theme["danger"])
                set_progress(0, "")
            finally:
                state["looking"] = False
                download_btn.disabled = False
                _upd(download_btn)
        threading.Thread(target=run, daemon=True).start()

    def start_download(e=None):
        if _DL["running"]:
            return
        url = (url_field.value or url_state["v"] or "").strip()
        platform = detect_platform(url)
        if not url or platform is None:
            snack(page, "Introduce un enlace válido de YouTube, Spotify o SoundCloud.")
            return
        if platform == "spotify":
            lookup_spotify(url)
            return
        hide_candidates()
        begin_download(url, platform, full_playlist_sw.value)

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
    register_cleanup(page, remove_listener)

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
                    ft.Text(artist_label(t["artist"]), size=12, color=theme["text_secondary"], max_lines=1),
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
            _log.warning("Falló el escaneo de la biblioteca en %s", folder, exc_info=True)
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

    # ---- Análisis de BPM / tonalidad / duración (hilo aparte, cancelable, con caché en el JSON)
    analysis_text.visible = False
    analyze_btn = btn(theme, "Analizar BPM y tonalidad", ft.Icons.GRAPHIC_EQ, None)
    cancel_analysis_btn = btn(theme, "Cancelar", ft.Icons.CANCEL, None, bgcolor=theme["danger"], visible=False)
    if not have_librosa:
        analyze_btn.disabled = True
        analyze_btn.tooltip = "Requiere librosa (escritorio): pip install librosa"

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
                write_analysis(cfg, t["path"], int(bpm), key, duration, tag=need_tags)
                t["duration"], t["bpm"], t["key"] = duration, str(bpm), key
                done += 1
            except Exception:
                _log.warning("Falló el análisis de %s", t.get("path"), exc_info=True)
                failed += 1
        try:
            ds.save_data()
        except OSError:
            pass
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
        todo = [t for t in lib["shown"] if not (t["bpm"] and t["key"] and t["duration"])]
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
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=34, disabled=missing,
                               tooltip="Reproducir desde aquí",
                               on_click=lambda e: player.play(t, runtime_tracks(playlist),
                                                              f"Tracklist: {playlist['name']}", i))
        if not missing:
            pl_buttons.setdefault(t["path"], []).append(play_b)
        chips = track_chips(theme, t)

        def move(delta):
            if tl.move_entry(playlist, i, delta):
                ds.save_data()
                render_playlist()

        def remove():
            tl.remove_entry(playlist, i)
            ds.save_data()
            sync_tracklist_views()

        return ft.Container(
            content=ft.Row([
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
                    ft.Row(chips, wrap=True, spacing=6, run_spacing=4) if chips else ft.Container(height=0),
                ], spacing=2, expand=True),
                ft.IconButton(ft.Icons.ARROW_UPWARD, icon_size=18, disabled=(i == 0), tooltip="Subir",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(-1)),
                ft.IconButton(ft.Icons.ARROW_DOWNWARD, icon_size=18, disabled=last, tooltip="Bajar",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(1)),
                ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip="Quitar de la tracklist",
                              icon_color=theme["danger"], on_click=lambda e: remove()),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
            padding=6, bgcolor=theme["card_bg"], border_radius=8, border=ft.border.all(1, theme["border_color"]),
        )

    def render_playlist():
        pl_list.controls.clear()
        pl_buttons.clear()
        p = active_playlist()
        if p is None:
            pl_info.value = "No hay tracklists creadas."
            pl_list.controls.append(ft.Text("Pulsa «Nueva» para crear la primera tracklist.", size=12,
                                            italic=True, color=theme["text_secondary"]))
        else:
            tracks = runtime_tracks(p)
            n_missing = sum(1 for t in tracks if t["missing"])
            pl_info.value = (f"{len(tracks)} temas · {tl.fmt_hms(tl.total_duration(tracks))}"
                             + (f" · ⚠️ {n_missing} sin archivo" if n_missing else ""))
            if not tracks:
                pl_list.controls.append(ft.Text("Lista vacía. Usa «Añadir temas» o el menú ⋮ de la biblioteca.",
                                                size=12, italic=True, color=theme["text_secondary"]))
            for i, t in enumerate(tracks):
                pl_list.controls.append(playlist_row(i, i == len(tracks) - 1, t, p))
        refresh_play_icons()
        _upd(pl_list, pl_info)

    def sync_tracklist_views():
        """Tras cualquier cambio en las tracklists: selector, lista y panel Gig Sync quedan coherentes."""
        refresh_playlist_dd()
        render_playlist()
        refresh_sync_dd()
        render_sync()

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
            p = tl.create_playlist(cfg, name)
            cfg["active_playlist"] = p["id"]
            ds.save_data()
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
            ds.save_data()
            sync_tracklist_views()

        form_dialog(page, theme, "Renombrar tracklist", [name_in], "Guardar", ok)

    def delete_playlist(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "No hay ninguna tracklist seleccionada.")
            return

        def do_delete():
            tl.get_playlists(cfg).remove(p)
            cfg["active_playlist"] = None  # active_playlist() elegirá la primera que quede
            ds.save_data()
            sync_tracklist_views()

        confirm_dialog(page, theme, "Eliminar tracklist",
                       f"¿Eliminar «{p['name']}»? Los archivos de música no se borran.", do_delete)

    def add_tracks_dialog(e=None):
        p = active_playlist()
        if p is None:
            snack(page, "Crea primero una tracklist con «Nueva».")
            return
        if not state["scanned"] and os.path.isdir(cfg["library_dir"]):
            state["scanned"] = True
            _scan(cfg["library_dir"])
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

        def build(e=None):
            rows.controls.clear()
            visible[:] = sort_tracks(filter_tracks(lib["tracks"], search.value), "title", True)[:250]
            for t in visible:
                label = f"{t['artist']} — {t['title']}" if t["artist"] else t["title"]
                extra = " · ".join(x for x in (f"{t['bpm']} BPM" if t["bpm"] else "", t["key"]) if x)
                rows.controls.append(ft.Checkbox(
                    label=label + (f"   [{extra}]" if extra else ""), value=t["path"] in selected,
                    label_style=ft.TextStyle(size=12, color=theme["text_primary"]),
                    on_change=lambda ev, pth=t["path"]: toggle(pth, ev.control.value)))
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
            ds.save_data()
            sync_tracklist_views()
            snack(page, f"{added} temas añadidos" + (f" ({skipped} ya estaban)" if skipped else ""))

        form_dialog(page, theme, f"Añadir a «{p['name']}»", [
            search,
            ft.Row([sel_text, ft.TextButton("Seleccionar todo lo visible", on_click=select_visible)], wrap=True),
            ft.Container(rows, height=300, border=ft.border.all(1, theme["border_color"]), border_radius=6),
        ], "Añadir", ok, width=520)

    def do_export(fmt, dest, tracks):
        try:
            if fmt == "m3u8":
                n = tl.export_m3u8(tracks, dest)
            elif fmt == "csv":
                n = tl.export_csv(tracks, dest)
            else:
                n = tl.export_serato_crate(tracks, dest)
        except OSError as ex:
            snack(page, f"No se pudo exportar: {ex}")
            return False
        snack(page, f"Exportados {n} temas → {dest}")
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
                sub = tl.serato_subcrates_dir()
                if sub:
                    do_export(fmt, os.path.join(sub, f"{base}.crate"), tracks)
                    return None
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

        form_dialog(page, theme, f"Exportar «{p['name']}»", [fmt_dd, note], "Exportar", ok)

    def pick_playlist_dialog(tracks):
        pls = tl.get_playlists(cfg)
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
                p = tl.create_playlist(cfg, name)
            else:
                p = tl.find_playlist(cfg, dd.value)
            added, skipped = tl.add_tracks(p, tracks)
            cfg["active_playlist"] = p["id"]
            ds.save_data()
            sync_tracklist_views()
            snack(page, f"{added} añadido(s) a «{p['name']}»" + (" (ya estaba)" if skipped and not added else ""))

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
        valid = {o.key for o in sync_pl_dd.options}
        if sync_pl_dd.value not in valid:  # p. ej. se acaba de borrar la tracklist elegida
            sync_pl_dd.value = p["id"] if p else None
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
                            ft.Text(f"{artist_label(t['artist'])} · {filename}", size=11,
                                    color=theme["text_secondary"]),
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
        content=ft.Column([url_box, platform_text, cand_box, full_playlist_sw, quality_dd, out_label, cookie_text,
                           ffmpeg_text, ft.Row([download_btn, cancel_btn]), progress_bar, progress_text, log_box],
                          spacing=10, scroll=ft.ScrollMode.AUTO), padding=15, expand=True)

    library_tab = ft.Container(
        content=ft.Column([
            ft.Row([btn(theme, "Cargar carpeta", ft.Icons.FOLDER_OPEN, pick_library, visible=desktop),
                    btn(theme, "Refrescar", ft.Icons.REFRESH, scan_library),
                    analyze_btn, cancel_analysis_btn], spacing=8, run_spacing=6, wrap=True),
            ft.Row([search_field, sort_dd], spacing=8), lib_folder_text, count_text,
            analysis_text, analysis_bar, list_view,
        ], spacing=8), padding=15, expand=True)

    tracklist_tab = ft.Container(
        content=ft.Column([
            ft.Row([
                pl_dd,
                btn(theme, "Nueva", ft.Icons.ADD, new_playlist_dialog),
                ft.IconButton(ft.Icons.EDIT, icon_color=theme["text_secondary"], tooltip="Renombrar tracklist",
                              on_click=rename_playlist_dialog),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=theme["danger"], tooltip="Eliminar tracklist",
                              on_click=delete_playlist),
            ], wrap=True, spacing=8, run_spacing=6),
            ft.Row([
                btn(theme, "Añadir temas", ft.Icons.PLAYLIST_ADD, add_tracks_dialog, bgcolor=theme["neutral_btn"]),
                btn(theme, "Reproducir lista", ft.Icons.PLAY_ARROW, lambda e: play_playlist(0, restart=True)),
                btn(theme, "Exportar", ft.Icons.IOS_SHARE, export_dialog, bgcolor=theme["neutral_btn"]),
            ], wrap=True, spacing=8, run_spacing=6),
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

    def show_tab(idx):
        ds.STATE["laselecta_tab"] = idx          # solo en memoria: para volver aquí tras pasar por Ajustes
        if idx in (1, 2, 3) and not state["scanned"]:
            scan_library()
        if idx == 2:
            render_playlist()
        if idx == 3:
            refresh_sync_dd()
            render_sync()

    def on_tab_change(e):
        show_tab(e.control.selected_index)

    # Venimos de Ajustes: la misma pestaña que estabas viendo. Si no, se empieza en Descargas.
    start_tab = ds.STATE.get("laselecta_tab", 0) if ds.STATE.get("restore_view") == "/laselecta" else 0
    start_tab = start_tab if start_tab in (0, 1, 2, 3) else 0
    ds.STATE["laselecta_tab"] = start_tab
    tabs = ft.Tabs(
        selected_index=start_tab, animation_duration=200, expand=True, on_change=on_tab_change,
        indicator_color=theme["accent"], label_color=theme["accent"],
        unselected_label_color=theme["text_secondary"],
        tabs=[
            ft.Tab(text="Descargas", icon=ft.Icons.CLOUD_DOWNLOAD, content=downloads_tab),
            ft.Tab(text="Biblioteca", icon=ft.Icons.LIBRARY_MUSIC, content=library_tab),
            ft.Tab(text="Tracklist", icon=ft.Icons.QUEUE_MUSIC, content=tracklist_tab),
            ft.Tab(text="Gig Sync", icon=ft.Icons.USB, content=gig_sync_tab),
        ],
    )

    if start_tab:
        show_tab(start_tab)                      # carga lo mismo que si se hubiera tocado esa pestaña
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