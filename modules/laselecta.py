"""
ArtistOS - LaSelecta (Beats & Descargas)

Pestañas:
  1. Descargas   - YouTube / SoundCloud (yt-dlp) y Spotify (spotdl).
  2. Biblioteca  - búsqueda, orden (incl. rueda Camelot), análisis BPM/tonalidad, editor de género.
  3. Tracklist   - listas reutilizables, reproducibles y exportables (M3U8, CSV, Serato .crate).

El reproductor (con cola, anterior/siguiente) es común a las tres pestañas.
Escritorio: todo disponible. Android: biblioteca, reproductor y tracklists; descargas yt-dlp sin ffmpeg.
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
from modules.musickeys import camelot, detect_key  # noqa: F401  (detect_key se reexporta)
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    is_desktop, open_with_system, register_cleanup, snack,
    btn, field, build_appbar, form_dialog, confirm_dialog,
)

try:
    import mutagen
    from mutagen.id3 import ID3, ID3NoHeaderError, TBPM, TKEY, TCON
    HAVE_MUTAGEN = True
except ImportError:  # la app sigue funcionando, pero sin leer/escribir etiquetas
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
               "Se guarda en _Serato_/Subcrates si existe. Cierra Serato antes. Formato no verificado "
               "con Serato en esta versión: si no aparece, usa M3U8 o CSV."),
    "csv": ("CSV (Excel y otros)", "csv",
            "Incluye título, artista, BPM, tonalidad, Camelot, duración, género y ruta."),
}

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_DL = {"running": False, "cancel": False, "proc": None}  # sobrevive a cambios de vista
_PATH_DONE = False


# =============================================================== utilidades puras
def analyze_file(path, duration_hint=0.0):
    """(bpm, tonalidad) analizando ~60 s del centro del tema. Requiere librosa + numpy."""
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
    """Ordena; los temas sin valor van siempre al final. 'key' ordena por rueda Camelot."""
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


# =============================================================== configuración / archivos
def get_cfg(desktop):
    data = ds.get_data()
    cfg = data.setdefault("laselecta", {})
    if desktop:
        default_out = os.path.join(os.path.expanduser("~"), "Music", "ArtistOS", "LaSelecta")
    else:
        default_out = os.path.join(ds.BASE_DIR, "LaSelecta")
    cfg.setdefault("output_dir", default_out)
    cfg.setdefault("library_dir", cfg["output_dir"])
    cfg.setdefault("quality", "320")
    cfg.setdefault("custom_genres", [])
    cfg.setdefault("analysis", {})  # caché BPM/Key (necesaria para formatos distintos de MP3)
    cfg.setdefault("playlists", [])
    cfg.setdefault("active_playlist", None)
    return cfg


def inject_tool_paths():
    """Permite usar ffmpeg/ffprobe colocados junto al proyecto (modo portable)."""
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
        raise RuntimeError("mutagen no está instalado (pip install mutagen)")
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
            pass  # el resultado queda igualmente en la caché


def _upd(*controls):
    """update() tolerante: ignora controles que ya no están en pantalla."""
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


# =============================================================== vista
def build_laselecta_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("LaSelecta")
    desktop = is_desktop(page)
    cfg = get_cfg(desktop)
    inject_tool_paths()

    state = {"alive": True, "scanned": False, "analyzing": False, "analysis_cancel": False}
    lib = {"tracks": [], "shown": [], "sort": "title", "asc": True, "filter": ""}
    pl = {"ctl": None, "path": None, "playing": False, "dragging": False}
    q = {"items": [], "index": -1, "source": ""}  # cola de reproducción
    lib_buttons, pl_buttons = {}, {}              # ruta -> [IconButton] para sincronizar iconos
    pick = {"mode": "output"}
    export_ctx = {}

    have_ffmpeg = shutil.which("ffmpeg") is not None
    have_librosa = importlib.util.find_spec("librosa") is not None

    # ============================================================ DESCARGAS: controles
    url_state = {"v": ""}
    url_field = field(theme, "Pega enlace de YouTube, Spotify o SoundCloud...", text_size=14,
                      border=ft.InputBorder.NONE, filled=True, bgcolor=theme["surface_bg"])
    # El color de plataforma se pinta en el contenedor: así NO se reenvía el TextField durante el
    # cambio de texto y nunca se pisa lo que el usuario acaba de pegar.
    url_box = ft.Container(url_field, border=ft.border.all(2, theme["border_color"]), border_radius=8)
    platform_text = ft.Text("", size=12, color=theme["text_secondary"])

    def on_url_change(e):
        url_state["v"] = e.data if isinstance(e.data, str) else (url_field.value or "")
        p = detect_platform(url_state["v"])
        url_box.border = ft.border.all(2, PLATFORM_COLORS.get(p, theme["border_color"]))
        names = {"youtube": "YouTube detectado", "soundcloud": "SoundCloud detectado",
                 "spotify": "Spotify detectado" + ("" if desktop else " (solo en escritorio)")}
        platform_text.value = names.get(p, "")
        _upd(url_box, platform_text)

    url_field.on_change = on_url_change

    def on_quality_change(e):
        cfg["quality"] = quality_dd.value
        ds.save_data()

    quality_dd = ft.Dropdown(
        options=[ft.dropdown.Option(key=qv, text=f"{qv} kbps") for qv in ("128", "192", "320")],
        value=cfg["quality"], width=140, content_padding=8, bgcolor=theme["dropdown_bg"],
        color=theme["text_primary"], border_color=theme["border_color"], on_change=on_quality_change,
        tooltip="Solo aplica al convertir a MP3 (requiere ffmpeg)")
    full_playlist_sw = ft.Switch(label="Descargar lista de reproducción completa", value=False,
                                 active_color=theme["accent"],
                                 label_style=ft.TextStyle(size=13, color=theme["text_primary"]))

    out_label = ft.Text(f"Guardando en: {cfg['output_dir']}", size=12, color=theme["text_secondary"])
    cookie_text = ft.Text("", size=12, weight=ft.FontWeight.BOLD)
    ffmpeg_text = ft.Text(
        "ffmpeg detectado: se convierte a MP3" if have_ffmpeg
        else "Sin ffmpeg: se guarda en el formato original (m4a/webm). Coloca ffmpeg junto al proyecto para MP3.",
        size=12, color=theme["ok"] if have_ffmpeg else theme["warn"])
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

    # ============================================================ DESCARGAS: lógica
    def download_ytdlp(url, platform, out_dir, quality, full_playlist):
        try:
            import yt_dlp
        except ImportError:
            log("❌ yt-dlp no está instalado (pip install yt-dlp).", theme["danger"])
            return "error"
        convert = shutil.which("ffmpeg") is not None
        cookies = cookie_file() if platform == "youtube" else ""
        noplaylist = (platform == "youtube") and not full_playlist
        outtmpl = os.path.join(out_dir, "%(title)s.%(ext)s")

        # --- 1) Sondeo: dejar claro QUÉ se va a descargar (y detectar temas ya descargados)
        log("🔎 Consultando el enlace...", theme["text_secondary"])
        probe_opts = {"quiet": True, "no_warnings": True, "skip_download": True,
                      "noplaylist": noplaylist, "extract_flat": "in_playlist", "outtmpl": outtmpl}
        if cookies:
            probe_opts["cookiefile"] = cookies
        try:
            with yt_dlp.YoutubeDL(probe_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if info and info.get("_type") == "playlist":
                    n = len(info.get("entries") or [])
                    log(f"📃 Lista «{info.get('title', '?')}» — {n} temas", theme["accent"])
                elif info:
                    log(f"🎯 «{info.get('title', '?')}»  (id: {info.get('id', '?')})", theme["accent"])
                    final = os.path.splitext(ydl.prepare_filename(info))[0] + (".mp3" if convert else "")
                    existing = final if convert else next(
                        (final + e for e in (".m4a", ".webm", ".opus", ".mp3") if os.path.isfile(final + e)), "")
                    if existing and os.path.isfile(existing):
                        log(f"ℹ️ Ya existe en la carpeta de salida: {os.path.basename(existing)}",
                            theme["warn"])
                        log("   (Borra el archivo si quieres descargarlo de nuevo.)", theme["text_secondary"])
                        return "exists"
        except Exception as ex:
            log(f"⚠️ No se pudo consultar el enlace: {ex}", theme["warn"])
            return "error"
        if _DL["cancel"]:
            return "cancel"

        # --- 2) Descarga
        seen = set()

        def announce(info_d, text):
            key = info_d.get("id") or info_d.get("title") or text
            if key in seen:
                return
            seen.add(key)
            log(text)

        def hook(d):
            if _DL["cancel"]:
                raise yt_dlp.utils.DownloadCancelled("Cancelado por el usuario")
            inf = d.get("info_dict") or {}
            title = inf.get("title") or os.path.splitext(os.path.basename(d.get("filename", "")))[0] or "Pista"
            prefix = ""
            if inf.get("playlist_index") and inf.get("n_entries"):
                prefix = f"[{inf['playlist_index']}/{inf['n_entries']}] "
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                if total:
                    set_progress(min(done / total, 1.0), f"{prefix}{title} — {done / total * 100:.0f}%", BLUE)
            elif d.get("status") == "finished":
                if convert:
                    set_progress(1.0, f"{prefix}Convirtiendo a MP3...", BLUE)
                else:
                    announce(inf, f"✨ «{title}» descargado")

        def pp_hook(d):
            if d.get("status") == "finished" and d.get("postprocessor") == "ExtractAudio":
                inf = d.get("info_dict") or {}
                announce(inf, f"✨ «{inf.get('title', 'Pista')}» descargado y convertido a MP3")

        opts = {
            "format": "bestaudio/best" if convert else "bestaudio[ext=m4a]/bestaudio/best",
            "noplaylist": noplaylist,
            "outtmpl": outtmpl,
            "progress_hooks": [hook],
            "quiet": True, "no_warnings": True, "noprogress": True,
        }
        if convert:
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                                       "preferredquality": quality}]
            opts["postprocessor_hooks"] = [pp_hook]
        if cookies:
            opts["cookiefile"] = cookies
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            return "ok"
        except yt_dlp.utils.DownloadCancelled:
            return "cancel"
        except Exception as ex:
            log(f"❌ {ex}", theme["danger"])
            return "error"

    def download_spotdl(url, out_dir, quality):
        if importlib.util.find_spec("spotdl") is None:
            log("❌ spotdl no está instalado (pip install spotdl).", theme["danger"])
            return "error"
        cmd = [sys.executable, "-m", "spotdl", "download", url, "--bitrate", f"{quality}k",
               "--output", os.path.join(out_dir, "{artists} - {title}.{output-ext}")]
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        log("⚡ Procesando Spotify con spotdl (puede tardar; admite playlists)...", theme["text_secondary"])
        set_progress(None, "Descargando (spotdl no informa del porcentaje)...", BLUE)  # barra indeterminada
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace", cwd=out_dir, env=env,
                                    creationflags=flags)
        except OSError as ex:
            log(f"❌ No se pudo lanzar spotdl: {ex}", theme["danger"])
            return "error"
        _DL["proc"] = proc
        try:
            for raw in proc.stdout:
                line = _ANSI.sub("", raw).strip()
                if not line:
                    continue
                m = re.search(r'Downloaded "(.+?)"', line)
                if m:
                    log(f"✨ «{m.group(1)}» descargado")
                    set_progress(None, f"Descargado: {m.group(1)}", BLUE)
                elif re.search(r"error|exception|traceback|failed", line, re.I):
                    log(line, theme["danger"])
                elif not re.fullmatch(r"[\W\d%.\s]+", line):  # ignora restos de barras de progreso
                    log(line, theme["text_secondary"])
            proc.wait()
        finally:
            _DL["proc"] = None
        if _DL["cancel"]:
            return "cancel"
        return "ok" if proc.returncode == 0 else "error"

    def worker(url, platform, out_dir, quality, full_playlist):
        result = "error"
        try:
            log(f"🔗 {url}", theme["text_secondary"])
            log(f"📂 Carpeta de salida: {out_dir}", theme["text_secondary"])
            if platform == "spotify":
                result = download_spotdl(url, out_dir, quality)
            else:
                result = download_ytdlp(url, platform, out_dir, quality, full_playlist)
        except Exception as ex:
            log(f"❌ Error: {ex}", theme["danger"])
        finally:
            _DL.update(running=False, cancel=False, proc=None)
            if result == "ok":
                set_progress(1.0, "✔ Completado", theme["ok"])
                log("✨ Descarga completada con éxito.\n")
            elif result == "exists":
                set_progress(1.0, "Ya estaba descargado", theme["warn"])
                log("")
            elif result == "cancel":
                set_progress(0, "⏹ Cancelado", BLUE)
                log("⏹ Descarga cancelada.\n", theme["warn"])
            else:
                set_progress(0, "❌ Error en la descarga", BLUE)
            set_running(False)
            if result == "ok":
                # campo limpio: el siguiente enlace tiene que pegarse de nuevo
                url_field.value = ""
                url_state["v"] = ""
                url_box.border = ft.border.all(2, theme["border_color"])
                platform_text.value = ""
                _upd(url_field, url_box, platform_text)
                if state["alive"] and cfg["library_dir"] == out_dir:
                    scan_library()

    def start_download(e=None):
        if _DL["running"]:
            return
        url = (url_field.value or url_state["v"] or "").strip()
        platform = detect_platform(url)
        if not url:
            snack(page, "Introduce un enlace válido.")
            return
        if platform is None:
            log("⚠️ Plataforma no reconocida (YouTube, Spotify o SoundCloud).", theme["warn"])
            return
        if platform == "spotify" and not desktop:
            snack(page, "Las descargas de Spotify solo están disponibles en escritorio.")
            return
        out_dir = cfg["output_dir"]
        if not ds.ensure_folder(out_dir):
            log(f"❌ No se puede crear la carpeta {out_dir}", theme["danger"])
            return
        _DL.update(running=True, cancel=False)
        set_progress(0, "Iniciando...", BLUE)
        set_running(True)
        threading.Thread(target=worker, args=(url, platform, out_dir, quality_dd.value, full_playlist_sw.value),
                         daemon=True).start()

    def cancel_download(e):
        _DL["cancel"] = True
        proc = _DL.get("proc")
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass

    download_btn.on_click = start_download
    cancel_btn.on_click = cancel_download
    url_field.on_submit = start_download
    if _DL["running"]:
        download_btn.disabled = True
        cancel_btn.visible = True
        progress_text.value = "Hay una descarga en curso..."

    # ============================================================ selector de carpetas / exportación
    def on_picker_result(e: ft.FilePickerResultEvent):
        if not e.path:
            return
        if pick["mode"] == "export":
            ext = export_ctx["ext"]
            dest = e.path if e.path.lower().endswith("." + ext) else f"{e.path}.{ext}"
            do_export(export_ctx["fmt"], dest, export_ctx["tracks"])
        elif pick["mode"] == "output":
            keep_sync = cfg["library_dir"] == cfg["output_dir"]
            cfg["output_dir"] = e.path
            if keep_sync:
                cfg["library_dir"] = e.path
                lib_folder_text.value = e.path
                _upd(lib_folder_text)
                state["scanned"] = False
            out_label.value = f"Guardando en: {e.path}"
            _upd(out_label)
            ds.save_data()
        else:
            cfg["library_dir"] = e.path
            lib_folder_text.value = e.path
            _upd(lib_folder_text)
            ds.save_data()
            scan_library()

    file_picker.on_result = on_picker_result

    def pick_output(e):
        pick["mode"] = "output"
        file_picker.get_directory_path(dialog_title="Carpeta de salida de las descargas")

    def pick_library(e):
        pick["mode"] = "library"
        file_picker.get_directory_path(dialog_title="Carpeta de música para la biblioteca")

    # ============================================================ REPRODUCTOR (común a las 3 pestañas)
    now_playing = ft.Text("Nada en reproducción", size=13, weight=ft.FontWeight.BOLD,
                          color=theme["text_primary"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    queue_text = ft.Text("", size=11, color=theme["text_secondary"], max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS)
    time_text = ft.Text("0:00 / 0:00", size=11, color=theme["text_secondary"])
    pos_slider = ft.Slider(min=0, max=1, value=0, active_color=theme["accent"], expand=True)
    mini_play = ft.IconButton(ft.Icons.PLAY_ARROW, icon_color=theme["accent"], icon_size=30,
                              tooltip="Reproducir / pausar")
    prev_btn = ft.IconButton(ft.Icons.SKIP_PREVIOUS, icon_color=theme["text_secondary"], tooltip="Anterior")
    next_btn = ft.IconButton(ft.Icons.SKIP_NEXT, icon_color=theme["text_secondary"], tooltip="Siguiente")

    list_view = ft.ListView(expand=True, spacing=6, padding=4)
    pl_list = ft.ListView(expand=True, spacing=6, padding=4)

    def refresh_play_icons():
        for buttons in (lib_buttons, pl_buttons):
            for path, group in buttons.items():
                icon = ft.Icons.PAUSE_CIRCLE if (pl["playing"] and path == pl["path"]) else ft.Icons.PLAY_CIRCLE
                for b in group:
                    b.icon = icon
        mini_play.icon = ft.Icons.PAUSE if pl["playing"] else ft.Icons.PLAY_ARROW
        _upd(list_view, pl_list, mini_play)

    def reset_slider():
        pos_slider.value = 0
        pos_slider.max = 1
        time_text.value = "0:00 / 0:00"
        _upd(pos_slider, time_text)

    def stop_player():
        ctl = pl["ctl"]
        pl.update(ctl=None, path=None, playing=False, dragging=False)
        if ctl is not None:
            try:
                ctl.pause()
            except Exception:
                pass
            try:
                page.overlay.remove(ctl)
            except ValueError:
                pass
        now_playing.value = "Nada en reproducción"
        queue_text.value = ""
        reset_slider()
        _upd(now_playing, queue_text)

    def start_audio(t):
        """Reproduce 't' (sin tocar la cola). Devuelve False si el archivo no existe."""
        stop_player()
        if not t.get("path") or not os.path.isfile(t["path"]):
            return False
        ctl = ft.Audio(src=t["path"], autoplay=True, on_duration_changed=on_audio_duration,
                       on_position_changed=on_audio_position, on_state_changed=on_audio_state)
        pl.update(ctl=ctl, path=t["path"], playing=True)
        page.overlay.append(ctl)
        now_playing.value = f"{t['artist']} — {t['title']}" if t["artist"] != "Desconocido" else t["title"]
        if q["items"] and q["source"]:
            queue_text.value = f"{q['source']} · {q['index'] + 1}/{len(q['items'])}"
        refresh_play_icons()
        page.update()
        return True

    def play_track(t, queue=None, source="", index=None):
        """Reproduce un tema; con 'queue' define la cola (siguiente/anterior y avance automático)."""
        if pl["ctl"] is not None and pl["path"] == t["path"]:
            toggle_pause()
            return
        if queue is not None:
            q["items"], q["source"] = queue, source
            q["index"] = index if index is not None else next(
                (i for i, x in enumerate(queue) if x["path"] == t["path"]), 0)
        else:
            q["items"], q["source"], q["index"] = [t], "", 0
        if not start_audio(t):
            snack(page, "El archivo no existe o se ha movido.")

    def play_relative(delta):
        i = q["index"] + delta
        while 0 <= i < len(q["items"]):
            q["index"] = i
            if start_audio(q["items"][i]):
                if q["source"]:
                    queue_text.value = f"{q['source']} · {i + 1}/{len(q['items'])}"
                    _upd(queue_text)
                return
            i += delta  # salta temas cuyo archivo falta
        if delta > 0:
            stop_player()  # fin de la cola
            refresh_play_icons()

    def toggle_pause(e=None):
        ctl = pl["ctl"]
        if ctl is None:
            return
        try:
            if pl["playing"]:
                ctl.pause()
            else:
                ctl.resume()
            pl["playing"] = not pl["playing"]
        except Exception as ex:
            snack(page, f"Error del reproductor: {ex}")
        refresh_play_icons()

    def on_prev(e):
        if q["items"] and q["index"] > 0:
            play_relative(-1)
        elif pl["ctl"] is not None:
            try:
                pl["ctl"].seek(0)
            except Exception:
                pass

    def on_next(e):
        if q["items"]:
            play_relative(1)

    def on_audio_duration(e):
        try:
            ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        if ms > 0:
            pos_slider.max = ms
            _upd(pos_slider)

    def on_audio_position(e):
        if pl["dragging"]:
            return
        try:
            ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        pos_slider.value = min(ms, pos_slider.max)
        time_text.value = f"{fmt_time(ms / 1000)} / {fmt_time(pos_slider.max / 1000)}"
        _upd(pos_slider, time_text)

    def on_audio_state(e):
        if e.control is not pl["ctl"]:
            return  # evento de un audio ya sustituido
        st = str(e.data).lower()
        if st == "playing":
            pl["playing"] = True
        elif st == "paused":
            pl["playing"] = False
        elif st in ("completed", "stopped"):
            pl["playing"] = False
            reset_slider()
            if st == "completed" and q["items"]:
                play_relative(1)  # avance automático por la cola
                return
        refresh_play_icons()

    def on_slider_start(e):
        pl["dragging"] = True

    def on_slider_end(e):
        pl["dragging"] = False
        if pl["ctl"] is not None:
            try:
                pl["ctl"].seek(int(pos_slider.value))
            except Exception:
                pass

    mini_play.on_click = toggle_pause
    prev_btn.on_click = on_prev
    next_btn.on_click = on_next
    pos_slider.on_change_start = on_slider_start
    pos_slider.on_change_end = on_slider_end

    player_bar = ft.Container(
        content=ft.Row([
            prev_btn, mini_play, next_btn,
            ft.Column([now_playing, queue_text, ft.Row([pos_slider, time_text], spacing=6)],
                      spacing=0, expand=True),
        ], spacing=0),
        padding=ft.padding.symmetric(horizontal=10, vertical=4), bgcolor=theme["surface_bg"], border_radius=8,
        border=ft.border.all(1, theme["border_color"]),
    )

    # ============================================================ BIBLIOTECA
    count_text = ft.Text("", size=12, color=theme["text_secondary"])
    lib_folder_text = ft.Text(cfg["library_dir"], size=11, color=theme["text_secondary"], max_lines=1,
                              overflow=ft.TextOverflow.ELLIPSIS)
    analysis_text = ft.Text("", size=12, color=theme["accent"])
    analysis_bar = ft.ProgressBar(value=0, color=theme["accent"], bar_height=6, visible=False)
    mutagen_warning = ft.Container(
        content=ft.Text("⚠️ Falta «mutagen»: no se pueden leer duración, BPM, tonalidad ni etiquetas. "
                        "Instálalo con:  pip install mutagen", size=12, color=theme["text_primary"]),
        bgcolor=ft.Colors.with_opacity(0.25, theme["warn"]), border_radius=8, padding=8,
        visible=not HAVE_MUTAGEN)

    def track_row(t, index):
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=34,
                               tooltip="Reproducir / pausar",
                               on_click=lambda e: play_track(t, lib["shown"], "Biblioteca", index))
        lib_buttons.setdefault(t["path"], []).append(play_b)
        chips = track_chips(theme, t)
        items = [
            ft.PopupMenuItem(text="Añadir a tracklist", icon=ft.Icons.PLAYLIST_ADD,
                             on_click=lambda e: pick_playlist_dialog([t])),
            ft.PopupMenuItem(text="Editar género", icon=ft.Icons.EDIT, on_click=lambda e: edit_genre(t)),
            ft.PopupMenuItem(text="Enviar a LyriCraft", icon=ft.Icons.SEND, on_click=lambda e: send_to_lyricraft(t)),
        ]
        if desktop:
            items.append(ft.PopupMenuItem(text="Analizar BPM y tonalidad", icon=ft.Icons.ANALYTICS,
                                          on_click=lambda e: start_analysis([t], force=True)))
            items.append(ft.PopupMenuItem(text="Mostrar en carpeta", icon=ft.Icons.FOLDER_OPEN,
                                          on_click=lambda e: open_with_system(os.path.dirname(t["path"]))))
        return ft.Container(
            content=ft.Row([
                play_b,
                ft.Column([
                    ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(t["artist"], size=12, color=theme["text_secondary"], max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Row(chips, wrap=True, spacing=6, run_spacing=4) if chips else ft.Container(height=0),
                ], spacing=2, expand=True),
                ft.PopupMenuButton(items=items, icon=ft.Icons.MORE_VERT, icon_color=theme["text_secondary"]),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.padding.symmetric(horizontal=6, vertical=4), bgcolor=theme["card_bg"], border_radius=8,
            border=ft.border.all(1, theme["border_color"]),
        )

    def render_library():
        shown = sort_tracks(filter_tracks(lib["tracks"], lib["filter"]), lib["sort"], lib["asc"])
        lib["shown"] = shown
        list_view.controls.clear()
        lib_buttons.clear()
        if not shown:
            msg = ("Sin resultados para la búsqueda." if lib["tracks"]
                   else "No hay pistas todavía. Descarga música o pulsa «Cargar carpeta».")
            list_view.controls.append(ft.Text(msg, size=12, italic=True, color=theme["text_secondary"]))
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
        except Exception as ex:
            lib["tracks"] = []
            count_text.value = f"❌ No se pudo leer la carpeta: {ex}"
            _upd(count_text)
            return
        render_library()
        render_playlist()  # los metadatos de las tracklists se refrescan con la biblioteca

    def scan_library(e=None):
        folder = cfg["library_dir"]
        state["scanned"] = True
        if not os.path.isdir(folder):
            lib["tracks"] = []
            render_library()
            count_text.value = f"La carpeta no existe: {folder}"
            _upd(count_text)
            return
        count_text.value = "Cargando biblioteca..."
        _upd(count_text)
        threading.Thread(target=_scan, args=(folder,), daemon=True).start()

    def on_search(e):
        lib["filter"] = search_field.value or ""
        render_library()

    def on_sort(e):
        lib["sort"] = sort_dd.value
        render_library()

    def toggle_order(e):
        lib["asc"] = not lib["asc"]
        order_btn.icon = ft.Icons.ARROW_UPWARD if lib["asc"] else ft.Icons.ARROW_DOWNWARD
        _upd(order_btn)
        render_library()

    # OJO: ningún hijo de un Row(wrap=True) puede llevar expand=True (Flutter lo rechaza)
    search_field = field(theme, "Buscar título, artista, género...", text_size=13, width=300,
                         prefix_icon=ft.Icons.SEARCH, content_padding=8, on_change=on_search)
    sort_dd = ft.Dropdown(
        options=[ft.dropdown.Option(key=k, text=label) for k, label in SORT_OPTIONS], value="title",
        width=190, content_padding=8, bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
        border_color=theme["border_color"], on_change=on_sort)
    order_btn = ft.IconButton(ft.Icons.ARROW_UPWARD, icon_color=theme["accent"], tooltip="Invertir orden",
                              on_click=toggle_order)

    # ---------------- análisis
    def analysis_worker(tracks, force):
        todo = [t for t in tracks if force or not (t["bpm"] and t["key"])]
        total = len(todo)
        done = errors = 0
        try:
            for i, t in enumerate(todo, 1):
                if not state["alive"] or state["analysis_cancel"]:
                    break
                analysis_text.value = f"⚡ Analizando ({i}/{total}): {t['title']}"
                analysis_bar.value = (i - 1) / total
                _upd(analysis_text, analysis_bar)
                try:
                    bpm, key = analyze_file(t["path"], t["duration"])
                    write_analysis(cfg, t["path"], bpm, key)
                    t["bpm"], t["key"] = str(bpm), key
                    done += 1
                except Exception as ex:
                    errors += 1
                    log(f"❌ Análisis de «{t['title']}»: {ex}", theme["danger"])
        finally:
            try:
                ds.save_data()
            except Exception:
                pass
            state["analyzing"] = False
            state["analysis_cancel"] = False
            analysis_bar.visible = False
            if total == 0:
                analysis_text.value = "✔ Todo analizado."
            else:
                analysis_text.value = f"✨ Análisis completado: {done} pistas" + (
                    f", {errors} con error" if errors else "")
            analyze_btn.text = "Analizar BPM y tonalidad"
            analyze_btn.icon = ft.Icons.ANALYTICS
            _upd(analysis_text, analysis_bar, analyze_btn)
            render_library()
            render_playlist()

    def start_analysis(tracks, force=False):
        if state["analyzing"]:
            snack(page, "Ya hay un análisis en curso.")
            return
        if not have_librosa:
            snack(page, "Falta librosa: pip install librosa numpy")
            return
        if not tracks:
            snack(page, "No hay pistas que analizar.")
            return
        state.update(analyzing=True, analysis_cancel=False)
        analysis_bar.visible = True
        analysis_bar.value = 0
        analyze_btn.text = "Detener análisis"
        analyze_btn.icon = ft.Icons.STOP
        _upd(analysis_bar, analyze_btn)
        threading.Thread(target=analysis_worker, args=(list(tracks), force), daemon=True).start()

    def on_analyze_click(e):
        if state["analyzing"]:
            state["analysis_cancel"] = True
        else:
            start_analysis(lib["tracks"])

    analyze_btn = btn(theme, "Analizar BPM y tonalidad", ft.Icons.ANALYTICS, on_analyze_click,
                      disabled=not have_librosa,
                      tooltip=None if have_librosa else "Instala librosa y numpy para activar el análisis")

    # ---------------- género / LyriCraft
    def edit_genre(t):
        genre_in = field(theme, "Género seleccionado o personalizado...", value=t["genre"], autofocus=True)

        def set_genre(g):
            genre_in.value = g
            _upd(genre_in)

        genres = list(dict.fromkeys(DEFAULT_GENRES + cfg["custom_genres"]))
        chips = ft.Row([ft.Chip(label=ft.Text(g, size=12), on_click=lambda e, g=g: set_genre(g))
                        for g in genres], wrap=True, spacing=6, run_spacing=6)

        def ok():
            genre = (genre_in.value or "").strip()
            if not genre:
                genre_in.error_text = "Escribe o elige un género"
                _upd(genre_in)
                return False
            try:
                write_genre(t["path"], genre)
            except Exception as ex:
                snack(page, f"No se pudo guardar el género: {ex}")
                return False
            t["genre"] = genre
            if genre not in genres:
                cfg["custom_genres"].append(genre)
                ds.save_data()
            render_library()
            snack(page, f"Género «{genre}» guardado en el archivo.")

        form_dialog(page, theme, f"Género de «{t['title']}»", [
            genre_in,
            ft.Text("Etiquetas rápidas:", size=12, weight=ft.FontWeight.BOLD, color=theme["text_secondary"]),
            ft.Container(ft.Column([chips], scroll=ft.ScrollMode.AUTO), height=170),
        ], "Guardar", ok)

    def send_to_lyricraft(t):
        data = ds.get_data()
        options, targets = [], {}
        for p_i, proj in enumerate(data["projects"]):
            for t_i, trk in enumerate(proj["tracks"]):
                key = f"{p_i}:-:{t_i}"
                options.append(ft.dropdown.Option(key=key, text=f"{proj['name']} / {trk.get('title')}"))
                targets[key] = (proj, trk)
            for s_i, sub in enumerate(proj["subfolders"]):
                for t_i, trk in enumerate(sub["tracks"]):
                    key = f"{p_i}:{s_i}:{t_i}"
                    options.append(ft.dropdown.Option(
                        key=key, text=f"{proj['name']} / {sub['name']} / {trk.get('title')}"))
                    targets[key] = (proj, trk)
        if not options:
            snack(page, "Crea primero un tema en LyriCraft.")
            return
        dd = ft.Dropdown(options=options, value=options[0].key, bgcolor=theme["dropdown_bg"],
                         color=theme["text_primary"], border_color=theme["border_color"])

        def ok():
            proj, trk = targets[dd.value]
            proj_folder = os.path.join(ds.MUSIC_DIR, proj.get("folder") or ds.safe_name(proj.get("name")))
            trk.setdefault("folder", ds.safe_name(trk.get("title")))
            try:
                trk["beat_path"] = ds.import_file(t["path"], os.path.join(proj_folder, trk["folder"]))
                ds.save_data()
            except OSError as ex:
                snack(page, f"No se pudo copiar el archivo: {ex}")
                return False
            snack(page, f"«{t['title']}» vinculado como beat de «{trk.get('title')}».")

        form_dialog(page, theme, "Usar como beat en LyriCraft", [
            ft.Text(f"Se copiará «{t['file']}» a la carpeta del tema elegido.", size=12,
                    color=theme["text_secondary"]),
            dd,
        ], "Vincular beat", ok)

    # ============================================================ TRACKLIST
    pl_info = ft.Text("", size=12, color=theme["text_secondary"])
    pl_dd = ft.Dropdown(options=[], width=260, content_padding=8, bgcolor=theme["dropdown_bg"],
                        color=theme["text_primary"], border_color=theme["border_color"],
                        hint_text="Crea una tracklist")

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

    def on_playlist_selected(e):
        cfg["active_playlist"] = pl_dd.value
        ds.save_data()
        render_playlist()

    pl_dd.on_change = on_playlist_selected

    def runtime_tracks(playlist):
        """Entradas de la tracklist -> dicts reproducibles (ruta real + metadatos al día)."""
        index = {_cache_key(t["path"]): t for t in lib["tracks"]}
        out = []
        for e in playlist["tracks"]:
            live = index.get(e["path"], {})
            t = {"path": ds.resolve_path(e["path"]), "file": os.path.basename(e["path"]),
                 "title": live.get("title") or e.get("title") or os.path.basename(e["path"]),
                 "artist": live.get("artist") or e.get("artist") or "Desconocido",
                 "album": live.get("album") or e.get("album", ""),
                 "genre": live.get("genre") or e.get("genre", ""),
                 "duration": live.get("duration") or e.get("duration") or 0.0,
                 "bpm": live.get("bpm") or e.get("bpm", ""),
                 "key": live.get("key") or e.get("key", "")}
            t["missing"] = not t["path"]
            out.append(t)
        return out

    def playlist_row(i, last, t, playlist):
        missing = t["missing"]
        play_b = ft.IconButton(ft.Icons.PLAY_CIRCLE, icon_color=theme["accent"], icon_size=34,
                               disabled=missing, tooltip="Reproducir desde aquí",
                               on_click=lambda e: play_playlist(i))
        if not missing:
            pl_buttons.setdefault(t["path"], []).append(play_b)
        chips = track_chips(theme, t)
        subtitle = "⚠️ Archivo no encontrado" if missing else t["artist"]

        def move(delta):
            if tl.move_entry(playlist, i, delta):
                ds.save_data()
                render_playlist()

        def remove():
            tl.remove_entry(playlist, i)
            ds.save_data()
            refresh_playlist_dd()
            render_playlist()

        return ft.Container(
            content=ft.Row([
                ft.Text(f"{i + 1}", size=12, color=theme["text_secondary"], width=24,
                        text_align=ft.TextAlign.CENTER),
                play_b,
                ft.Column([
                    ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(subtitle, size=12, color=theme["danger"] if missing else theme["text_secondary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Row(chips, wrap=True, spacing=6, run_spacing=4) if chips else ft.Container(height=0),
                ], spacing=2, expand=True),
                ft.IconButton(ft.Icons.ARROW_UPWARD, icon_size=18, disabled=(i == 0), tooltip="Subir",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(-1)),
                ft.IconButton(ft.Icons.ARROW_DOWNWARD, icon_size=18, disabled=last, tooltip="Bajar",
                              icon_color=theme["text_secondary"], on_click=lambda e: move(1)),
                ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip="Quitar de la tracklist",
                              icon_color=theme["danger"], on_click=lambda e: remove()),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
            padding=ft.padding.symmetric(horizontal=6, vertical=4), bgcolor=theme["card_bg"], border_radius=8,
            border=ft.border.all(1, theme["border_color"]),
        )

    def render_playlist():
        pl_list.controls.clear()
        pl_buttons.clear()
        p = active_playlist()
        if p is None:
            pl_info.value = "No hay tracklists. Pulsa «Nueva» para crear la primera."
            pl_list.controls.append(ft.Text("Las tracklists son listas reutilizables que puedes reproducir "
                                            "aquí y exportar a Serato, Rekordbox, VirtualDJ...",
                                            size=12, italic=True, color=theme["text_secondary"]))
        else:
            tracks = runtime_tracks(p)
            missing = sum(1 for t in tracks if t["missing"])
            pl_info.value = (f"{len(tracks)} temas · {tl.fmt_hms(tl.total_duration(tracks))}"
                             + (f" · ⚠️ {missing} sin archivo" if missing else ""))
            if not tracks:
                pl_list.controls.append(ft.Text("Lista vacía. Usa «Añadir temas» o el menú ⋮ de la biblioteca.",
                                                size=12, italic=True, color=theme["text_secondary"]))
            for i, t in enumerate(tracks):
                pl_list.controls.append(playlist_row(i, i == len(tracks) - 1, t, p))
        refresh_play_icons()
        _upd(pl_list, pl_info)

    def play_playlist(start=0):
        p = active_playlist()
        if p is None or not p["tracks"]:
            snack(page, "La tracklist está vacía.")
            return
        tracks = runtime_tracks(p)
        if all(t["missing"] for t in tracks):
            snack(page, "Ningún archivo de la tracklist existe en disco.")
            return
        start = min(max(start, 0), len(tracks) - 1)
        # primer tema reproducible a partir de 'start'
        first = next((i for i in range(start, len(tracks)) if not tracks[i]["missing"]), None)
        if first is None:
            snack(page, "No hay temas reproducibles desde ese punto.")
            return
        stop_player()
        q["items"], q["source"], q["index"] = tracks, f"Tracklist: {p['name']}", first
        if not start_audio(tracks[first]):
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
            refresh_playlist_dd()
            render_playlist()

        form_dialog(page, theme, "Nueva tracklist", [name_in], "Crear", ok)

    def rename_playlist_dialog(e=None):
        p = active_playlist()
        if p is None:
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
            refresh_playlist_dd()

        form_dialog(page, theme, "Renombrar tracklist", [name_in], "Guardar", ok)

    def delete_playlist(e=None):
        p = active_playlist()
        if p is None:
            return

        def do_delete():
            tl.get_playlists(cfg).remove(p)
            cfg["active_playlist"] = None
            ds.save_data()
            refresh_playlist_dd()
            render_playlist()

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
        sel_text = ft.Text("0 seleccionados", size=12, color=theme["accent"])
        rows = ft.ListView(spacing=0, padding=0)
        search = field(theme, "Buscar...", text_size=13, prefix_icon=ft.Icons.SEARCH, content_padding=8)
        visible = []

        def toggle(path, val):
            (selected.add if val else selected.discard)(path)
            sel_text.value = f"{len(selected)} seleccionados"
            _upd(sel_text)

        def build(e=None):
            rows.controls.clear()
            visible[:] = sort_tracks(filter_tracks(lib["tracks"], search.value), "title", True)[:250]
            for t in visible:
                label = t["title"] if t["artist"] == "Desconocido" else f"{t['artist']} — {t['title']}"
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
            refresh_playlist_dd()
            render_playlist()
            snack(page, f"{added} temas añadidos" + (f" ({skipped} ya estaban)" if skipped else ""))

        form_dialog(page, theme, f"Añadir a «{p['name']}»", [
            search,
            ft.Row([sel_text, ft.TextButton("Seleccionar todo lo visible", on_click=select_visible)], wrap=True),
            ft.Container(rows, height=300, border=ft.border.all(1, theme["border_color"]), border_radius=6),
        ], "Añadir", ok, width=520)

    def pick_playlist_dialog(tracks):
        """Menú ⋮ de la biblioteca: añadir uno o varios temas a una tracklist (existente o nueva)."""
        pls = tl.get_playlists(cfg)
        options = [ft.dropdown.Option(key=p["id"], text=p["name"]) for p in pls]
        options.append(ft.dropdown.Option(key="__new__", text="➕ Nueva tracklist..."))
        current = active_playlist()
        dd = ft.Dropdown(options=options, value=current["id"] if current else "__new__",
                         bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                         border_color=theme["border_color"])
        name_in = field(theme, "Nombre de la nueva tracklist", visible=(dd.value == "__new__"))

        def on_dd(e):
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
            refresh_playlist_dd()
            render_playlist()
            snack(page, f"{added} añadido(s) a «{p['name']}»" + (" (ya estaba)" if skipped and not added else ""))

        form_dialog(page, theme, "Añadir a tracklist", [dd, name_in], "Añadir", ok)

    # ---------------- exportación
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

    # ============================================================ montaje
    downloads_tab = ft.Container(
        content=ft.Column([
            url_box,
            platform_text,
            full_playlist_sw,
            ft.Row([
                quality_dd,
                btn(theme, "Carpeta de salida", ft.Icons.FOLDER_OPEN, pick_output, visible=desktop,
                    bgcolor=theme["neutral_btn"]),
            ], wrap=True, spacing=10),
            out_label,
            cookie_text,
            ffmpeg_text,
            ft.Row([download_btn, cancel_btn], wrap=True, spacing=10),
            progress_bar,
            progress_text,
            log_box,
        ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True),
        padding=15, expand=True,
    )

    library_tab = ft.Container(
        content=ft.Column([
            ft.Row([
                btn(theme, "Cargar carpeta", ft.Icons.FOLDER_OPEN, pick_library, visible=desktop,
                    bgcolor=theme["neutral_btn"]),
                btn(theme, "Refrescar", ft.Icons.REFRESH, scan_library, bgcolor=theme["neutral_btn"]),
                analyze_btn if desktop else ft.Container(height=0),
            ], wrap=True, spacing=8, run_spacing=6),
            ft.Row([search_field, sort_dd, order_btn], wrap=True, spacing=8, run_spacing=6),
            lib_folder_text,
            mutagen_warning,
            ft.Row([count_text, analysis_text], wrap=True, spacing=16),
            analysis_bar,
            list_view,
        ], spacing=8, expand=True),
        padding=15, expand=True,
    )

    tracklist_tab = ft.Container(
        content=ft.Column([
            ft.Row([
                pl_dd,
                btn(theme, "Nueva", ft.Icons.ADD, new_playlist_dialog),
                ft.IconButton(ft.Icons.EDIT, icon_color=theme["text_secondary"], tooltip="Renombrar",
                              on_click=rename_playlist_dialog),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=theme["danger"], tooltip="Eliminar tracklist",
                              on_click=delete_playlist),
            ], wrap=True, spacing=8, run_spacing=6),
            ft.Row([
                btn(theme, "Añadir temas", ft.Icons.PLAYLIST_ADD, add_tracks_dialog, bgcolor=theme["neutral_btn"]),
                btn(theme, "Reproducir lista", ft.Icons.PLAY_ARROW, lambda e: play_playlist(0)),
                btn(theme, "Exportar", ft.Icons.IOS_SHARE, export_dialog, bgcolor=theme["neutral_btn"]),
            ], wrap=True, spacing=8, run_spacing=6),
            pl_info,
            pl_list,
        ], spacing=8, expand=True),
        padding=15, expand=True,
    )

    def on_tab_change(e):
        idx = e.control.selected_index
        if idx in (1, 2) and not state["scanned"]:
            scan_library()
        if idx == 2:
            render_playlist()

    tabs = ft.Tabs(
        selected_index=0, animation_duration=200, expand=True, on_change=on_tab_change,
        indicator_color=theme["accent"], label_color=theme["accent"],
        unselected_label_color=theme["text_secondary"],
        tabs=[
            ft.Tab(text="Descargas", icon=ft.Icons.CLOUD_DOWNLOAD, content=downloads_tab),
            ft.Tab(text="Biblioteca", icon=ft.Icons.LIBRARY_MUSIC, content=library_tab),
            ft.Tab(text="Tracklist", icon=ft.Icons.QUEUE_MUSIC, content=tracklist_tab),
        ],
    )

    log("🎧 LaSelecta lista. Pega un enlace y pulsa «Iniciar descarga».", theme["text_secondary"])
    if not desktop:
        log("ℹ️ Android: sin Spotify ni análisis BPM/Key; yt-dlp guarda el formato original.", theme["warn"])
    refresh_playlist_dd()
    render_playlist()

    def cleanup():
        state["alive"] = False
        state["analysis_cancel"] = True
        q["items"] = []
        stop_player()

    register_cleanup(page, cleanup)

    return ft.View(
        route="/laselecta",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - LaSelecta (Beats & Descargas)"),
        controls=[ft.Container(
            content=ft.Column([tabs, ft.Container(player_bar, padding=ft.padding.only(left=15, right=15, bottom=10))],
                              expand=True, spacing=0),
            expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]))],
    )
