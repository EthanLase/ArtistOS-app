"""
Tipos y etiquetas en pantalla (tarea 12 de LaSelecta, ADR 0013): los diálogos de cada ficha, el de «Tipos y
etiquetas» y el tipo por defecto de cada carpeta.

Todo se guarda en el catálogo (`catalog.set_tracks_type`, `tag_tracks`…); nada se escribe en los archivos.
Tras cada cambio se llama a `on_changed()`, con el que LaSelecta recarga la Biblioteca.

    labels = LabelDialogs(page, theme, on_changed=load_library)
    labels.choose_type(ficha)      # desde el menú de la fila
    labels.choose_tags(ficha)
    labels.manage()                # botón «Tipos y etiquetas»
    labels.folder_type_dropdown(carpeta, tipos)   # en el diálogo «Carpetas»

Flet 0.25 no enseña bien dos diálogos a la vez: el de «Tipos y etiquetas» se cierra antes de abrir el de
renombrar, crear o borrar, y vuelve a abrirse al terminar.
"""
import sqlite3

import flet as ft

from modules import applog
from modules import catalog
from modules import i18n
from modules.library_view import type_name
from modules.ui_helpers import confirm_dialog, field, form_dialog, snack

_log = applog.get_logger("library_labels")

FOLDER, NONE = "folder", "none"        # valores del RadioGroup que no son un id (no admite bien el vacío)


def error_text(ex):
    """El texto de un `catalog.LabelError` para el usuario."""
    texts = {
        "empty": i18n.t("library.label_empty"), "duplicate": i18n.t("library.label_duplicate"),
        "builtin": i18n.t("library.label_builtin"), "unknown": i18n.t("library.label_unknown"),
        "read_only": i18n.t("library.label_read_only"),
    }
    return texts.get(ex.reason, i18n.t("library.label_failed", error=ex.reason))


class LabelDialogs:
    def __init__(self, page, theme, on_changed=lambda: None):
        self.page, self.theme, self.on_changed = page, theme, on_changed

    # ------------------------------------------------------------ guardar
    def _save(self, action):
        """Ejecuta un cambio del catálogo. True si se guardó; si no, avisa y devuelve False."""
        try:
            action()
        except catalog.LabelError as ex:
            snack(self.page, error_text(ex))
            return False
        except (sqlite3.Error, OSError, KeyError) as ex:
            _log.warning("No se pudo guardar un tipo o una etiqueta", exc_info=True)
            snack(self.page, i18n.t("library.label_failed", error=ex))
            return False
        return True

    def _changed(self):
        try:
            self.on_changed()
        except Exception:
            _log.warning("No se pudo recargar la Biblioteca tras cambiar tipos o etiquetas", exc_info=True)

    def _text(self, value, size=13, secondary=False, **kw):
        color = self.theme["text_secondary"] if secondary else self.theme["text_primary"]
        return ft.Text(value, size=size, color=color, **kw)

    # ------------------------------------------------------------ tipo de una ficha
    def type_choice(self, track_id):
        """(valor marcado, nombre del tipo de su carpeta) para el diálogo de una ficha."""
        rec = catalog.get_track(track_id)
        if rec is None:
            raise catalog.LabelError("unknown")
        default = next((f["default_type_id"] for f in catalog.folders() if f["id"] == rec["folder_id"]), None)
        names = {k["id"]: type_name(k) for k in catalog.types()}
        if "type" not in rec["manual_fields"]:
            current = FOLDER
        else:
            current = str(rec["type_id"]) if rec["type_id"] is not None else NONE
        return current, names.get(default)

    def choose_type(self, track):
        try:
            current, folder_type = self.type_choice(track["id"])
            kinds = catalog.types()
        except (catalog.LabelError, sqlite3.Error) as ex:
            _log.warning("No se pudo leer el tipo de %s", track.get("id"), exc_info=True)
            snack(self.page, i18n.t("library.label_failed", error=ex))
            return None
        options = [ft.Radio(value=FOLDER, label=i18n.t("library.type_from_folder",
                                                     type=folder_type or i18n.t("library.type_none_short")))]
        options += [ft.Radio(value=str(k["id"]), label=type_name(k)) for k in kinds]
        options.append(ft.Radio(value=NONE, label=i18n.t("library.no_type")))
        group = ft.RadioGroup(content=ft.Column(options, spacing=0), value=current)

        def ok():
            value = group.value or FOLDER
            if value == current:
                return True
            if value == FOLDER:
                action = lambda: catalog.set_tracks_type([track["id"]], None, follow_folder=True)  # noqa: E731
            else:
                type_id = None if value == NONE else int(value)
                action = lambda: catalog.set_tracks_type([track["id"]], type_id)  # noqa: E731
            if not self._save(action):
                return False
            self._changed()
            return True

        return form_dialog(self.page, self.theme, i18n.t("library.type_title", title=track["title"]), [group],
                           i18n.t("library.save"), ok)

    # ------------------------------------------------------------ etiquetas de una ficha
    def choose_tags(self, track):
        try:
            current = catalog.track_tag_ids().get(track["id"], set())
            tags = catalog.tags()
        except sqlite3.Error as ex:
            _log.warning("No se pudieron leer las etiquetas", exc_info=True)
            snack(self.page, i18n.t("library.label_failed", error=ex))
            return None
        boxes = {}                                   # id de etiqueta → casilla
        column = ft.Column([], spacing=0)
        empty = self._text(i18n.t("library.no_tags_yet"), size=12, secondary=True)

        def paint(tag_list, checked):
            for g in tag_list:
                if g["id"] not in boxes:
                    boxes[g["id"]] = ft.Checkbox(label=g["name"], value=g["id"] in checked,
                                                 active_color=self.theme["accent"])
            column.controls = [boxes[g["id"]] for g in tag_list]      # otra lista, nunca `append`
            empty.visible = not tag_list

        paint(tags, current)
        new_in = field(self.theme, i18n.t("library.new_tag_hint"), expand=True)

        def add(e=None):
            created = {}
            if not self._save(lambda: created.setdefault("id", catalog.add_tag(new_in.value))):
                return
            boxes.pop(created["id"], None)
            checked = {gid for gid, b in boxes.items() if b.value} | {created["id"]}
            try:
                paint(catalog.tags(), checked)
            except sqlite3.Error:
                _log.warning("No se pudieron releer las etiquetas", exc_info=True)
            new_in.value = ""
            for c in (column, empty, new_in):
                try:
                    c.update()
                except Exception:
                    _log.debug("No se pudo refrescar el diálogo de etiquetas", exc_info=True)

        new_in.on_submit = add
        adder = ft.Row([new_in, ft.IconButton(ft.Icons.ADD, tooltip=i18n.t("library.add"), on_click=add)])

        def ok():
            changes = [(gid, bool(b.value)) for gid, b in boxes.items() if bool(b.value) != (gid in current)]

            def apply():
                for gid, on in changes:
                    catalog.tag_tracks([track["id"]], gid, on)

            if changes and not self._save(apply):
                return False
            if changes or len(boxes) != len(tags):     # también si solo se creó una etiqueta
                self._changed()
            return True

        return form_dialog(self.page, self.theme, i18n.t("library.tags_title", title=track["title"]),
                           [column, empty, adder], i18n.t("library.save"), ok)

    # ------------------------------------------------------------ «Tipos y etiquetas»
    def manage(self, e=None):
        try:
            kinds, tags = catalog.types(), catalog.tags()
        except sqlite3.Error as ex:
            _log.warning("No se pudieron leer los tipos y las etiquetas", exc_info=True)
            snack(self.page, i18n.t("library.label_failed", error=ex))
            return None
        holder = {}

        def then(step):
            """Cierra este diálogo y abre otro (dos a la vez no se ven bien en Flet 0.25)."""
            def run(ev=None):
                self.page.close(holder["dlg"])
                step()
            return run

        def row(name, count, on_rename, on_delete, builtin=False):
            delete = ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=self.theme["danger"],
                                   tooltip=i18n.t("library.builtin_type_tooltip") if builtin
                                   else i18n.t("library.delete"), disabled=builtin,
                                   on_click=None if builtin else then(on_delete))
            return ft.Row([
                ft.Column([self._text(name), self._text(i18n.t("library.track_count", n=count), size=11,
                                                        secondary=True)], spacing=0, expand=True),
                ft.IconButton(ft.Icons.EDIT, tooltip=i18n.t("library.rename"), on_click=then(on_rename)),
                delete,
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def header(text):
            return ft.Text(text, size=13, weight=ft.FontWeight.BOLD, color=self.theme["text_secondary"])

        controls = [self._text(i18n.t("library.labels_help"), size=12, secondary=True), header(i18n.t(
            "library.types_header"))]
        controls += [row(type_name(k), k["tracks"], lambda k=k: self.rename_type(k),
                         lambda k=k: self.delete_type(k), builtin=k["builtin"] is not None) for k in kinds]
        controls.append(ft.TextButton(i18n.t("library.new_type"), icon=ft.Icons.ADD,
                                      on_click=then(self.new_type)))
        controls.append(header(i18n.t("library.tags_header")))
        controls += [row(g["name"], g["tracks"], lambda g=g: self.rename_tag(g), lambda g=g: self.delete_tag(g))
                     for g in tags]
        controls.append(ft.TextButton(i18n.t("library.new_tag"), icon=ft.Icons.ADD, on_click=then(self.new_tag)))
        holder["dlg"] = form_dialog(self.page, self.theme, i18n.t("library.labels_button"), controls,
                                    i18n.t("library.close"), lambda: None, width=520)
        return holder["dlg"]

    def _name_dialog(self, title, value, save, hint_text=None):
        """Pide un nombre; `save(nombre)` lo guarda. Al terminar vuelve a «Tipos y etiquetas»."""
        name_in = field(self.theme, i18n.t("library.name_hint"), value=value, autofocus=True)
        controls = [name_in] + ([self._text(hint_text, size=12, secondary=True)] if hint_text else [])

        def ok():
            if not self._save(lambda: save(name_in.value or "")):
                return False
            self._changed()
            self.manage()
            return True

        return form_dialog(self.page, self.theme, title, controls, i18n.t("library.save"), ok)

    def new_type(self):
        return self._name_dialog(i18n.t("library.new_type"), "", catalog.add_type)

    def new_tag(self):
        return self._name_dialog(i18n.t("library.new_tag"), "", catalog.add_tag)

    def rename_type(self, kind):
        hint = None
        if kind["builtin"] is not None:
            hint = i18n.t("library.rename_builtin_hint", name=type_name({"builtin": kind["builtin"]}))
        return self._name_dialog(i18n.t("library.rename_title", name=type_name(kind)), kind["name"],
                                 lambda name: catalog.rename_type(kind["id"], name), hint)

    def rename_tag(self, tag):
        return self._name_dialog(i18n.t("library.rename_title", name=tag["name"]), tag["name"],
                                 lambda name: catalog.rename_tag(tag["id"], name))

    def _confirm_delete(self, title, text, action):
        def yes():
            if self._save(action):
                self._changed()
            self.manage()

        return confirm_dialog(self.page, self.theme, title, text, yes, ok_text=i18n.t("library.delete"))

    def delete_type(self, kind):
        try:
            usage = catalog.type_usage(kind["id"])
        except sqlite3.Error as ex:
            snack(self.page, i18n.t("library.label_failed", error=ex))
            return None
        return self._confirm_delete(
            i18n.t("library.delete_type_title", name=type_name(kind)),
            i18n.t("library.delete_type_text", tracks=usage["tracks"], folders=usage["folders"]),
            lambda: catalog.delete_type(kind["id"]))

    def delete_tag(self, tag):
        return self._confirm_delete(i18n.t("library.delete_tag_title", name=tag["name"]),
                                    i18n.t("library.delete_tag_text", n=tag["tracks"]),
                                    lambda: catalog.delete_tag(tag["id"]))

    # ------------------------------------------------------------ tipo por defecto de una carpeta
    def folder_type_dropdown(self, folder, kinds):
        """El desplegable del tipo por defecto de una carpeta, para el diálogo «Carpetas»."""
        def changed(e):
            value = e.control.value
            type_id = None if value in (None, NONE) else int(value)
            if self._save(lambda: catalog.set_folder_type(folder["id"], type_id)):
                self._changed()

        current = folder.get("default_type_id")
        return ft.Dropdown(
            label=i18n.t("library.folder_default_type"), width=200, dense=True,
            value=str(current) if current is not None else NONE,
            options=[ft.dropdown.Option(NONE, i18n.t("library.no_default_type"))]
            + [ft.dropdown.Option(str(k["id"]), type_name(k)) for k in kinds],
            on_change=changed)
