"""
«Buscar archivo» y «Buscar todos»: decir dónde están ahora los originales que una tracklist no
encuentra (ADR 0020).

Nada se guarda solo. De uno en uno se enseñan los archivos con el mismo nombre, o se escoge cualquier
otro, y se confirma. Todos a la vez se buscan en un solo recorrido y se revisan en una pantalla: solo
viene marcado lo que no ofrece dudas, y no cambia nada hasta «Aplicar». No se mueve, renombra ni
modifica ningún archivo: solo cambia la ruta guardada en las tracklists.
"""
import os
import threading

import flet as ft

from modules import applog
from modules import data_store as ds
from modules import i18n
from modules import tracklists as tl
from modules.ui_helpers import btn, snack

_log = applog.get_logger("relocate")

MAX_CANDIDATES = 20
_NONE = "-"                # «No cambiar» (un RadioGroup no admite bien el valor vacío)


def _spawn(fn):
    threading.Thread(target=fn, daemon=True).start()


def _upd(*controls):
    for control in controls:
        try:
            control.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def _file_name(stored):
    return os.path.basename(str(stored).replace("\\", "/"))


def _same(a, b):
    """Si dos rutas escritas de forma distinta son el mismo archivo."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def find_by_names(names, folders, limit=MAX_CANDIDATES, cancelled=lambda: False):
    """{nombre en minúsculas: [rutas]} de los archivos con alguno de esos nombres, sin mirar
    mayúsculas, dentro de esas carpetas y sus subcarpetas.

    Un solo recorrido para todos los nombres. Una carpeta o un archivo repetidos porque las carpetas se
    solapan cuentan una vez. Como mucho `limit` rutas por nombre.
    """
    found = {name.casefold(): [] for name in names if name}
    seen_files, seen_folders = set(), set()
    if not found:
        return found
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        for root, dirs, files in os.walk(folder):
            if cancelled():
                return found
            visited = os.path.normcase(os.path.abspath(root))
            if visited in seen_folders:
                dirs[:] = []                       # esta rama ya está recorrida
                continue
            seen_folders.add(visited)
            dirs.sort()
            for file in sorted(files):
                paths = found.get(file.casefold())
                if paths is None or len(paths) >= limit:
                    continue
                path = os.path.join(root, file)
                key = os.path.normcase(os.path.realpath(path))
                if key not in seen_files and os.path.isfile(path):
                    seen_files.add(key)
                    paths.append(path)
    return found


def find_same_name(name, folders, limit=MAX_CANDIDATES, cancelled=lambda: False):
    """Como find_by_names, para un solo nombre."""
    return find_by_names([name], folders, limit, cancelled).get(name.casefold(), [])


class Relocator:
    """Los diálogos: elegir un archivo y confirmar, o revisar de una vez todos los que faltan.

    `folders()` son las carpetas donde se buscan archivos con el mismo nombre, `read_info(ruta)` lee los
    datos de un archivo, `pick_file(carpeta_inicial)` y `pick_folder()` abren el selector (que luego
    llama a `picked` o `add_folder`) y `on_done(rutas)` refresca la pantalla cuando las tracklists han
    podido cambiar.
    """

    def __init__(self, page, theme, cfg, *, folders, extensions, read_info, pick_file, pick_folder,
                 on_done):
        self.page, self.theme, self.cfg = page, theme, cfg
        self.folders, self.extensions, self.read_info = folders, extensions, read_info
        self.pick_file, self.pick_folder, self.on_done = pick_file, pick_folder, on_done
        self.old = ""             # la ruta guardada que se está buscando
        self.batch = None         # el estado de «Buscar todos» mientras está abierto
        self.dialog = None
        self._search = None       # identifica la búsqueda en marcha; al cambiar, la anterior se para

    # ---------------- piezas
    def _text(self, value, **kw):
        kw.setdefault("size", 12)
        kw.setdefault("color", self.theme["text_secondary"])
        return ft.Text(value, **kw)

    def _open(self, title, controls, actions, wide=520):
        width = self._width(wide)
        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title, color=self.theme["text_primary"], size=17),
            content=ft.Column(controls, tight=True, width=width, scroll=ft.ScrollMode.AUTO, spacing=10),
            bgcolor=self.theme["surface_bg"],
            actions=actions,
        )
        self.page.open(self.dialog)

    def _width(self, wide):
        return min(wide, int((self.page.width or wide) - 60))

    def _dismiss(self):
        self._search = None
        if self.dialog is not None:
            self.page.close(self.dialog)
            self.dialog = None

    def _cancel_button(self):
        return ft.TextButton(text=i18n.t("relocate.cancel"), on_click=self.cancel,
                             style=ft.ButtonStyle(color=self.theme["text_secondary"]))

    # ---------------- paso 1: qué archivo es
    def start(self, stored):
        if not tl.playlists_using(self.cfg, stored):
            self.on_done([])                      # la fila era antigua: ya no hay nada que buscar
            return
        self.old = stored
        search = self._search = object()
        status = self._text(i18n.t("relocate.searching"))
        results = ft.Column([], tight=True, spacing=4)
        self._open(i18n.t("relocate.title"), [
            ft.Text(_file_name(stored), size=14, weight=ft.FontWeight.BOLD, color=self.theme["text_primary"]),
            self._text(i18n.t("relocate.expected_at", path=ds.expected_path(stored))),
            status, results,
        ], [
            self._cancel_button(),
            btn(self.theme, i18n.t("relocate.pick_other"), ft.Icons.FOLDER_OPEN, self.pick_other,
                bgcolor=self.theme["neutral_btn"]),
        ])
        name, folders = _file_name(stored), self.folders()

        def run():
            def stopped():
                return self._search is not search
            try:
                found = find_same_name(name, folders, limit=MAX_CANDIDATES + 1, cancelled=stopped)
            except Exception:
                _log.warning("Falló la búsqueda de un original", exc_info=True)
                found = []
            if stopped():
                return
            if not found:
                status.value = i18n.t("relocate.none_found")
            elif len(found) > MAX_CANDIDATES:
                status.value = i18n.t("relocate.too_many", limit=MAX_CANDIDATES)
            else:
                status.value = i18n.t("relocate.found", n=len(found))
            # Lista nueva, nunca extend(): ya está en pantalla y esto corre en otro hilo.
            results.controls = [self._candidate(path) for path in found[:MAX_CANDIDATES]]
            _upd(status, results)
        _spawn(run)

    def _candidate(self, path):
        return ft.Container(
            content=ft.Text(path, size=12, color=self.theme["text_primary"]),
            padding=8, border=ft.border.all(1, self.theme["border_color"]), border_radius=6, ink=True,
            on_click=lambda e: self.picked(path),
        )

    def pick_other(self, e=None):
        folder = os.path.dirname(ds.expected_path(self.old))
        self.pick_file(folder if os.path.isdir(folder) else "")

    def cancel(self, e=None):
        self._dismiss()
        self.old, self.batch = "", None

    def close(self):
        """Se sale de LaSelecta: la búsqueda en marcha se para."""
        self._search = None
        self.old, self.batch = "", None

    # ---------------- paso 2: confirmar
    def _usable(self, path):
        if os.path.splitext(path)[1].lower() not in self.extensions:
            snack(self.page, i18n.t("relocate.not_audio"))
            return False
        if not os.path.isfile(path):
            snack(self.page, i18n.t("relocate.gone"))
            return False
        return True

    def picked(self, path):
        """Un archivo elegido: el de «Buscar archivo» o el de una fila de «Buscar todos»."""
        waiting = self.batch["picking"] if self.batch else None
        if not (self.old or waiting) or not self._usable(path):
            return
        if waiting:
            self._picked_in_batch(waiting, path)
            return
        old = self.old
        self._dismiss()
        lines = [
            self._text(i18n.t("relocate.before", path=ds.expected_path(old))),
            self._text(i18n.t("relocate.after", path=path), color=self.theme["text_primary"]),
            self._text(i18n.t("relocate.affects", names=self._names(tl.playlists_using(self.cfg, old)))),
            self._text(i18n.t("relocate.same_name") if tl.same_file_name(old, path)
                       else i18n.t("relocate.other_name"), color=self.theme["text_primary"]),
        ]
        repeated = tl.playlists_that_would_repeat(self.cfg, old, path)
        if repeated:
            lines.append(self._text(i18n.t("relocate.would_repeat", names=self._names(repeated)),
                                    color=self.theme["warn"]))
        self._open(i18n.t("relocate.confirm_title"), lines, [
            self._cancel_button(),
            btn(self.theme, i18n.t("relocate.use_this"), ft.Icons.CHECK, lambda e: self.confirm(path),
                bgcolor=self.theme["accent"]),
        ])

    @staticmethod
    def _names(names):
        return ", ".join(f"«{name}»" for name in names)

    def confirm(self, path):
        old = self.old
        if not old:
            return                                # doble clic: ya está hecho
        self.cancel()
        if not os.path.isfile(path):
            snack(self.page, i18n.t("relocate.gone"))
            return
        lists = len(tl.playlists_using(self.cfg, old))
        info = {} if tl.same_file_name(old, path) else self.read_info(path)
        if tl.relocate(self.cfg, old, path, info):
            ds.save_data()
            snack(self.page, i18n.t("relocate.done", n=lists))
        self.on_done([path])

    # ---------------- todos a la vez
    def start_all(self, e=None):
        items = tl.missing_originals(self.cfg)
        if not items:
            snack(self.page, i18n.t("relocate.nothing_missing"))
            self.on_done([])
            return
        status = self._text("")
        repeated = self._text("", color=self.theme["warn"], visible=False)
        rows = ft.ListView(spacing=8, padding=0)
        apply_button = btn(self.theme, i18n.t("relocate.apply", n=0), ft.Icons.CHECK, self.apply,
                           bgcolor=self.theme["accent"], disabled=True)
        folder_button = btn(self.theme, i18n.t("relocate.other_folder"), ft.Icons.FOLDER_OPEN,
                            lambda e: self.pick_folder(), bgcolor=self.theme["neutral_btn"])
        folders_text = self._text("", size=11, visible=False)
        self.batch = {
            "items": items, "names": [_file_name(item["stored"]).casefold() for item in items],
            "extra": [], "candidates": {}, "selected": {},
            "touched": {},          # lo que el usuario ha decidido: manda sobre lo marcado por la app
            "manual": {},           # {ruta guardada: archivo elegido a mano}
            "picking": None,        # el original para el que está abierto el selector
            "groups": {}, "order": [],     # grupo de cada original y orden de las filas
            "searching": True, "status": status, "repeated": repeated, "rows": rows,
            "apply": apply_button, "folders_text": folders_text,
        }
        height = max(160, min(380, int((getattr(self.page, "height", None) or 700) - 330)))
        self._open(i18n.t("relocate.all_title"), [
            status,
            self._text(i18n.t("relocate.all_hint", apply=i18n.t("relocate.apply_name"))),
            ft.Container(rows, height=height, width=self._width(640)),
            repeated,
            folders_text,
        ], [self._cancel_button(), folder_button, apply_button], wide=640)
        self._search_all()

    def add_folder(self, folder):
        """El usuario añade otra carpeta (otro disco, por ejemplo) a la búsqueda de todos."""
        if self.batch is None or not folder:
            return
        self.batch["extra"].append(folder)
        self._search_all()

    def _search_all(self):
        batch = self.batch
        search = self._search = object()
        batch["searching"] = True
        batch["status"].value = i18n.t("relocate.searching")
        self._refresh_apply()
        _upd(batch["status"])
        names = [_file_name(item["stored"]) for item in batch["items"]]
        # La última carpeta añadida va primero: sus archivos salen arriba y el límite no los deja fuera.
        folders = batch["extra"][::-1] + self.folders()

        def run():
            def stopped():
                return self._search is not search
            try:
                found = find_by_names(names, folders, limit=MAX_CANDIDATES + 1, cancelled=stopped)
            except Exception:
                _log.warning("Falló la búsqueda de los originales", exc_info=True)
                found = {}
            if stopped():
                return
            batch["candidates"] = {item["stored"]: found.get(name.casefold(), [])
                                   for item, name in zip(batch["items"], names)}
            batch["searching"] = False
            self._show_all()
        _spawn(run)

    def _show_all(self):
        batch = self.batch
        batch["selected"], batch["groups"] = {}, {}
        # El orden de las filas: primero lo que pide decidir.
        built = {"doubtful": [], "manual": [], "sure": [], "none": []}
        for item in batch["items"]:
            group, row = self._row_for(item)
            built[group].append((item["stored"], row))
        ordered = [pair for rows in built.values() for pair in rows]
        batch["order"] = [stored for stored, _row in ordered]
        batch["rows"].controls = [row for _stored, row in ordered]
        self._show_counts()
        self._show_folders()
        self._refresh_apply()
        _upd(batch["rows"])

    def _row_for(self, item):
        """(grupo, fila) de un original; deja anotado qué está elegido para él."""
        batch = self.batch
        stored = item["stored"]
        found = batch["candidates"].get(stored, [])
        manual = batch["manual"].get(stored)
        # Lo elegido a mano va el primero y no se repite si además se ha encontrado por su nombre.
        paths = [manual] + [p for p in found if not _same(p, manual)] if manual else list(found)
        shared = batch["names"].count(_file_name(stored).casefold()) > 1    # dos originales se llaman igual
        clear = not manual and len(paths) == 1 and not shared and not tl.repeats_in(item, paths[0])
        group = "manual" if manual else "none" if not paths else "sure" if clear else "doubtful"
        batch["groups"][stored] = group
        if not paths:
            batch["selected"].pop(stored, None)
            return group, self._none_row(item)
        choice = batch["touched"].get(stored)
        if choice is None or (choice and choice not in paths):
            choice = paths[0] if clear else ""
        batch["selected"][stored] = choice
        return group, self._item_row(item, paths, choice, shared, len(found) > MAX_CANDIDATES)

    def _show_counts(self):
        groups = list(self.batch["groups"].values())
        sure, doubtful = groups.count("sure"), groups.count("doubtful")
        manual, none = groups.count("manual"), groups.count("none")
        counts = []
        if sure:
            counts.append(i18n.t("relocate.count_sure", n=sure))
        if doubtful:
            counts.append(i18n.t("relocate.count_doubtful", n=doubtful))
        if manual:
            counts.append(i18n.t("relocate.count_manual", n=manual))
        if none:
            counts.append(i18n.t("relocate.count_none", n=none))
        self.batch["status"].value = " · ".join(counts)
        _upd(self.batch["status"])

    def _show_folders(self):
        """Por cada carpeta añadida, cuántos originales aparecen en ella, aunque sea ninguno."""
        batch = self.batch
        lines = []
        for folder in batch["extra"]:
            found = sum(1 for paths in batch["candidates"].values()
                        if any(ds.is_inside(path, folder) for path in paths))
            lines.append(i18n.t("relocate.in_folder", folder=folder, found=found, total=len(batch["items"])))
        batch["folders_text"].value = "\n".join(lines)
        batch["folders_text"].visible = bool(lines)
        _upd(batch["folders_text"])

    # ---- elegir a mano el archivo de un original
    def pick_for(self, stored):
        if self.batch is None:
            return
        self.batch["picking"] = stored
        self.pick_file(self._start_folder(stored))

    def _start_folder(self, stored):
        """Dónde empieza el selector: la última carpeta añadida, la antigua o la de la biblioteca."""
        old = os.path.dirname(ds.expected_path(stored))
        for folder in self.batch["extra"][::-1] + [old] + self.folders()[::-1]:
            if folder and os.path.isdir(folder):
                return folder
        return ""

    def _picked_in_batch(self, stored, path):
        batch = self.batch
        batch["picking"] = None
        # Si es uno de los encontrados, se usa la misma ruta que ya se estaba enseñando.
        path = next((p for p in batch["candidates"].get(stored, []) if _same(p, path)), path)
        batch["manual"][stored] = batch["touched"][stored] = path
        if batch["searching"]:
            return                                    # al terminar la búsqueda se pinta
        # Solo se rehace su fila, en el mismo sitio: así no se pierde de vista.
        item = next(i for i in batch["items"] if i["stored"] == stored)
        _group, row = self._row_for(item)
        rows = list(batch["rows"].controls)           # lista nueva: la que está en pantalla no se toca
        rows[batch["order"].index(stored)] = row
        batch["rows"].controls = rows
        self._show_counts()
        self._refresh_apply()
        _upd(batch["rows"])

    def _box(self, controls):
        return ft.Container(ft.Column(controls, spacing=3, tight=True), padding=8,
                            border=ft.border.all(1, self.theme["border_color"]), border_radius=6)

    def _heading(self, item):
        return [ft.Text(_file_name(item["stored"]), size=13, weight=ft.FontWeight.BOLD,
                        color=self.theme["text_primary"]),
                self._text(i18n.t("relocate.before", path=ds.expected_path(item["stored"])), size=11),
                self._text(i18n.t("relocate.affects", names=self._names(item["playlists"])), size=11)]

    def _pick_button(self, stored):
        return ft.TextButton(text=i18n.t("relocate.pick_row"), icon=ft.Icons.FOLDER_OPEN,
                             on_click=lambda e: self.pick_for(stored))

    def _none_row(self, item):
        return self._box(self._heading(item) + [
            self._text(i18n.t("relocate.no_match"), color=self.theme["danger"]),
            self._pick_button(item["stored"])])

    def _warnings(self, item, path):
        warnings = []
        if not tl.same_file_name(item["stored"], path):      # solo puede pasar eligiéndolo a mano
            warnings.append(i18n.t("relocate.other_name"))
        repeated = tl.repeats_in(item, path)
        if repeated:
            warnings.append(i18n.t("relocate.would_repeat", names=self._names(repeated)))
        return [self._text(warning, color=self.theme["warn"], size=11) for warning in warnings]

    def _item_row(self, item, paths, choice, shared, truncated):
        stored = item["stored"]
        lines = self._heading(item)
        if shared:
            lines.append(self._text(i18n.t("relocate.shared_name"), color=self.theme["warn"], size=11))
        if len(paths) == 1:
            path = paths[0]
            lines.append(ft.Row([
                ft.Checkbox(value=choice == path, on_change=lambda ev: self._choose(
                    stored, path if ev.control.value else "")),
                ft.Text(i18n.t("relocate.after", path=path), size=12, color=self.theme["text_primary"],
                        expand=True),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER))
            lines += self._warnings(item, path)
            return self._box(lines + [self._pick_button(stored)])
        if truncated:
            lines.append(self._text(i18n.t("relocate.too_many", limit=MAX_CANDIDATES), size=11))
        options = [ft.Radio(value=_NONE, label=i18n.t("relocate.leave"))]
        for path in paths[:MAX_CANDIDATES]:
            options.append(ft.Row([ft.Radio(value=path),
                                   ft.Text(path, size=12, color=self.theme["text_primary"], expand=True)],
                                  vertical_alignment=ft.CrossAxisAlignment.CENTER))
            options += self._warnings(item, path)
        lines.append(ft.RadioGroup(
            value=choice or _NONE, content=ft.Column(options, spacing=0, tight=True),
            on_change=lambda ev: self._choose(stored, "" if ev.control.value == _NONE
                                              else ev.control.value)))
        return self._box(lines + [self._pick_button(stored)])

    def _choose(self, stored, path):
        if self.batch is None:
            return
        self.batch["touched"][stored] = self.batch["selected"][stored] = path
        self._refresh_apply()

    def _refresh_apply(self):
        batch = self.batch
        chosen = [] if batch["searching"] else [p for p in batch["selected"].values() if p]
        batch["apply"].text = i18n.t("relocate.apply", n=len(chosen))
        batch["apply"].disabled = not chosen
        twice = len(set(chosen)) < len(chosen)
        batch["repeated"].value = i18n.t("relocate.same_file_twice") if twice else ""
        batch["repeated"].visible = twice
        _upd(batch["apply"], batch["repeated"])

    def apply(self, e=None):
        batch = self.batch
        if batch is None or batch["searching"]:
            return
        chosen = [(stored, path) for stored, path in batch["selected"].items() if path]
        if not chosen:
            return
        self.cancel()
        available = [(old, path) for old, path in chosen if os.path.isfile(path)]
        changed = tl.relocate_many(self.cfg, available, self.read_info)
        if changed:
            ds.save_data()
        messages = [i18n.t("relocate.all_done", n=changed)]
        if len(available) < len(chosen):
            messages.append(i18n.t("relocate.all_gone", n=len(chosen) - len(available)))
        snack(self.page, " ".join(messages))
        self.on_done([path for _old, path in available])
