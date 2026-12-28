"""
La lista de la Biblioteca en pantalla (tarea 11 de LaSelecta): búsqueda, orden, filtros y carga por tandas.

La lógica (qué fichas se ven y en qué orden) está en `library_list.py`, sin Flet. Aquí solo se pinta.
LaSelecta le pasa lo que es suyo: el cerrojo de sus listas, los botones de reproducir y el menú de cada fila.

    view = LibraryList(page, theme, lock, chips=track_chips, play_button=..., menu_items=..., on_reset=...,
                       width=page.width)
    view.set_data(fichas, carpetas, tipos, etiquetas)   # al cargar el catálogo; después, view.render()
    view.set_width(page.width)           # en cada cambio de tamaño (al construir va en `width`)

Selección múltiple (tarea 13): `selected` guarda ids y no cambia al buscar o filtrar; la barra
(`selection_bar`, que LaSelecta coloca encima de la cabecera) dice cuántas hay, cuántas no se ven y llama a
`bulk[...]` ("type", "tags", "tracklist", "write") con **todas** las seleccionadas, también las ocultas.

Regla de las listas (CLAUDE.md §5): la lista de la pantalla nunca cambia en el sitio. Repintar y añadir una
tanda montan una lista nueva y la sustituyen, siempre dentro de `lock`.
"""
import flet as ft

from modules import applog
from modules import i18n
from modules import catalog
from modules import library_list as ll
from modules.library_samples import permission_label
from modules.musickeys import camelot
from modules.ui_helpers import PAGE_PAD, field, fmt_time

_log = applog.get_logger("library_view")

SELECT_W = 40                                # la casilla de selección de cada fila
PLAY_W, MENU_W = 48, 40                      # lo que ocupan el botón de reproducir y el menú de cada fila
COLUMNS = (                                  # (clave, ancho) de las columnas fijas, por orden
    ("type", 110), ("bpm", 52), ("key", 92), ("duration", 56), ("genre", 120), ("tags", 140), ("folder", 150),
)
HIDDEN = {"medium": ("genre", "tags", "folder"), "large": ("tags", "folder")}     # las que no caben
UNSORTED = ("tags",)                        # columnas sin orden: su cabecera es solo un texto
LOAD_MORE_MARGIN = 400                       # px antes del final a los que se pide la siguiente tanda


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def sort_labels():
    return {
        "title": i18n.t("library.sort_title"), "artist": i18n.t("library.sort_artist"),
        "type": i18n.t("library.sort_type"),
        "bpm": i18n.t("library.sort_bpm"), "key": i18n.t("library.sort_key"),
        "duration": i18n.t("library.sort_duration"), "genre": i18n.t("library.sort_genre"),
        "album": i18n.t("library.sort_album"), "added": i18n.t("library.sort_added"),
        "folder": i18n.t("library.sort_folder"),
    }


def type_name(kind):
    """El nombre que se enseña de un tipo del catálogo: el que le dio el usuario o, en un tipo inicial sin
    renombrar, el suyo traducido."""
    if kind.get("name"):
        return kind["name"]
    builtin = {
        "beat": i18n.t("library.type_beat"), "own_song": i18n.t("library.type_own_song"),
        "dj_music": i18n.t("library.type_dj_music"), "sample": i18n.t("library.type_sample"),
    }
    return builtin.get(kind.get("builtin"), "")


def key_label(track):
    """«Am · 8A», o solo lo que haya."""
    key = track.get("key") or ""
    code = camelot(key)
    return f"{key} · {code}" if key and code else key


class LibraryList:
    def __init__(self, page, theme, lock, chips, play_button, menu_items, on_reset=lambda: None,
                 artist_label=lambda a: a, width=None, bulk=None, on_open=None):
        self.page, self.theme, self.lock = page, theme, lock
        self.chips, self.play_button, self.menu_items = chips, play_button, menu_items
        self.on_reset, self.artist_label = on_reset, artist_label
        self.on_open = on_open                   # pulsar el título abre la ficha (tarea 14)
        self.query = ll.Query()
        self.tracks, self.index, self.folders, self.folder_names = [], ll.SearchIndex(), [], {}
        self.types, self.tags, self.type_names, self.tag_names = [], [], {}, {}
        self.shown, self.loaded = [], 0
        self.selected, self.bulk = set(), dict(bulk or {})
        self.layout = ll.layout_for(width)
        self.panel_open = False                  # cerrado al entrar: abierto dejaba una sola pista a la vista

        labels = sort_labels()
        self.width = width
        self.search_field = field(theme, i18n.t("library.search_hint"), text_size=14, content_padding=10, height=48,
                                  prefix_icon=ft.Icons.SEARCH, on_change=self._on_search)
        self.sort_dd = ft.Dropdown(options=[ft.dropdown.Option(k, labels[k]) for k in ll.SORT_KEYS],
                                   value=self.query.sort, width=150, height=48, content_padding=10, text_size=14,
                                   bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                                   border_color=theme["border_color"], on_change=self._on_sort_dd)
        self.order_btn = ft.IconButton(on_click=self._toggle_order, icon_color=theme["text_secondary"], width=36)
        compact = ft.ButtonStyle(color=theme["text_primary"], padding=ft.padding.symmetric(horizontal=8))
        self.filters_btn = ft.TextButton(icon=ft.Icons.FILTER_LIST, on_click=self._toggle_panel, style=compact)
        # Los botones del módulo (Añadir carpeta, Refrescar…) van plegados tras «Más»: se usan de vez en cuando y,
        # siempre a la vista, le quitaban el sitio a la lista. Sin carpetas en la Biblioteca salen abiertos.
        self.actions_open = False
        self.actions_btn = ft.IconButton(ft.Icons.MORE_HORIZ, tooltip=i18n.t("library.actions"), width=40,
                                         icon_color=theme["text_primary"], on_click=self._toggle_actions,
                                         visible=False)
        self.actions_box = ft.Container(visible=False)
        self.toolbar = ft.Row([self.search_field, self.sort_dd, self.order_btn, self.filters_btn, self.actions_btn],
                              spacing=8, run_spacing=6,
                              vertical_alignment=ft.CrossAxisAlignment.CENTER)

        self.folder_boxes = ft.Column([], spacing=0)
        self.type_boxes = ft.Column([], spacing=0)
        self.tag_boxes = ft.Column([], spacing=0)
        self.permission_boxes = ft.Column([], spacing=0)

        def title(key_text):
            return ft.Text(key_text, size=12, weight=ft.FontWeight.BOLD, color=theme["text_secondary"])

        self.tags_title = title(i18n.t("library.filter_tags"))
        # Tipo, etiquetas y carpetas: una columna al lado de la otra en PC; una debajo de otra en el móvil.
        self.filter_groups = [
            ft.Column([title(i18n.t("library.filter_types")), self.type_boxes], spacing=4),
            ft.Column([self.tags_title, self.tag_boxes], spacing=4),
            ft.Column([title(i18n.t("library.filter_folders")), self.folder_boxes], spacing=4),
            ft.Column([title(i18n.t("samples.filter")), self.permission_boxes], spacing=4),
        ]
        self.filter_box = ft.Container()
        self.unanalyzed_sw = ft.Switch(label=i18n.t("library.only_unanalyzed"), value=False,
                                       active_color=theme["accent"], on_change=self._on_unanalyzed)
        self.missing_sw = ft.Switch(label=i18n.t("library.show_missing", n=0), value=False,
                                    active_color=theme["accent"], on_change=self._on_missing)
        self.clear_btn = ft.TextButton(i18n.t("library.clear_filters"), icon=ft.Icons.FILTER_ALT_OFF,
                                       on_click=self.clear_filters)
        self.panel = ft.Container(
            content=ft.Column([
                self.filter_box,
                ft.Row([self.unanalyzed_sw, self.missing_sw], wrap=True, spacing=16, run_spacing=4),
                self.clear_btn,
            ], spacing=6),
            padding=12, border_radius=4, bgcolor=theme["card_bg"], border=ft.border.all(1, theme["border_color"]))
        self.top = ft.Column([self.toolbar, self.actions_box, self.panel], spacing=8)

        self.count_text = ft.Text("", size=13, color=theme["text_secondary"])
        self.selected_text = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme["accent"])
        self.hidden_text = ft.Text("", size=12, color=theme["text_secondary"])
        actions = [(k, label, icon) for k, label, icon in (
            ("type", i18n.t("library.bulk_type"), ft.Icons.CATEGORY),
            ("tags", i18n.t("library.bulk_tags"), ft.Icons.LABEL_OUTLINE),
            ("tracklist", i18n.t("library.bulk_tracklist"), ft.Icons.PLAYLIST_ADD),
            ("write", i18n.t("library.bulk_write"), ft.Icons.SAVE_AS)) if k in self.bulk]
        self.bulk_buttons = {k: ft.TextButton(label, icon=icon, on_click=lambda e, k=k: self.run_bulk(k))
                             for k, label, icon in actions}
        self.selection_bar = ft.Container(
            content=ft.Row([self.selected_text, self.hidden_text, *self.bulk_buttons.values(),
                            ft.TextButton(i18n.t("library.select_visible"), icon=ft.Icons.SELECT_ALL,
                                          on_click=self.select_visible),
                            ft.TextButton(i18n.t("library.clear_selection"), icon=ft.Icons.DESELECT,
                                          on_click=self.clear_selection)],
                           wrap=True, spacing=8, run_spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.padding.symmetric(horizontal=10, vertical=4), border_radius=4, visible=False,
            bgcolor=theme["card_bg"], border=ft.border.all(1, theme["accent"]))
        self.header = ft.Container(padding=ft.padding.symmetric(horizontal=6))
        self.list_view = ft.ListView(expand=True, spacing=0, padding=0, on_scroll_interval=100,
                                     on_scroll=self._on_scroll)
        self._refresh_toolbar()
        self._refresh_panel()
        self._build_header()

    # ------------------------------------------------------------ datos
    def set_data(self, tracks, folders, types=(), tags=()):
        """Las fichas (también las no encontradas, con `missing`), las carpetas, los tipos y las etiquetas del
        catálogo. No repinta."""
        with self.lock:
            self.tracks = list(tracks)
            self.index = ll.SearchIndex(self.tracks)
            self.folders = list(folders)
            self.folder_names = {f["id"]: f["path"] for f in self.folders}
            self.query.folders &= set(self.folder_names)          # una carpeta quitada deja de filtrar
            self.types, self.tags = list(types), list(tags)
            self.type_names = {k["id"]: type_name(k) for k in self.types}
            self.tag_names = {g["id"]: g["name"] for g in self.tags}
            self.query.types &= set(self.type_names) | {ll.NO_TYPE}    # lo mismo con un tipo o una etiqueta
            self.query.tags &= set(self.tag_names)
            self.selected &= {t["id"] for t in self.tracks if not t.get("missing")}   # las que ya no están, fuera
            self._refresh_panel()
            self._refresh_selection()

    def forget(self, track):
        """Tras editar a mano una ficha, para que la búsqueda use el valor nuevo."""
        self.index.forget(track)

    def playable(self):
        """Lo que se ve y se puede reproducir o analizar (sin las no encontradas), en su orden."""
        return [t for t in self.shown if not t.get("missing")]

    def selected_tracks(self):
        """Las fichas seleccionadas, también las que la búsqueda o los filtros esconden, en el orden del catálogo."""
        return [t for t in self.tracks if t.get("id") in self.selected]

    def hidden_selected(self):
        """Cuántas seleccionadas no se ven ahora."""
        shown = {t.get("id") for t in self.shown}
        return len(self.selected - shown)

    def toggle_select(self, track_id, on):
        """Marca o desmarca una ficha. Solo cambia la barra: la casilla ya cambió en pantalla."""
        with self.lock:
            (self.selected.add if on else self.selected.discard)(track_id)
            self._refresh_selection()
        _upd(self.selection_bar)

    def select_visible(self, e=None):
        """Añade a la selección todas las que se ven (todas las del filtro, no solo las cargadas)."""
        with self.lock:
            self.selected |= {t["id"] for t in self.playable()}
        self.render()

    def clear_selection(self, e=None):
        with self.lock:
            self.selected.clear()
        self.render()

    def run_bulk(self, kind):
        tracks = self.selected_tracks()
        if tracks and kind in self.bulk:
            self.bulk[kind](tracks)

    def _refresh_selection(self):
        n = len(self.selected)
        self.selection_bar.visible = bool(n)
        self.selected_text.value = i18n.t("library.selected_count", n=n) if n else ""
        hidden = self.hidden_selected() if n else 0
        self.hidden_text.value = i18n.t("library.selected_hidden", n=hidden) if hidden else ""
        self.hidden_text.visible = bool(hidden)

    def total(self):
        return sum(1 for t in self.tracks if self.query.show_missing or not t.get("missing"))

    # ------------------------------------------------------------ pintar
    def render(self):
        """Recalcula lo que se ve y pinta la primera tanda (sustituyendo la lista entera)."""
        with self.lock:
            self.shown = ll.apply(self.tracks, self.query, self.index, self.folder_names,
                                  type_names=self.type_names)
            self.on_reset()
            first = ll.next_batch(self.shown, 0)
            self.loaded = len(first)
            rows = [self._row(t) for t in first]
            if not self.shown and self.total():
                rows = [self._no_matches()]
            self.list_view.controls = rows + self._more_row()
            self.count_text.value = i18n.t("library.count", shown=len(self.shown), total=self.total())
            self._refresh_toolbar()
            self._refresh_selection()
            _upd(self.header, self.list_view, self.count_text, self.top, self.selection_bar)

    def load_more(self, e=None):
        """Añade la siguiente tanda al final (otra lista, nunca `append`)."""
        with self.lock:
            batch = ll.next_batch(self.shown, self.loaded)
            if not batch:
                return False
            self.loaded += len(batch)
            current = [c for c in self.list_view.controls if c.data != "more"]
            self.list_view.controls = current + [self._row(t) for t in batch] + self._more_row()
            _upd(self.list_view)
            return True

    def set_width(self, width):
        """Cambia entre filas con columnas y filas sencillas. Devuelve True si cambió (y repintó)."""
        layout = ll.layout_for(width)
        resized, self.width = self.width != width, width
        if resized and layout == self.layout == "narrow":
            self._fit_toolbar()
            _upd(self.search_field)
        if layout == self.layout and self.list_view.controls:
            return False
        with self.lock:
            self.layout = layout
            self._build_header()
            self._refresh_panel()
        self.render()
        return True

    def _on_scroll(self, e):
        try:
            near_end = e.pixels is not None and e.max_scroll_extent is not None \
                and e.pixels >= e.max_scroll_extent - LOAD_MORE_MARGIN
        except Exception:
            near_end = False
        if near_end and self.loaded < len(self.shown):
            self.load_more()

    # ------------------------------------------------------------ filas
    def _cell(self, text, width, color=None, bold=False):
        return ft.Container(ft.Text(text, size=13, color=color or self.theme["text_primary"], max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                    weight=ft.FontWeight.BOLD if bold else None), width=width)

    def _columns(self):
        return [(k, w) for k, w in COLUMNS if k not in HIDDEN.get(self.layout, ())]

    def _row(self, t):
        theme, missing = self.theme, bool(t.get("missing"))
        if missing:
            select = ft.Container(width=SELECT_W)
            lead = ft.Container(ft.Icon(ft.Icons.ERROR_OUTLINE, color=theme["danger"]), width=PLAY_W,
                                tooltip=i18n.t("library.missing_tooltip"))
            menu = ft.Container(width=MENU_W)
        else:
            select = ft.Container(ft.Checkbox(
                value=t.get("id") in self.selected, active_color=theme["accent"],
                tooltip=i18n.t("library.select_tooltip"),
                on_change=lambda e, tid=t.get("id"): self.toggle_select(tid, bool(e.control.value))), width=SELECT_W)
            lead = self.play_button(t)
            menu = ft.PopupMenuButton(items=self.menu_items(t), icon=ft.Icons.MORE_VERT,
                                      icon_color=theme["text_secondary"])
        title = [ft.Text(t["title"], size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                         max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                 ft.Text(self.artist_label(t.get("artist", "")), size=12, color=theme["text_secondary"],
                         max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)]
        if missing:
            title.append(ft.Text(i18n.t("library.missing_badge"), size=12, color=theme["danger"]))
        if self.layout == "narrow":
            labels = " · ".join(x for x in (self._type_label(t), self._tags_label(t)) if x)
            if labels:
                title.append(ft.Text(labels, size=12, color=theme["accent"], max_lines=1,
                                     overflow=ft.TextOverflow.ELLIPSIS))
            chips = self.chips(theme, t)
            title += chips
            cells = []
        else:
            values = {"type": self._type_label(t) or "—", "bpm": str(t.get("bpm") or "—"),
                      "key": key_label(t) or "—",
                      "duration": fmt_time(t["duration"]) if t.get("duration") else "—",
                      "genre": t.get("genre") or "", "tags": self._tags_label(t), "folder": self._folder_label(t)}
            cells = [self._cell(values[k], w, theme["text_secondary"] if k in ("folder", "tags") else None)
                     for k, w in self._columns()]
        return ft.Container(
            content=ft.Row([select, lead, self._title(t, title, missing), *cells, menu],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            padding=ft.padding.symmetric(horizontal=6, vertical=5), opacity=0.6 if missing else None,
            border=ft.border.only(bottom=ft.BorderSide(1, theme["border_color"])), data=t.get("id"))

    def _title(self, t, lines, missing):
        """El título y lo que va debajo. Pulsarlo abre la ficha, si LaSelecta pasó `on_open`."""
        if missing or self.on_open is None:
            return ft.Column(lines, spacing=2, expand=True)
        return ft.Container(ft.Column(lines, spacing=2), expand=True, tooltip=i18n.t("library.open_sheet_tooltip"),
                            on_click=lambda e: self.on_open(t))

    def _type_label(self, t):
        return self.type_names.get(t.get("type"), "")

    def _tags_label(self, t):
        names = [self.tag_names[g] for g in (t.get("tags") or ()) if g in self.tag_names]
        return ", ".join(sorted(names, key=ll.normalize))

    def _folder_label(self, t):
        path = self.folder_names.get(t.get("folder_id"), "")
        return path.rstrip("\\/").replace("\\", "/").rsplit("/", 1)[-1] or path

    def _no_matches(self):
        return ft.Container(ft.Column([
            ft.Text(i18n.t("library.no_matches"), size=13, color=self.theme["text_secondary"]),
            ft.TextButton(i18n.t("library.clear_filters"), icon=ft.Icons.FILTER_ALT_OFF,
                          on_click=self.clear_filters),
        ], spacing=4), padding=12, data="empty")

    def _more_row(self):
        left = len(self.shown) - self.loaded
        if left <= 0:
            return []
        text = i18n.t("library.load_more", count=min(ll.BATCH, left), left=left)
        return [ft.Container(ft.TextButton(text, icon=ft.Icons.EXPAND_MORE, on_click=self.load_more),
                             alignment=ft.alignment.center, data="more")]

    def _build_header(self):
        theme, labels = self.theme, sort_labels()
        short = {"key": i18n.t("library.col_key"), "duration": i18n.t("library.col_time")}

        def sort_btn(key, text, width=None, expand=False):
            arrow = (ft.Icons.ARROW_UPWARD if self.query.ascending else ft.Icons.ARROW_DOWNWARD) \
                if self.query.sort == key else None
            b = ft.TextButton(text, icon=arrow, on_click=lambda e: self.sort_by(key),
                              style=ft.ButtonStyle(color=theme["accent"] if arrow else theme["text_secondary"],
                                                   padding=0, alignment=ft.alignment.center_left))
            return ft.Container(b, width=width, expand=expand, alignment=ft.alignment.center_left)

        short.update(type=i18n.t("library.col_type"), tags=i18n.t("library.col_tags"))

        def plain(text, width):
            return ft.Container(ft.Text(text, size=13, color=theme["text_secondary"]), width=width)

        cells = [plain(short[k], w) if k in UNSORTED else sort_btn(k, short.get(k, labels[k]), w)
                 for k, w in self._columns()]
        self.header.content = ft.Row([ft.Container(width=SELECT_W + 8 + PLAY_W),
                                      sort_btn("title", labels["title"], expand=True), *cells, ft.Container(width=MENU_W)], spacing=8)
        self.header.visible = self.layout != "narrow"

    # ------------------------------------------------------------ búsqueda, orden y filtros
    def _on_search(self, e=None):
        self.query.text = self.search_field.value or ""
        self.render()

    def _on_sort_dd(self, e=None):
        self.sort_by(self.sort_dd.value, toggle=False)

    def sort_by(self, key, toggle=True):
        """Ordena por `key`; pulsar otra vez la misma columna invierte el sentido."""
        if key not in ll.SORT_KEYS:
            return
        with self.lock:
            if key == self.query.sort and toggle:
                self.query.ascending = not self.query.ascending
            else:
                self.query.sort, self.query.ascending = key, True
            self._build_header()
        _upd(self.header)
        self.render()

    def _toggle_order(self, e=None):
        self.sort_by(self.query.sort)

    def _toggle_panel(self, e=None):
        self.panel_open = not self.panel.visible
        self._refresh_panel()
        _upd(self.top)

    def set_actions(self, control):
        """Los botones del módulo, que se enseñan al pulsar «Más»."""
        with self.lock:
            self.actions_box.content = control
            self._refresh_actions()

    def _toggle_actions(self, e=None):
        with self.lock:
            self.actions_open = not self.actions_open
            self._refresh_actions()
        _upd(self.top)

    def _refresh_actions(self):
        self._fit_toolbar()
        has = self.actions_box.content is not None
        self.actions_btn.visible = has
        self.actions_btn.icon = ft.Icons.EXPAND_LESS if self.actions_open else ft.Icons.MORE_HORIZ
        self.actions_box.visible = has and self.actions_open

    def show_actions(self):
        """Deja «Más» abierto: con la Biblioteca vacía, lo primero que hace falta es «Añadir carpeta»."""
        with self.lock:
            self.actions_open = True
            self._refresh_actions()
        _upd(self.top)

    def _fit_toolbar(self):
        """En PC todo va en una fila y el buscador ocupa lo que sobre; en el móvil el buscador llena la primera."""
        narrow = self.layout == "narrow"
        self.toolbar.wrap = narrow
        self.search_field.expand = None if narrow else True      # nunca `expand` en una fila que salta de línea
        self.search_field.width = max(200, self.width - 2 * PAGE_PAD) if narrow and self.width else None

    def _on_unanalyzed(self, e=None):
        self.query.only_unanalyzed = bool(self.unanalyzed_sw.value)
        self.render()

    def _on_missing(self, e=None):
        self.query.show_missing = bool(self.missing_sw.value)
        self.render()

    def toggle_folder(self, folder_id, on):
        with self.lock:
            if on:
                self.query.folders.add(folder_id)
            else:
                self.query.folders.discard(folder_id)
        self.render()

    def toggle_type(self, type_id, on):
        """Marca o desmarca un tipo del filtro (`ll.NO_TYPE`: las fichas sin tipo)."""
        with self.lock:
            (self.query.types.add if on else self.query.types.discard)(type_id)
        self.render()

    def toggle_tag(self, tag_id, on):
        with self.lock:
            (self.query.tags.add if on else self.query.tags.discard)(tag_id)
        self.render()

    def toggle_permission(self, state, on):
        """Marca o desmarca un estado del permiso de samples ("" = sin indicar)."""
        with self.lock:
            (self.query.permissions.add if on else self.query.permissions.discard)(state)
        self.render()

    def clear_filters(self, e=None):
        with self.lock:
            self.query.folders.clear()
            self.query.types.clear()
            self.query.tags.clear()
            self.query.permissions.clear()
            self.query.only_unanalyzed = self.query.show_missing = False
            self._refresh_panel()
        self.render()

    def _refresh_toolbar(self):
        self.sort_dd.value = self.query.sort
        self.order_btn.icon = ft.Icons.ARROW_UPWARD if self.query.ascending else ft.Icons.ARROW_DOWNWARD
        self.order_btn.tooltip = i18n.t("library.order_asc") if self.query.ascending else i18n.t("library.order_desc")
        active = ll.active_filters(self.query)
        self.filters_btn.text = i18n.t("library.filters_count", count=active) if active else i18n.t("library.filters")
        self.clear_btn.visible = bool(active)

    def _refresh_panel(self):
        theme = self.theme

        def box(label, value, on_change, tooltip=None):
            return ft.Checkbox(label=label, value=value, active_color=theme["accent"], tooltip=tooltip,
                               on_change=on_change)

        kinds = [(k["id"], self.type_names[k["id"]]) for k in self.types] + [(ll.NO_TYPE, i18n.t("library.no_type"))]
        self.type_boxes.controls = [
            box(name, kid in self.query.types, lambda e, kid=kid: self.toggle_type(kid, bool(e.control.value)))
            for kid, name in kinds]
        self.tag_boxes.controls = [
            box(g["name"], g["id"] in self.query.tags,
                lambda e, gid=g["id"]: self.toggle_tag(gid, bool(e.control.value)))
            for g in self.tags]
        self.filter_groups[1].visible = bool(self.tags)
        self.permission_boxes.controls = [
            box(permission_label(k), k in self.query.permissions,
                lambda e, k=k: self.toggle_permission(k, bool(e.control.value)))
            for k in ("",) + catalog.PERMISSION_STATES]
        # Solo si alguna pista tiene samples (o el filtro está puesto, para poder quitarlo)
        self.filter_groups[3].visible = bool(self.query.permissions) or any(t.get("permissions") for t in self.tracks)
        for group in self.filter_groups:
            group.expand = self.layout != "narrow"
        if self.layout == "narrow":
            self.filter_box.content = ft.Column(self.filter_groups, spacing=8)
        else:
            self.filter_box.content = ft.Row(self.filter_groups, spacing=24,
                                             vertical_alignment=ft.CrossAxisAlignment.START)
        self.folder_boxes.controls = [
            ft.Checkbox(label=self._folder_label({"folder_id": f["id"]})
                        + (" " + i18n.t("library.folder_missing") if f.get("missing") else ""),
                        value=f["id"] in self.query.folders, active_color=theme["accent"], tooltip=f["path"],
                        on_change=lambda e, fid=f["id"]: self.toggle_folder(fid, bool(e.control.value)))
            for f in self.folders]
        missing = sum(1 for t in self.tracks if t.get("missing"))
        self.missing_sw.label = i18n.t("library.show_missing", n=missing)
        self.missing_sw.value, self.unanalyzed_sw.value = self.query.show_missing, self.query.only_unanalyzed
        self.missing_sw.visible = bool(missing) or self.query.show_missing
        self.panel.visible = self.panel_open
        self._refresh_actions()
        self._refresh_toolbar()
