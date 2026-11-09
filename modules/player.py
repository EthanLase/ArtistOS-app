"""
Reproductor global de ArtistOS.

Una única instancia por sesión (page.data["player"]). El audio (ft.Audio) vive en page.overlay, que
NO se recrea al cambiar de módulo, así que la música sigue sonando al navegar. Cada vista que construye
main.py recibe una barra de reproducción (decorate_view) enlazada a este mismo estado.

Uso desde un módulo:
    player = get_player(page)
    player.play({"path": ..., "title": ..., "artist": ...}, queue=[...], source="Biblioteca", index=3)
    remove = player.add_listener(callback)      # avisos de cambio; llamar a remove() al salir de la vista
"""
import os
import flet as ft


def _fmt(ms):
    s = int((ms or 0) / 1000)
    return f"{s // 60}:{s % 60:02d}"


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            pass


def get_player(page):
    player = page.data.get("player")
    if player is None:
        player = Player(page)
        page.data["player"] = player
    return player


class Player:
    def __init__(self, page):
        self.page = page
        self.ctl = None            # ft.Audio activo (en page.overlay)
        self.track = None          # dict del tema actual: path, title, artist
        self.queue = []
        self.index = -1
        self.source = ""
        self.playing = False
        self.duration_ms = 0
        self.position_ms = 0
        self.dragging = False
        self.listeners = []
        self.ui = None             # controles de la barra de la vista actual

    # ------------------------------------------------------------ estado público
    @property
    def current_path(self):
        return self.track.get("path") if self.track else None

    def add_listener(self, fn):
        self.listeners.append(fn)

        def remove():
            if fn in self.listeners:
                self.listeners.remove(fn)
        return remove

    def _notify(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:
                pass

    # ------------------------------------------------------------ control
    def play(self, track, queue=None, source="", index=None, restart=False):
        """Reproduce 'track'. Si ya es el tema cargado (y no se pide restart) alterna pausa/reanudar.
        Con 'queue' define la cola (siguiente/anterior y avance automático). Devuelve False si falla."""
        if not restart and self.ctl is not None and self.current_path == track.get("path"):
            self.toggle_pause()
            return True
        if queue is not None:
            self.queue = list(queue)
            self.source = source
            if index is None:
                index = next((i for i, x in enumerate(self.queue) if x.get("path") == track.get("path")), 0)
            self.index = index
        else:
            self.queue, self.source, self.index = [track], source, 0
        return self._start(track)

    def _start(self, track):
        path = track.get("path")
        if not path or not os.path.isfile(path):
            return False
        self._release_audio()
        ctl = ft.Audio(src=path, autoplay=True, on_duration_changed=self._on_duration,
                       on_position_changed=self._on_position, on_state_changed=self._on_state)
        self.ctl, self.track = ctl, track
        self.playing, self.duration_ms, self.position_ms = True, 0, 0
        self.page.overlay.append(ctl)
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            pass
        return True

    def _release_audio(self):
        ctl, self.ctl = self.ctl, None
        if ctl is not None:
            try:
                ctl.pause()
            except Exception:
                pass
            try:
                self.page.overlay.remove(ctl)
            except ValueError:
                pass

    def toggle_pause(self, e=None):
        if self.ctl is None:
            return
        try:
            if self.playing:
                self.ctl.pause()
            else:
                self.ctl.resume()
            self.playing = not self.playing
        except Exception:
            pass
        self._apply_ui()
        self._notify()

    def stop(self, e=None):
        """Detiene, vacía la cola y oculta la barra."""
        self._release_audio()
        self.track, self.queue, self.index, self.source = None, [], -1, ""
        self.playing, self.duration_ms, self.position_ms = False, 0, 0
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            pass

    def _advance(self, delta):
        i = self.index + delta
        while 0 <= i < len(self.queue):
            if self._start(self.queue[i]):
                self.index = i
                self._apply_ui()
                return True
            i += delta  # salta temas cuyo archivo falta
        return False

    def next(self, e=None, auto=False):
        if self.queue and self._advance(1):
            return
        if auto:
            self.stop()  # fin de la cola

    def prev(self, e=None):
        if self.queue and self.index > 0 and self.position_ms < 3000 and self._advance(-1):
            return
        self.seek(0)

    def seek(self, ms):
        if self.ctl is not None:
            try:
                self.ctl.seek(int(ms))
            except Exception:
                pass

    # ------------------------------------------------------------ eventos del audio
    def _on_duration(self, e):
        if e.control is not self.ctl:
            return
        try:
            ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        if ms > 0:
            self.duration_ms = ms
            self._apply_position()

    def _on_position(self, e):
        if e.control is not self.ctl or self.dragging:
            return
        try:
            self.position_ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        self._apply_position()

    def _on_state(self, e):
        if e.control is not self.ctl:
            return  # evento de un audio ya sustituido
        st = str(e.data).lower()
        if st == "playing":
            self.playing = True
        elif st == "paused":
            self.playing = False
        elif st == "completed":
            self.playing = False
            self.next(auto=True)  # avance automático por la cola
            return
        else:
            return
        self._apply_ui()
        self._notify()

    # ------------------------------------------------------------ barra de la interfaz
    def decorate_view(self, view, theme):
        """Añade la barra al pie de la vista (sin que el módulo tenga que saberlo)."""
        bar = self._build_bar(theme)
        original = list(view.controls)
        view.controls = [ft.Column([ft.Column(original, expand=True, spacing=0), bar],
                                   expand=True, spacing=0)]

    def _build_bar(self, theme):
        ui = {}
        ui["prev"] = ft.IconButton(ft.Icons.SKIP_PREVIOUS, icon_color=theme["text_secondary"], icon_size=22,
                                   tooltip="Anterior", on_click=self.prev)
        ui["play"] = ft.IconButton(ft.Icons.PLAY_ARROW, icon_color=theme["accent"], icon_size=30,
                                   tooltip="Reproducir / pausar", on_click=self.toggle_pause)
        ui["next"] = ft.IconButton(ft.Icons.SKIP_NEXT, icon_color=theme["text_secondary"], icon_size=22,
                                   tooltip="Siguiente", on_click=self.next)
        ui["stop"] = ft.IconButton(ft.Icons.CLOSE, icon_color=theme["text_secondary"], icon_size=20,
                                   tooltip="Detener y cerrar", on_click=self.stop)
        ui["title"] = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                              max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        ui["sub"] = ft.Text("", size=11, color=theme["text_secondary"], max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS)
        ui["time"] = ft.Text("0:00 / 0:00", size=11, color=theme["text_secondary"])
        ui["slider"] = ft.Slider(min=0, max=1, value=0, active_color=theme["accent"], expand=True,
                                 on_change_start=self._drag_start, on_change_end=self._drag_end)
        ui["box"] = ft.Container(
            content=ft.Row([
                ui["prev"], ui["play"], ui["next"],
                ft.Column([ui["title"], ui["sub"], ft.Row([ui["slider"], ui["time"]], spacing=6)],
                          spacing=0, expand=True),
                ui["stop"],
            ], spacing=0),
            padding=ft.padding.symmetric(horizontal=10, vertical=4),
            margin=ft.margin.only(left=10, right=10, bottom=8, top=4),
            bgcolor=theme["surface_bg"], border_radius=10, border=ft.border.all(1, theme["border_color"]),
            visible=False)
        self.ui = ui
        self._apply_ui(send=False)
        return ui["box"]

    def _drag_start(self, e):
        self.dragging = True

    def _drag_end(self, e):
        self.dragging = False
        if self.ui:
            self.seek(self.ui["slider"].value)

    def _apply_position(self):
        ui = self.ui
        if not ui:
            return
        top = max(self.duration_ms, 1)
        ui["slider"].max = top
        ui["slider"].value = min(self.position_ms, top)
        ui["time"].value = f"{_fmt(self.position_ms)} / {_fmt(self.duration_ms)}"
        _upd(ui["slider"], ui["time"])

    def _apply_ui(self, send=True):
        ui = self.ui
        if not ui:
            return
        t = self.track
        ui["box"].visible = t is not None
        if t:
            artist = t.get("artist")
            ui["title"].value = f"{artist} — {t.get('title', '')}" if artist and artist != "Desconocido" \
                else t.get("title", "")
            if self.source:
                n = len(self.queue)
                ui["sub"].value = f"{self.source} · {self.index + 1}/{n}" if n > 1 else self.source
            else:
                ui["sub"].value = ""
        ui["play"].icon = ft.Icons.PAUSE if self.playing else ft.Icons.PLAY_ARROW
        ui["prev"].disabled = ui["next"].disabled = len(self.queue) < 2
        top = max(self.duration_ms, 1)
        ui["slider"].max = top
        ui["slider"].value = min(self.position_ms, top)
        ui["time"].value = f"{_fmt(self.position_ms)} / {_fmt(self.duration_ms)}"
        if send:
            _upd(ui["box"])
