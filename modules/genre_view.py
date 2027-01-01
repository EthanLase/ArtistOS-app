"""
La pestaña «Géneros» de LaSelecta (ADR 0031): ver la música por géneros, clasificar la que no tiene y ordenar las
carpetas del PC. La lógica (agrupar, qué se mueve, mover y deshacer) está en `organize.py`, sin Flet.

    tab = GenreTab(page, theme, player, suggested=[...], artist_label=..., can_move=desktop,
                   on_changed=load_library, on_moved=..., busy=lambda: "" o el motivo para no mover ahora)
    tab.set_data(fichas)      # cada vez que se carga la Biblioteca; solo repinta si la pestaña se ve
    tab.show()                # al entrar en la pestaña

Cuatro pantallas dentro de la pestaña (`self.screen`): los géneros («home»), las canciones de uno («genre»),
clasificar de una en una («sort») y ordenar las carpetas («folders»).

- Cambiar un género guarda **solo en el catálogo**, como la ficha (ADR 0013).
- Cada vez que se pinta se montan listas de controles nuevas y se sustituyen (CLAUDE.md §5), dentro de `self.lock`.
  El `ListView` es el mismo mientras no se cambia de pantalla: uno nuevo volvería arriba del todo.
  `on_changed` y `on_moved` se llaman siempre **fuera** de él: usan el cerrojo de las listas de LaSelecta.
"""
import os
import sqlite3
import threading

import flet as ft

from modules import applog
from modules import catalog
from modules import i18n
from modules import library_scan
from modules import organize
from modules.library_list import BATCH, next_batch, normalize
from modules.ui_helpers import btn, confirm_dialog, field, form_dialog, panel, snack

_log = applog.get_logger("genre_view")

NO_GENRE = ""                      # la «clave» de las que no tienen género
MAX_CHIPS = 24                     # botones de género al clasificar; el resto se escribe


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def _spawn(fn):
    threading.Thread(target=fn, daemon=True, name="organize").start()


def kept_lines(kept):
    """Por qué se quedan donde están algunas canciones, una línea por motivo."""
    texts = {
        organize.IN_PLACE: lambda n: i18n.t("genres.kept_in_place", n=n),
        organize.NO_GENRE: lambda n: i18n.t("genres.kept_no_genre", n=n),
        organize.SUBFOLDER: lambda n: i18n.t("genres.kept_subfolder", n=n),
        organize.APP: lambda n: i18n.t("genres.kept_app", n=n),
        organize.IN_USE: lambda n: i18n.t("genres.kept_in_use", n=n),
        organize.USB: lambda n: i18n.t("genres.kept_usb", n=n),
        organize.DAW: lambda n: i18n.t("genres.kept_daw", n=n),
        organize.MISSING: lambda n: i18n.t("genres.kept_missing", n=n),
    }
    return [text(kept[reason]) for reason, text in texts.items() if kept.get(reason)]


class GenreTab:
    def __init__(self, page, theme, player, suggested=(), artist_label=lambda a: a, can_move=True,
                 on_changed=lambda: None, on_moved=lambda: None, busy=lambda: "", padding=None):
        self.page, self.theme, self.player = page, theme, player
        self.suggested, self.artist_label, self.can_move = list(suggested), artist_label, can_move
        self.on_changed, self.on_moved, self.busy = on_changed, on_moved, busy
        self.lock = threading.RLock()
        self.tracks, self.groups, self.without = [], [], []
        self.screen, self.key, self.visible = "home", NO_GENRE, False
        self.loaded, self.selected, self.buttons = BATCH, set(), {}
        self.skipped, self.history = [], []       # al clasificar: las que se dejan para luego y las ya puestas
        self.folders_off, self.subfolders, self.plan = set(), False, None
        self.moving, self.cancel = False, threading.Event()
        self.list_view = None
        self.body = ft.Column([], spacing=10, expand=True)
        self.container = ft.Container(self.body, padding=padding, expand=True)
        self.progress_bar = ft.ProgressBar(value=0, color=theme["accent"], bar_height=4)
        self.progress_text = ft.Text("", size=13, color=theme["text_secondary"])
        self._forget = player.add_listener(self.refresh_icons)

    def close(self):
        """Al salir de la vista. Lo que se esté moviendo sigue hasta acabar: a medias sería peor."""
        self._forget()

    # ------------------------------------------------------------ datos
    def set_data(self, tracks):
        """Las fichas de la Biblioteca cuyo archivo está."""
        with self.lock:
            self.tracks = list(tracks)
            self.groups, self.without = organize.groups(self.tracks)
            ids = {t["id"] for t in self.tracks}
            self.selected &= ids
            if self.screen == "genre" and not self._shown():
                self.screen, self.list_view = "home", None
            if self.visible and not self.moving and self.screen != "folders":
                self.render()

    def show(self):
        self.visible = True
        self.render()

    def go(self, screen, key=NO_GENRE):
        with self.lock:
            self.screen, self.key, self.list_view = screen, key, None
            self.loaded, self.plan = BATCH, None
            self.selected.clear()
            if screen == "sort":
                self.skipped, self.history = [], []
        if screen == "folders":
            self.render()                         # enseguida «Calculando…»; leer el disco puede tardar
            self.calculate()
        else:
            self.render()

    def _group(self):
        return next((g for g in self.groups if g["key"] == self.key), None)

    def _shown(self):
        if self.key == NO_GENRE:
            tracks = self.without
        else:
            group = self._group()
            tracks = group["tracks"] if group else []
        return sorted(tracks, key=lambda t: normalize(t["title"]))

    def genre_names(self):
        """Los géneros que se ofrecen: los que ya se usan, de más a menos canciones, y luego los propuestos."""
        used = [g["name"] for g in sorted(self.groups, key=lambda g: (-len(g["tracks"]), g["key"]))]
        keys = {g["key"] for g in self.groups}
        return used + [s for s in self.suggested if organize.genre_key(s) not in keys]

    def set_genre(self, ids, genre):
        """Guarda el género en el catálogo y recarga la Biblioteca. False si no se pudo."""
        try:
            catalog.set_tracks_genre(ids, self._known_spelling(genre))
        except (catalog.FolderError, sqlite3.Error, KeyError) as ex:
            _log.warning("No se pudo guardar el género de %s fichas", len(ids), exc_info=True)
            snack(self.page, i18n.t("genres.save_failed", error=ex))
            return False
        self.on_changed()
        return True

    def _known_spelling(self, genre):
        """«trap» pasa a «Trap» si ya se usa así: que no salgan dos veces el mismo."""
        key = organize.genre_key(genre)
        return next((n for n in self.genre_names() if organize.genre_key(n) == key), genre)

    # ------------------------------------------------------------ pintar
    def render(self):
        with self.lock:
            self.buttons = {}
            build = {"home": self._home, "genre": self._genre, "sort": self._sort, "folders": self._folders}
            self.body.controls = build[self.screen]()
            _upd(self.container)

    def _list(self, rows, spacing=0):
        if self.list_view is None:
            self.list_view = ft.ListView([], expand=True, padding=0)
        self.list_view.spacing, self.list_view.controls = spacing, rows
        return self.list_view

    def _text(self, value, size=13, bold=False, color=None, **kw):
        return ft.Text(value, size=size, weight=ft.FontWeight.W_600 if bold else None,
                       color=color or self.theme["text_secondary"], **kw)

    def _header(self, title, *extra):
        return ft.Row([
            ft.IconButton(ft.Icons.ARROW_BACK, tooltip=i18n.t("genres.back"), icon_color=self.theme["text_primary"],
                          on_click=lambda e: self.go("home")),
            self._text(title, size=17, bold=True, color=self.theme["text_primary"], expand=True, max_lines=1,
                       overflow=ft.TextOverflow.ELLIPSIS), *extra],
            vertical_alignment=ft.CrossAxisAlignment.CENTER)

    def _play_button(self, t, queue, size=30):
        def play(e):
            index = next((i for i, x in enumerate(queue) if x["id"] == t["id"]), 0)
            self.player.play(t, queue, i18n.t("genres.tab"), index)

        b = ft.IconButton(self._play_icon(t["path"]), icon_color=self.theme["accent"], icon_size=size, on_click=play)
        self.buttons.setdefault(t["path"], []).append(b)
        return b

    def _play_icon(self, path):
        playing = self.player.playing and path == self.player.current_path
        return ft.Icons.PAUSE_CIRCLE if playing else ft.Icons.PLAY_CIRCLE

    def refresh_icons(self):
        with self.lock:
            if not self.visible or not self.buttons:
                return
            for path, buttons in self.buttons.items():
                for b in buttons:
                    b.icon = self._play_icon(path)
            _upd(self.container)

    def _more(self, total, load):
        left = total - self.loaded
        if left <= 0:
            return []
        return [ft.Container(ft.TextButton(i18n.t("library.load_more", count=min(BATCH, left), left=left),
                                           icon=ft.Icons.EXPAND_MORE, on_click=load),
                             alignment=ft.alignment.center, data="more")]

    def _load_more(self, e=None):
        self.loaded += BATCH
        self.render()

    def _line(self, content, on_click=None):
        return ft.Container(content, padding=ft.padding.symmetric(horizontal=6, vertical=5), on_click=on_click,
                            border=ft.border.only(bottom=ft.BorderSide(1, self.theme["border_color"])))

    # ------------------------------------------------------------ los géneros
    def _home(self):
        theme, n = self.theme, len(self.without)
        actions = []
        if n:
            actions.append(btn(theme, i18n.t("genres.sort_button", n=n), ft.Icons.PLAYLIST_ADD_CHECK,
                               lambda e: self.go("sort")))
        if self.can_move and self.groups:
            actions.append(btn(theme, i18n.t("genres.folders_button"), ft.Icons.DRIVE_FILE_MOVE_OUTLINE,
                               lambda e: self.go("folders"), bgcolor=theme["neutral_btn"]))
        undo = self._undo_button()
        out = [self._text(i18n.t("genres.help") if self.tracks else i18n.t("genres.empty")),
               ft.Row(actions + ([undo] if undo else []), spacing=8, run_spacing=6, wrap=True)]

        def row(name, count, key, icon, color):
            return self._line(ft.Row([
                ft.Icon(icon, color=color, size=22),
                self._text(name, size=14, bold=True, color=theme["text_primary"], expand=True, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS),
                self._text(i18n.t("genres.songs", n=count)),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=theme["text_secondary"], size=20),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER), lambda e: self.go("genre", key))

        rows = [row(i18n.t("genres.none"), n, NO_GENRE, ft.Icons.HELP_OUTLINE, theme["text_secondary"])] if n else []
        rows += [row(g["name"], len(g["tracks"]), g["key"], ft.Icons.FOLDER, theme["accent"]) for g in self.groups]
        return out + [self._list(rows)]

    # ------------------------------------------------------------ las canciones de un género
    def _genre(self):
        tracks, group = self._shown(), self._group()
        name = group["name"] if group else i18n.t("genres.none")
        rename = [ft.TextButton(i18n.t("genres.rename"), icon=ft.Icons.EDIT,
                                on_click=lambda e: self.rename_dialog())] if group else []
        queue = tracks

        def row(t):
            def toggle(e):
                with self.lock:
                    (self.selected.add if e.control.value else self.selected.discard)(t["id"])
                    self._refresh_selection()

            return self._line(ft.Row([
                ft.Checkbox(value=t["id"] in self.selected, active_color=self.theme["accent"],
                            tooltip=i18n.t("library.select_tooltip"), on_change=toggle),
                self._play_button(t, queue),
                self._names(t),
                ft.IconButton(ft.Icons.EDIT_NOTE, tooltip=i18n.t("genres.change"),
                              icon_color=self.theme["text_secondary"], on_click=lambda e: self.choose_genre([t])),
            ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        self.change_btn = btn(self.theme, "", ft.Icons.EDIT_NOTE, lambda e: self.choose_genre(
            [t for t in self._shown() if t["id"] in self.selected]))
        self._refresh_selection(send=False)

        def select_all(e):
            with self.lock:
                ids = {t["id"] for t in self._shown()}
                self.selected = set() if self.selected >= ids else ids
            self.render()

        return [self._header(f"{name} · {len(tracks)}", *rename),
                ft.Row([ft.TextButton(i18n.t("genres.select_all"), icon=ft.Icons.SELECT_ALL, on_click=select_all),
                        self.change_btn], spacing=8, run_spacing=6, wrap=True),
                self._list([row(t) for t in next_batch(tracks, 0, self.loaded)]
                           + self._more(len(tracks), self._load_more))]

    def _names(self, t, size=14):
        return ft.Column([
            self._text(t["title"], size=size, bold=True, color=self.theme["text_primary"], max_lines=1,
                       overflow=ft.TextOverflow.ELLIPSIS),
            self._text(self.artist_label(t.get("artist", "")), size=size - 2, max_lines=1,
                       overflow=ft.TextOverflow.ELLIPSIS)], spacing=2, expand=True)

    def _refresh_selection(self, send=True):
        n = len(self.selected)
        self.change_btn.text, self.change_btn.visible = i18n.t("genres.change_selected", n=n), bool(n)
        if send:
            _upd(self.change_btn)

    def choose_genre(self, tracks):
        """Elegir un género de la lista o escribir uno nuevo, para una o varias canciones."""
        if not tracks:
            return None
        theme = self.theme
        none = "__none__"
        dd = ft.Dropdown(label=i18n.t("genres.pick"), bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                         border_color=theme["border_color"],
                         options=[ft.dropdown.Option(key=n, text=n) for n in self.genre_names()]
                         + [ft.dropdown.Option(key=none, text=i18n.t("genres.none"))])
        new_in = field(theme, i18n.t("genres.new_hint"))

        def ok():
            genre = (new_in.value or "").strip() or dd.value
            if not genre:
                snack(self.page, i18n.t("genres.pick_one"))
                return False
            if not self.set_genre([t["id"] for t in tracks], "" if genre == none else genre):
                return False
            with self.lock:
                self.selected.clear()
            self.render()
            return True

        title = i18n.t("genres.change_title", title=tracks[0]["title"]) if len(tracks) == 1 \
            else i18n.t("genres.change_title_many", n=len(tracks))
        return form_dialog(self.page, theme, title, [dd, new_in], i18n.t("library.save"), ok)

    def rename_dialog(self):
        """Cambia el nombre de un género en todas sus canciones; con el nombre de otro, se juntan."""
        group = self._group()
        if group is None:
            return None
        name_in = field(self.theme, i18n.t("library.name_hint"), value=group["name"], autofocus=True)

        def ok():
            name = " ".join((name_in.value or "").split())
            if not organize.genre_key(name):
                snack(self.page, i18n.t("library.label_empty"))
                return False
            ids = [t["id"] for t in group["tracks"]]
            if organize.genre_key(name) == group["key"]:
                try:                                       # solo mayúsculas o tildes: tal como lo ha escrito
                    catalog.set_tracks_genre(ids, name)
                except (catalog.FolderError, sqlite3.Error, KeyError) as ex:
                    snack(self.page, i18n.t("genres.save_failed", error=ex))
                    return False
                self.on_changed()
            else:
                with self.lock:
                    self.key = organize.genre_key(name)    # antes de recargar: la pantalla sigue en el género
                if not self.set_genre(ids, name):
                    self.key = group["key"]
                    return False
            return True

        return form_dialog(self.page, self.theme, i18n.t("library.rename_title", name=group["name"]),
                           [name_in, self._text(i18n.t("genres.rename_help"), size=12)], i18n.t("library.save"), ok)

    # ------------------------------------------------------------ clasificar de una en una
    def _pending(self):
        """Las que quedan por clasificar, con las saltadas al final."""
        tracks = sorted(self.without, key=lambda t: normalize(t["title"]))
        later = {tid: i for i, tid in enumerate(self.skipped)}
        return [t for t in tracks if t["id"] not in later] + \
            sorted((t for t in tracks if t["id"] in later), key=lambda t: later[t["id"]])

    def _sort(self):
        theme, pending = self.theme, self._pending()
        back = ft.TextButton(i18n.t("genres.previous"), icon=ft.Icons.UNDO, on_click=self.previous,
                             disabled=not self.history)
        if not pending:
            return [self._header(i18n.t("genres.sort_title")),
                    panel(theme, ft.Column([
                        ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, size=32, color=theme["ok"]),
                        self._text(i18n.t("genres.sort_done"), size=14, color=theme["text_primary"]), back,
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10), padding=28,
                        alignment=ft.alignment.center)]
        t = pending[0]
        other = field(theme, i18n.t("genres.new_hint"), width=260, height=48, content_padding=10,
                      on_submit=lambda e: self.classify(t, other.value))
        names = self.genre_names()[:MAX_CHIPS]
        card = panel(theme, ft.Column([
            ft.Row([self._play_button(t, pending, size=44), self._names(t, size=16)], spacing=10,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self._text(t["path"], size=12, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
        ], spacing=8))
        chips = ft.Row([ft.OutlinedButton(
            n, on_click=lambda e, n=n: self.classify(t, n),
            style=ft.ButtonStyle(color=theme["text_primary"], side=ft.BorderSide(1, theme["border_color"]),
                                 shape=ft.RoundedRectangleBorder(radius=4))) for n in names],
            wrap=True, spacing=8, run_spacing=8)
        return [self._header(i18n.t("genres.sort_title")),
                ft.Column([
                    self._text(i18n.t("genres.sort_left", n=len(pending))), card, chips,
                    ft.Row([other, btn(theme, i18n.t("genres.sort_save"), ft.Icons.CHECK,
                                       lambda e: self.classify(t, other.value), bgcolor=theme["neutral_btn"])],
                           wrap=True, spacing=8, run_spacing=6),
                    ft.Row([back, ft.TextButton(i18n.t("genres.skip"), icon=ft.Icons.SKIP_NEXT,
                                                on_click=lambda e: self.skip(t), disabled=len(pending) < 2)],
                           wrap=True, spacing=8),
                ], spacing=14, scroll=ft.ScrollMode.AUTO, expand=True)]

    def _follow(self, was_playing):
        """Si se estaba escuchando la que se acaba de clasificar, suena la siguiente."""
        pending = self._pending()
        if was_playing and pending:
            self.player.play(pending[0], pending, i18n.t("genres.tab"), 0)

    def _is_playing(self, t):
        return bool(self.player.playing) and self.player.current_path == t["path"]

    def classify(self, t, genre):
        if not organize.genre_key(genre):
            snack(self.page, i18n.t("genres.pick_one"))
            return
        if t["id"] not in {x["id"] for x in self.without}:
            return                                # doble clic: ya está clasificada
        playing = self._is_playing(t)
        with self.lock:
            self.history = self.history + [t["id"]]
        if not self.set_genre([t["id"]], genre):
            with self.lock:
                self.history = self.history[:-1]
            return
        self._follow(playing)

    def skip(self, t):
        playing = self._is_playing(t)
        with self.lock:
            self.skipped = [i for i in self.skipped if i != t["id"]] + [t["id"]]
        self.render()
        self._follow(playing)

    def previous(self, e=None):
        """Deshace la última clasificación: esa canción vuelve a quedar sin género y la primera."""
        with self.lock:
            if not self.history:
                return
            last, self.history = self.history[-1], self.history[:-1]
            pending = [t["id"] for t in self._pending()]
            self.skipped = pending                # todas detrás de la que vuelve
        self.set_genre([last], "")

    # ------------------------------------------------------------ ordenar las carpetas del PC
    def calculate(self):
        """Lee el disco y prepara la vista previa."""
        try:
            ids = {f["id"] for f in catalog.folders()} - self.folders_off
            plan = organize.preview(ids, self.subfolders)
        except Exception as ex:
            _log.warning("No se pudo preparar el orden de las carpetas", exc_info=True)
            snack(self.page, i18n.t("genres.preview_failed", error=ex))
            plan = {"moves": [], "kept": {}}
        with self.lock:
            if self.screen != "folders":
                return
            self.plan, self.loaded = plan, BATCH
        self.render()

    def _folders(self):
        theme, plan = self.theme, self.plan
        out = [self._header(i18n.t("genres.folders_title"))]
        if self.moving:
            return out + [self.progress_text, self.progress_bar,
                          ft.Row([btn(theme, i18n.t("library.scan_cancel"), ft.Icons.CANCEL,
                                      lambda e: self.cancel.set(), bgcolor=theme["danger"])])]
        try:
            folders = catalog.folders()
        except sqlite3.Error:
            _log.warning("No se pudieron leer las carpetas del catálogo", exc_info=True)
            folders = []

        def toggle(folder_id, on):
            (self.folders_off.discard if on else self.folders_off.add)(folder_id)
            self._recalculate()

        def set_subfolders(e):
            self.subfolders = bool(e.control.value)
            self._recalculate()

        options = [ft.Checkbox(label=f["path"], value=f["id"] not in self.folders_off, active_color=theme["accent"],
                               on_change=lambda e, fid=f["id"]: toggle(fid, bool(e.control.value)))
                   for f in folders] if len(folders) > 1 else []
        options.append(ft.Switch(label=i18n.t("genres.subfolders"), value=self.subfolders,
                                 active_color=theme["accent"], on_change=set_subfolders))
        rows = [self._text(i18n.t("genres.folders_help")), *options]
        if plan is None:
            return out + [self._list(rows + [self._text(i18n.t("genres.calculating"))], spacing=6)]
        moves = plan["moves"]
        move_btn = btn(theme, i18n.t("genres.move_button", n=len(moves)), ft.Icons.DRIVE_FILE_MOVE,
                       self.confirm_move, disabled=not moves)
        undo = self._undo_button()
        summary = i18n.t("genres.will_move", n=len(moves)) if moves else i18n.t("genres.nothing_to_move")
        rows.append(self._text(summary, size=14, bold=True, color=theme["text_primary"]))
        rows += [self._text("· " + line, size=12) for line in kept_lines(plan["kept"])]
        rows += [self._move_row(m) for m in next_batch(moves, 0, self.loaded)]
        rows += self._more(len(moves), self._load_more)
        return out + [ft.Row([move_btn] + ([undo] if undo else []), wrap=True, spacing=8, run_spacing=6),
                      self._list(rows, spacing=6)]

    def _recalculate(self):
        with self.lock:
            self.plan = None
        self.render()
        self.calculate()

    def _move_row(self, m):
        """De dónde a dónde va, sin repetir la carpeta de la Biblioteca (sale entera al poner el ratón)."""
        name = os.path.basename(m["root"].rstrip("\\/")) or m["root"]

        def short(path):
            return os.path.join(name, os.path.relpath(path, m["root"]))

        return self._line(ft.Column([
            self._text(short(m["src"]), size=12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, tooltip=m["src"]),
            ft.Row([ft.Icon(ft.Icons.SUBDIRECTORY_ARROW_RIGHT, size=16, color=self.theme["accent"]),
                    self._text(short(m["dst"]), color=self.theme["text_primary"], expand=True, max_lines=1,
                               overflow=ft.TextOverflow.ELLIPSIS, tooltip=m["dst"])], spacing=6),
        ], spacing=2))

    def confirm_move(self, e=None):
        moves = list((self.plan or {}).get("moves") or ())
        if not moves or self.moving:
            return None
        reason = self.busy()
        if reason:
            snack(self.page, reason)
            return None
        return confirm_dialog(self.page, self.theme, i18n.t("genres.confirm_title", n=len(moves)),
                              i18n.t("genres.confirm_text"), lambda: self._start(
                                  lambda: self._move(moves), [m["src"] for m in moves]),
                              ok_text=i18n.t("genres.confirm_ok"))

    def _start(self, work, paths):
        """Lanza `work` en un hilo, parando antes la música si lo que suena se va a mover (Windows no mueve un
        archivo abierto)."""
        with self.lock:
            if self.moving:
                return
            self.moving, self.cancel = True, threading.Event()
            self.screen, self.list_view = "folders", None
            self.progress_bar.value = 0
            self.progress_text.value = i18n.t("genres.moving", done=0, total=len(paths))
        current = self.player.current_path
        if current and catalog.path_key(current) in {catalog.path_key(p) for p in paths}:
            self.player.stop()
        self.render()

        def run():
            text = ""
            try:
                text = work()
            except library_scan.ScanBusy:
                text = i18n.t("genres.scan_busy")
            except Exception as ex:
                _log.warning("No se pudo ordenar la música", exc_info=True)
                text = i18n.t("genres.move_failed", error=ex)
            try:
                self.on_moved()            # antes de dejar mover otra vez: las tracklists ya tienen las rutas nuevas
            except Exception:
                _log.warning("No se pudo recargar la Biblioteca tras ordenar", exc_info=True)
            with self.lock:
                self.moving = False
                if self.screen == "folders":
                    self.screen, self.plan, self.list_view = "home", None, None
            self.render()
            snack(self.page, text, duration=8000)

        _spawn(run)

    def _on_progress(self, done, total, path):
        if done % 10 and done != total:
            return
        self.progress_bar.value = done / total
        self.progress_text.value = i18n.t("genres.moving", done=done, total=total)
        _upd(self.progress_bar, self.progress_text)

    def _repath(self, pairs):
        """La cola del reproductor sigue valiendo: sus temas pasan a la ruta nueva."""
        new = {catalog.path_key(a): b for a, b in pairs}
        for t in self.player.queue:
            dst = new.get(catalog.path_key(t["path"])) if t.get("path") else None
            if dst:
                t["path"] = dst

    def _move(self, moves):
        result = organize.apply(moves, self._on_progress, self.cancel)
        self._repath(result["moved"])
        text = i18n.t("genres.moved", n=len(result["moved"]))
        if result["cancelled"]:
            text += " " + i18n.t("genres.cancelled")
        return text + self._failures(result["failed"])

    def _failures(self, failed):
        if not failed:
            return ""
        return " " + i18n.t("genres.some_failed", n=len(failed), name=os.path.basename(failed[0][0]))

    def _undo_button(self):
        if not self.can_move:
            return None
        try:
            last = organize.last_batch()
        except (sqlite3.Error, ValueError):
            _log.warning("No se pudo leer lo último que se ordenó", exc_info=True)
            return None
        if not last:
            return None
        return btn(self.theme, i18n.t("genres.undo", n=last["count"]), ft.Icons.UNDO, self.confirm_undo,
                   bgcolor=self.theme["neutral_btn"])

    def confirm_undo(self, e=None):
        reason = self.busy()
        if reason:
            snack(self.page, reason)
            return None
        log = catalog.organize_log()
        if not log or self.moving:
            return None
        paths = [m[2] for m in log[-1]["moves"]]
        return confirm_dialog(self.page, self.theme, i18n.t("genres.undo_title"),
                              i18n.t("genres.undo_text", n=len(paths)), lambda: self._start(self._undo, paths),
                              ok_text=i18n.t("genres.undo_ok"))

    def _undo(self):
        result = organize.undo(self._on_progress)
        self._repath(result["moved"])
        text = i18n.t("genres.undone", n=len(result["moved"]))
        if result["gone"]:
            text += " " + i18n.t("genres.undo_gone", n=result["gone"])
        return text + self._failures(result["failed"])
