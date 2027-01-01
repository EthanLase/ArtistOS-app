"""
Pestaña «Descargas» de LaSelecta: YouTube y SoundCloud con yt-dlp (ADR 0019).

Va aparte a propósito: no importa nada de la biblioteca ni del resto de LaSelecta (hay una prueba que lo
comprueba), para que quitarla sea un cambio pequeño. Cuando una descarga termina bien, o deja alguna
canción terminada, llama a on_downloaded(carpeta); quien la monta decide qué hacer con eso.

Cancelar: yt-dlp se detiene cuando uno de sus avisos lanza DownloadCancelled. No avisa mientras ffmpeg
trabaja, así que la cancelación espera a que acabe, y después se quita lo de la canción a medias (_Created).

Lista completa: si yt-dlp no reconoce la lista de un enlace, sigue solo con su vídeo y acaba sin error. Se
detiene antes de descargarlo y se explica; para tener solo el vídeo hay que desactivar la lista completa.

Fallos: con «ignoreerrors» una canción que falla no corta la lista. yt-dlp entonces no lanza nada: da cada
error a su «logger» (_YtErrors) y sigue, así que «Completado» solo se dice si no ha llegado ninguno. Tras
MAX_FAILURES_IN_A_ROW seguidos se detiene.

Un enlace de Spotify no se descarga: se buscan versiones en YouTube y elige el usuario (spotify_match,
ADR 0009).
"""
import gc
import os
import re
import shutil
import threading
from urllib.parse import parse_qs, urlparse

import flet as ft

from modules import applog
from modules import data_store as ds
from modules import i18n
from modules import spotify_match as sm
from modules.ui_helpers import PAGE_PAD, btn, field, fmt_time, snack

_log = applog.get_logger("downloads")

PLATFORM_COLORS = {"youtube": "#ff0000", "spotify": "#1db954", "soundcloud": "#ff5500"}
BLUE = "#1f6aa5"
MAX_FAILURES_IN_A_ROW = 5                        # sin red, verificación de la web, disco lleno…
_ANSI = re.compile(r"\x1b\[[0-9;]*m")             # los colores de consola

# De toda la app: una descarga sigue aunque se salga de LaSelecta. «viewer» es la pestaña que enseña
# cómo va y cómo acaba: la que la empezó o la que se ha abierto después. «progress» es lo último que se
# ha enseñado: (fracción de la barra, o None si no se sabe, y texto).
_DL = {"running": False, "cancel": False, "viewer": None, "progress": None}
_DL_LOCK = threading.Lock()


def _spawn(fn):
    threading.Thread(target=fn, daemon=True).start()


def _upd(*controls):
    for control in controls:
        try:
            control.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def detect_platform(url):
    u = (url or "").strip().lower()
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "spotify.com" in u or u.startswith("spotify:"):
        return "spotify"
    if "soundcloud.com" in u:
        return "soundcloud"
    return None


def asks_for_list(url):
    """Si un enlace de YouTube nombra una lista de reproducción («list=»)."""
    return "list" in parse_qs(urlparse(url).query)


def title_of(info, path):
    return info.get("title") or os.path.splitext(os.path.basename(path or ""))[0]


def song_name(info, path):
    """El nombre de lo que se está descargando; en una lista, con su posición."""
    title = title_of(info, path)
    index, total = info.get("playlist_autonumber"), info.get("n_entries")
    if index and total:
        return i18n.t("downloads.in_list", index=index, total=total, title=title)
    return title


def progress_of(d):
    """(fracción para la barra o None, texto) de un aviso de descarga de yt-dlp."""
    name = song_name(d.get("info_dict") or {}, d.get("filename"))
    done = d.get("downloaded_bytes") or 0
    total = d.get("total_bytes") or d.get("total_bytes_estimate")
    if total:
        percent = min(100, int(done * 100 / total))
        return percent / 100, i18n.t("downloads.percent", song=name, percent=percent)
    size = f"{done / (1024 * 1024):.1f}".replace(".", ",")
    return None, i18n.t("downloads.size", song=name, size=size)


def clean_reason(text):
    """El motivo de un fallo en una línea, sin colores de consola ni el prefijo «ERROR:»."""
    return " ".join(_ANSI.sub("", text).strip().removeprefix("ERROR:").split())


class _YtErrors:
    """El «logger» de yt-dlp: solo interesan sus errores."""

    def __init__(self, on_error):
        self._on_error = on_error

    def debug(self, message):
        pass

    def warning(self, message):                   # como con «no_warnings»: no se enseñan
        pass

    def error(self, message):
        # Aquí llega todo lo que iría a la salida de errores; solo los fallos empiezan por «ERROR:».
        if _ANSI.sub("", message).strip().startswith("ERROR:"):
            self._on_error(clean_reason(message))


def cookie_file():
    for d in (ds.BASE_DIR, ds.APP_DIR):
        p = os.path.join(d, "cookies.txt")
        if os.path.isfile(p):
            return p
    return ""


class _Created:
    """Lo que va creando una descarga, para quitar lo de la canción a medias si se cancela.

    Nunca da por suyo un archivo que ya estuviera en la carpeta al empezar.
    """

    def __init__(self, folder):
        self._folder = folder
        self._before = {os.path.normcase(name) for name in os.listdir(folder)}
        self._names = set()                      # los de la canción a medias
        self.finished = 0                        # canciones que han llegado al final

    def add(self, path):
        if path and (os.path.normcase(os.path.abspath(os.path.dirname(path)))
                     == os.path.normcase(os.path.abspath(self._folder))):
            self._names.add(os.path.basename(path))

    def forget(self):
        """Lo de la canción en curso deja de contar como a medias."""
        self._names.clear()

    def item_finished(self):
        self.forget()
        self.finished += 1

    def _leftovers(self):
        patterns = []
        for name in self._names:
            stem, ext = os.path.splitext(name)
            # el archivo, su parcial, sus fragmentos y el apunte de por dónde iba
            patterns.append(re.escape(name) + r"(\.part(-Frag\d+(\.part)?)?|\.ytdl)?")
            if ext:                              # intermedios de ffmpeg
                patterns.append(re.escape(stem) + r"\.(temp|orig)" + re.escape(ext))
        if not patterns:
            return []
        wanted = re.compile("|".join(patterns), re.IGNORECASE if os.name == "nt" else 0)
        return [name for name in sorted(os.listdir(self._folder))
                if wanted.fullmatch(name) and os.path.normcase(name) not in self._before]

    def remove_leftovers(self):
        """Los borra. Devuelve los nombres que no ha podido borrar, o None si no ha podido mirar la carpeta."""
        # Al cancelar una descarga por fragmentos, yt-dlp deja el .part abierto hasta que se recoge la memoria.
        gc.collect()
        try:
            names = self._leftovers()
        except OSError:
            _log.warning("No se pudo revisar la carpeta de la descarga cancelada", exc_info=True)
            return None
        stuck = []
        for name in names:
            try:
                os.remove(os.path.join(self._folder, name))
            except FileNotFoundError:
                pass
            except OSError:
                _log.warning("No se pudo borrar un resto de la descarga cancelada", exc_info=True)
                stuck.append(name)
        return stuck


class DownloadsTab:
    """La pestaña. `cfg` es la configuración de LaSelecta: aquí se usan «output_dir» y «quality».

    `on_downloaded(carpeta)` se llama, desde el hilo de la descarga, cuando termina bien, o si alguna
    canción ha terminado aunque después haya fallos o se cancele. `pick_folder(título, al_elegir)` abre el
    selector de carpetas; sin él no hay botón para cambiar la carpeta de salida.
    Si ffmpeg no está en el PATH del sistema, quien monta la pestaña tiene que haberlo añadido antes.
    """

    def __init__(self, page, theme, cfg, *, on_downloaded, pick_folder=None):
        self._page, self._theme, self._cfg = page, theme, cfg
        self._on_downloaded, self._pick_folder = on_downloaded, pick_folder
        self._alive, self._looking = True, False
        self._typed = ""
        # Los mensajes llegan desde varios hilos (ver el cerrojo de las listas en laselecta.py).
        self._log_lock = threading.RLock()
        self.container = self._build()

    # ---------------------------------------------------------------- pantalla
    def _build(self):
        theme, cfg = self._theme, self._cfg
        self._url_field = field(theme, "Pega enlace de YouTube, Spotify o SoundCloud...", text_size=14,
                                border=ft.InputBorder.NONE, filled=True, bgcolor=theme["surface_bg"])
        self._url_box = ft.Container(self._url_field, border=ft.border.all(1, theme["border_color"]),
                                     border_radius=4)
        self._platform_text = ft.Text("", size=13, color=theme["text_secondary"], visible=False)
        self._url_field.on_change = self._on_url_change

        self._quality_dd = ft.Dropdown(
            options=[ft.dropdown.Option(key=qv, text=f"{qv} kbps") for qv in ("128", "192", "320")],
            value=cfg["quality"], width=140, height=48, text_size=14, content_padding=10, bgcolor=theme["dropdown_bg"],
            color=theme["text_primary"], border_color=theme["border_color"], on_change=self._on_quality_change)
        self._full_playlist_sw = ft.Switch(label="Lista completa", value=False,
                                           active_color=theme["accent"],
                                           label_style=ft.TextStyle(size=14, color=theme["text_primary"]))

        self._out_label = ft.Text(i18n.t("downloads.saving_in", folder=cfg["output_dir"]), size=13, expand=True,
                                  color=theme["text_secondary"], max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)
        self._folder_btn = btn(theme, i18n.t("downloads.output_folder"), ft.Icons.FOLDER_OPEN, self._choose_output,
                               bgcolor=theme["neutral_btn"], visible=self._pick_folder is not None)
        cookie_text = ft.Text("", size=13)
        have_ffmpeg = shutil.which("ffmpeg") is not None
        ffmpeg_text = ft.Text(
            "ffmpeg detectado: se convierte a MP3" if have_ffmpeg
            else "Sin ffmpeg: se guarda en el formato original.", size=13,
            color=theme["text_secondary"] if have_ffmpeg else theme["warn"])
        if cookie_file():
            cookie_text.value = "Cookies activas (modo privado)"
            cookie_text.color = theme["ok"]
        else:
            cookie_text.value = "Sin cookies (modo público)"
            cookie_text.color = theme["text_secondary"]

        self._progress_bar = ft.ProgressBar(value=0, color=BLUE, bgcolor=ft.Colors.with_opacity(0.15, BLUE),
                                            bar_height=4)
        self._progress_text = ft.Text("", size=13, color=theme["text_secondary"])
        self._log_list = ft.ListView(spacing=2, auto_scroll=True, padding=8)
        log_box = ft.Container(self._log_list, height=220, bgcolor=theme["card_bg"], border_radius=4,
                               border=ft.border.all(1, theme["border_color"]))

        self._download_btn = btn(theme, "Descargar", ft.Icons.CLOUD_DOWNLOAD, None)
        self._cancel_btn = btn(theme, i18n.t("downloads.cancel"), ft.Icons.CANCEL, self._cancel,
                               bgcolor=theme["danger"], visible=False)

        self._cand_title = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"])
        self._cand_list = ft.Column([], spacing=2)
        self._cand_box = ft.Container(
            ft.Column([self._cand_title, self._cand_list], spacing=6), visible=False, padding=10, border_radius=4,
            border=ft.border.all(1, PLATFORM_COLORS["spotify"]), bgcolor=theme["surface_bg"])

        self._download_btn.on_click = self._start
        self._url_field.on_submit = self._start

        return ft.Container(
            content=ft.Column([self._url_box, self._platform_text, self._cand_box,
                               ft.Row([self._quality_dd, self._full_playlist_sw], wrap=True, spacing=16),
                               ft.Row([self._out_label, self._folder_btn], spacing=12),
                               ft.Row([self._download_btn, self._cancel_btn]), self._progress_bar,
                               self._progress_text,
                               ft.Row([ffmpeg_text, cookie_text], wrap=True, spacing=16, run_spacing=2), log_box],
                              spacing=12, scroll=ft.ScrollMode.AUTO),
            padding=ft.padding.only(left=PAGE_PAD, right=PAGE_PAD, top=14, bottom=8), expand=True)

    def close(self):
        """Al salir de la vista. Una descarga en marcha no se detiene."""
        self._alive = False

    def attach(self):
        """Si hay una descarga en marcha, esta pestaña pasa a poder cancelarla y a enseñar cómo acaba.

        Se llama cuando la vista está montada del todo, porque al acabar se usa `on_downloaded`.
        """
        with _DL_LOCK:
            if not _DL["running"]:
                return
            _DL["viewer"] = self
            self._set_running(True)
            self._set_progress(*_DL["progress"])
            if _DL["cancel"]:
                self._show_cancelling()

    def log(self, msg, color=None):
        with self._log_lock:
            # Se sustituye la lista: la que está en pantalla no se amplía en el sitio.
            lines = self._log_list.controls + [ft.Text(msg, size=13, color=color or self._theme["ok"],
                                                       selectable=True)]
            self._log_list.controls = lines[50:] if len(lines) > 300 else lines
            _upd(self._log_list)

    def _on_url_change(self, e):
        self._typed = e.data if isinstance(e.data, str) else (self._url_field.value or "")
        p = detect_platform(self._typed)
        self._url_box.border = ft.border.all(1, PLATFORM_COLORS.get(p, self._theme["border_color"]))
        names = {"youtube": "YouTube detectado", "soundcloud": "SoundCloud detectado",
                 "spotify": "Spotify detectado: se buscarán versiones en YouTube para que elijas"}
        self._platform_text.value = names.get(p, "")
        self._platform_text.visible = bool(self._platform_text.value)
        _upd(self._url_box, self._platform_text)

    def _on_quality_change(self, e):
        self._cfg["quality"] = self._quality_dd.value
        ds.save_data()

    def _set_progress(self, frac, text=None, color=None):
        self._progress_bar.value = frac
        if color:
            self._progress_bar.color = color
            self._progress_bar.bgcolor = ft.Colors.with_opacity(0.15, color)
        if text is not None:
            self._progress_text.value = text
        _upd(self._progress_bar, self._progress_text)

    def _set_running(self, flag):
        self._download_btn.disabled = flag
        self._cancel_btn.visible = flag
        self._cancel_btn.disabled = False
        _upd(self._download_btn, self._cancel_btn)

    # ---------------------------------------------------------------- carpeta de salida
    def _choose_output(self, e=None):
        self._pick_folder(i18n.t("downloads.picker_title"), self._set_output)

    def _set_output(self, folder):
        """Solo cambia dónde se guardan las descargas: la carpeta de la biblioteca no se toca.
        Una descarga en marcha sigue en la carpeta en la que empezó."""
        self._cfg["output_dir"] = folder
        ds.save_data()
        self._out_label.value = i18n.t("downloads.saving_in", folder=folder)
        _upd(self._out_label)

    # ---------------------------------------------------------------- descarga
    def _start(self, e=None):
        if _DL["running"]:
            return
        url = (self._url_field.value or self._typed or "").strip()
        platform = detect_platform(url)
        if not url or platform is None:
            snack(self._page, "Introduce un enlace válido de YouTube, Spotify o SoundCloud.")
            return
        if platform == "spotify":
            self._lookup_spotify(url)
            return
        self._hide_candidates()
        self._begin(url, platform, self._full_playlist_sw.value)

    def _begin(self, url, platform, full_playlist):
        out_dir = self._cfg["output_dir"]
        ds.ensure_folder(out_dir)
        checking = (None, i18n.t("downloads.checking"))
        with _DL_LOCK:
            _DL.update(running=True, cancel=False, viewer=self, progress=checking)
        self._set_progress(*checking, BLUE)
        self._set_running(True)
        quality = self._quality_dd.value
        _spawn(lambda: self._download(url, platform, out_dir, quality, full_playlist))

    def _download(self, url, platform, out_dir, quality, full_playlist):
        result, created = "failed", None
        single_video = False                              # se pidió la lista y solo ha llegado un vídeo
        failures = []                                     # las líneas de lo que ha fallado
        entry = None                                      # canción de lista en curso: (nombre, posición, total)
        in_a_row, stopped = 0, False
        try:
            import yt_dlp
            created = _Created(out_dir)
            wants_list = platform == "youtube" and full_playlist and asks_for_list(url)

            def stop_if_cancelled():
                if _DL["cancel"]:
                    raise yt_dlp.utils.DownloadCancelled("Cancelado por el usuario")

            def on_entry(info, *, incomplete=False):      # antes de descargar cada canción
                nonlocal single_video, entry
                stop_if_cancelled()
                position = info.get("playlist_autonumber")
                if position:                              # por si falla, se apunta cuál es
                    entry = (song_name(info, info.get("id")), position, info.get("n_entries"))
                # Solo vale la llamada de justo antes de descargar (incomplete=False): en las anteriores,
                # yt-dlp pasa sin «playlist_id» hasta los vídeos de una lista que ha reconocido.
                if wants_list and incomplete is False and not info.get("playlist_id"):
                    single_video = True
                    raise yt_dlp.utils.DownloadCancelled("Un vídeo suelto en vez de la lista")

            def on_progress(d):
                created.add(d.get("filename"))
                stop_if_cancelled()
                if d.get("status") == "downloading":
                    self._report(*progress_of(d))

            def on_postprocessor(d):
                nonlocal entry, in_a_row
                info = d.get("info_dict") or {}
                path = info.get("filepath")
                created.add(path)
                step = (d.get("postprocessor"), d.get("status"))
                if step == ("ExtractAudio", "started") and path:
                    created.add(os.path.splitext(path)[0] + ".mp3")
                    # ffmpeg no da porcentaje: la barra se queda en movimiento.
                    self._report(None, i18n.t("downloads.converting", song=song_name(info, path)))
                elif step == ("MoveFiles", "finished"):   # el último paso: esta canción ya está entera
                    created.item_finished()
                    entry, in_a_row = None, 0
                    self._report_finished(title_of(info, path))
                    if (info.get("playlist_autonumber") or 0) < (info.get("n_entries") or 0):
                        self._report(None, i18n.t("downloads.next_song"))
                stop_if_cancelled()

            def on_error(reason):
                nonlocal entry, in_a_row, stopped
                stop_if_cancelled()                       # un error tras pulsar «Cancelar» no es un fallo
                _log.warning("Falló una descarga: %s", reason)
                name, position, total = entry or (None, 0, None)
                entry = None                              # el siguiente fallo puede llegar sin aviso previo
                created.forget()                          # lo que deje se queda, aunque luego se cancele
                failures.append(self._report_failure(name, reason))
                in_a_row += 1
                if total and position >= total:           # era la última: no queda nada
                    return
                if in_a_row >= MAX_FAILURES_IN_A_ROW:
                    stopped = True
                    raise yt_dlp.utils.DownloadCancelled("Demasiados fallos seguidos")
                if total:
                    self._report(None, i18n.t("downloads.next_song"))

            convert = shutil.which("ffmpeg") is not None
            cookies = cookie_file() if platform == "youtube" else ""
            noplaylist = (platform == "youtube") and not full_playlist
            outtmpl = os.path.join(out_dir, "%(title)s.%(ext)s")
            opts = {
                "format": "bestaudio/best" if convert else "bestaudio[ext=m4a]/bestaudio/best",
                "noplaylist": noplaylist, "outtmpl": outtmpl, "quiet": True, "no_warnings": True,
                "match_filter": on_entry, "progress_hooks": [on_progress],
                "postprocessor_hooks": [on_postprocessor],
                # «only_download»: con True, una canción que falla al convertirse se daría por terminada.
                "ignoreerrors": "only_download", "logger": _YtErrors(on_error),
            }
            if convert:
                opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                                           "preferredquality": quality}]
            if cookies:
                opts["cookiefile"] = cookies
            stop_if_cancelled()
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            result = "failed" if failures else "ok"
        except Exception as ex:
            if _DL["cancel"]:
                result = "cancel"
                _log.debug("Descarga cancelada", exc_info=True)
            elif single_video:
                result = "single_video"
                _log.warning("Se pidió una lista y yt-dlp solo ha dado un vídeo: no se descarga")
            elif not stopped:
                _log.warning("Falló la descarga", exc_info=True)
                failures.append(self._report_failure(None, clean_reason(str(ex))))
        finally:
            self._end(result, failures, stopped, created, out_dir)

    def _end(self, result, failures, stopped, created, out_dir):
        kept, stuck = created.finished if created else 0, []
        try:
            # Se limpia antes de soltar la descarga: mientras tanto no puede empezar otra.
            if result == "cancel" and created:
                stuck = created.remove_leftovers()
        finally:
            with _DL_LOCK:
                viewer = _DL["viewer"] or self
                _DL.update(running=False, cancel=False, viewer=None, progress=None)
                viewer._show_end(result, failures, stopped, kept, stuck)
        if result == "ok" or kept:
            viewer._on_downloaded(out_dir)

    # ---------------------------------------------------------------- avance (desde el hilo de la descarga)
    def _report(self, frac, text):
        """Solo refresca si cambia lo que se ve (yt-dlp avisa muy seguido) y no pisa «Cancelando…»."""
        with _DL_LOCK:
            if _DL["cancel"] or _DL["progress"] == (frac, text):
                return
            _DL["progress"] = (frac, text)
            (_DL["viewer"] or self)._set_progress(frac, text)

    def _report_finished(self, title):
        with _DL_LOCK:
            (_DL["viewer"] or self).log(i18n.t("downloads.song_done", title=title))

    def _report_failure(self, song, reason):
        """Anota el fallo en el registro y devuelve la línea."""
        line = (i18n.t("downloads.failed_song", song=song, reason=reason) if song
                else i18n.t("downloads.failed_other", reason=reason))
        with _DL_LOCK:
            (_DL["viewer"] or self).log(line, self._theme["danger"])
        return line

    def _show_end(self, result, failures, stopped, kept, stuck):
        self._set_running(False)
        if result == "ok":
            self._set_progress(1.0, "✔ Completado", self._theme["ok"])
            self.log("✨ Descarga completada con éxito.\n")
        elif result == "failed":
            self._show_failed(failures, stopped, kept)
        elif result == "single_video":
            self._set_progress(0, i18n.t("downloads.single_video_status"))
            self.log(i18n.t("downloads.single_video"), self._theme["warn"])
        elif result == "cancel":
            self._set_progress(0, i18n.t("downloads.cancelled_status"))
            self.log(i18n.t("downloads.cancelled"), self._theme["warn"])
            if kept:
                self.log(i18n.t("downloads.kept", n=kept), self._theme["warn"])
            if stuck is None:
                self.log(i18n.t("downloads.not_checked"), self._theme["danger"])
            for name in stuck or []:
                self.log(i18n.t("downloads.not_removed", name=name), self._theme["danger"])

    def _show_failed(self, failures, stopped, kept):
        """Algo ha fallado, así que nunca «Completado». Cada fallo ya está en el registro."""
        if stopped:
            self.log(i18n.t("downloads.stopped", max=MAX_FAILURES_IN_A_ROW), self._theme["warn"])
        if kept:                                  # en una lista larga se pierden de vista: se repiten
            self.log(i18n.t("downloads.done_count", n=kept), self._theme["warn"])
            self.log(i18n.t("downloads.what_failed", count=len(failures)), self._theme["danger"])
            for line in failures:
                self.log(line, self._theme["danger"])
        if stopped:
            status = i18n.t("downloads.stopped_status", max=MAX_FAILURES_IN_A_ROW)
        elif kept:
            status = i18n.t("downloads.partial_status", n=len(failures))
        else:
            status = i18n.t("downloads.nothing_status")
        self._set_progress(1.0 if kept else 0, status, self._theme["warn" if kept else "danger"])

    # ---------------------------------------------------------------- cancelar
    def _cancel(self, e=None):
        with _DL_LOCK:
            if not _DL["running"] or _DL["cancel"]:
                return
            _DL["cancel"] = True
            self._show_cancelling()

    def _show_cancelling(self):
        self._cancel_btn.disabled = True
        _upd(self._cancel_btn)
        self._set_progress(self._progress_bar.value, i18n.t("downloads.cancelling"))

    # ---------------------------------------------------------------- Spotify
    # Su audio lleva DRM y no se descarga: se lee la ficha de la canción y el usuario elige entre
    # versiones de YouTube (modules/spotify_match.py puntúa duración, canal y título).
    def _hide_candidates(self):
        self._cand_box.visible = False
        self._cand_list.controls = []
        _upd(self._cand_box)

    def _choose_candidate(self, url):
        if _DL["running"]:
            return
        self._hide_candidates()
        self._begin(url, "youtube", False)

    def _candidate_tile(self, c):
        theme = self._theme
        entry = c["entry"]
        diff = "" if c["delta"] is None else (
            "misma duración" if c["delta"] == 0 else f"{c['delta']} s de diferencia")
        channel = entry.get("channel") or entry.get("uploader") or "canal desconocido"
        duration = fmt_time(entry.get("duration")) if entry.get("duration") else ""
        detail = " · ".join(p for p in (channel, duration, diff) if p)
        if c["best"]:
            detail = "Recomendada · " + detail
        return ft.ListTile(
            dense=True, on_click=lambda e, u=sm.watch_url(entry): self._choose_candidate(u),
            leading=ft.Icon(ft.Icons.CHECK_CIRCLE if c["best"] else (
                ft.Icons.HELP_OUTLINE if c["good"] else ft.Icons.WARNING_AMBER),
                color=theme["ok"] if c["good"] else theme["warn"]),
            title=ft.Text(entry.get("title", ""), size=13, color=theme["text_primary"], max_lines=2,
                          overflow=ft.TextOverflow.ELLIPSIS,
                          weight=ft.FontWeight.BOLD if c["best"] else ft.FontWeight.NORMAL),
            subtitle=ft.Text(detail, size=11, color=theme["text_secondary"], max_lines=1,
                             overflow=ft.TextOverflow.ELLIPSIS))

    def _show_candidates(self, info, ranked):
        dur = f" ({fmt_time(info['duration'])})" if info.get("duration") else ""
        head = f"Spotify: {info.get('artist', '')} — {info.get('title', '')}{dur}"
        if any(c["best"] for c in ranked):
            self._cand_title.value = head + ". Elige la versión que quieres descargar:"
        else:
            self._cand_title.value = head + ". Ninguna coincide con seguridad en duración: revisa antes de elegir."
        self._cand_list.controls = [self._candidate_tile(c) for c in ranked]
        self._cand_box.visible = True
        _upd(self._cand_title, self._cand_list, self._cand_box)

    def _lookup_spotify(self, url):
        if self._looking:
            return
        self._looking = True
        self._hide_candidates()
        self._download_btn.disabled = True
        self._set_progress(0, "Leyendo la canción de Spotify y buscando versiones en YouTube...", BLUE)
        _upd(self._download_btn)

        def run():
            try:
                info, ranked = sm.find_candidates(url)
                if not self._alive:
                    return
                if not ranked:
                    self.log("❌ No se encontró ninguna versión en YouTube.", self._theme["danger"])
                    self._set_progress(0, "")
                else:
                    self._set_progress(0, "Elige una versión en la lista.")
                    self._show_candidates(info, ranked)
            except ValueError as ex:
                self.log(f"❌ {ex}", self._theme["danger"])
                self._set_progress(0, "")
            except Exception as ex:
                _log.warning("Falló la búsqueda de candidatos de Spotify", exc_info=True)
                self.log(f"❌ Error: {ex}", self._theme["danger"])
                self._set_progress(0, "")
            finally:
                self._looking = False
                self._download_btn.disabled = False
                _upd(self._download_btn)
        _spawn(run)
