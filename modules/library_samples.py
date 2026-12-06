"""
Fuentes de samples en pantalla (tarea 17 de LaSelecta, ADR 0017).

Una **fuente** (obra o pack, artista, de dónde salió, condiciones) se escribe una vez; cada **uso** la enlaza con una
ficha y guarda el fragmento, el estado del permiso y el justificante. Todo se guarda en el catálogo
(`catalog.add_source`, `add_sample_use`…); nada se escribe en los archivos de audio.

    samples = SampleDialogs(page, theme, on_changed=load_library)
    samples.for_track(ficha, on_close=...)   # desde la ficha: los samples de esa pista
    samples.manage()                         # botón «Fuentes de samples»: buscar, editar, borrar y dónde se usa

Flet 0.25 no enseña bien dos diálogos a la vez: cada diálogo se cierra antes de abrir el siguiente y se vuelve
a abrir al terminar (como en «Tipos y etiquetas»). El justificante es texto libre; solo se abre si es un enlace
http(s). **La app lleva un registro; no confirma que un permiso sea válido.**
"""
import sqlite3

import flet as ft

from modules import applog
from modules import catalog
from modules import i18n
from modules.library_list import normalize
from modules.ui_helpers import confirm_dialog, field, form_dialog, snack

_log = applog.get_logger("library_samples")

NO_PERMISSION = "none"          # la opción «Sin indicar» del desplegable (en el catálogo es "")


def permission_label(key):
    texts = {"": lambda: i18n.t("samples.permission_none"),
             "not_needed": lambda: i18n.t("samples.permission_not_needed"),
             "pending": lambda: i18n.t("samples.permission_pending"),
             "granted": lambda: i18n.t("samples.permission_granted"),
             "denied": lambda: i18n.t("samples.permission_denied")}
    return texts[key]() if key in texts else key


def source_label(source):
    """«Título — Artista», o solo el que haya."""
    return " — ".join(x for x in (source.get("title"), source.get("artist")) if x) or "—"


def filter_sources(sources, text):
    """Las fuentes cuyo título, artista o procedencia contienen todas las palabras de `text` (sin mayúsculas ni
    tildes)."""
    words = normalize(text).split()
    if not words:
        return list(sources)
    out = []
    for s in sources:
        hay = normalize(" ".join(s.get(k) or "" for k in ("title", "artist", "obtained_from")))
        if all(w in hay for w in words):
            out.append(s)
    return out


def error_text(ex):
    """El texto de un `catalog.SampleError` para el usuario."""
    texts = {"empty": lambda: i18n.t("samples.error_empty"),
             "bad_permission": lambda: i18n.t("samples.error_bad_permission"),
             "unknown": lambda: i18n.t("samples.error_unknown"),
             "read_only": lambda: i18n.t("samples.error_read_only")}
    return texts[ex.reason]() if ex.reason in texts else i18n.t("samples.failed", error=ex.reason)


class SampleDialogs:
    def __init__(self, page, theme, on_changed=lambda: None):
        self.page, self.theme, self.on_changed = page, theme, on_changed

    # ------------------------------------------------------------ comunes
    def _text(self, value, size=13, secondary=False, **kw):
        color = self.theme["text_secondary"] if secondary else self.theme["text_primary"]
        return ft.Text(value, size=size, color=color, **kw)

    def _save(self, action):
        """Ejecuta un cambio del catálogo. True si se guardó; si no, avisa y devuelve False."""
        try:
            action()
        except catalog.SampleError as ex:
            snack(self.page, error_text(ex))
            return False
        except (sqlite3.Error, OSError, KeyError, ValueError) as ex:
            _log.warning("No se pudo guardar una fuente o un uso de sample", exc_info=True)
            snack(self.page, i18n.t("samples.failed", error=ex))
            return False
        return True

    def _read(self, read):
        try:
            return read()
        except sqlite3.Error as ex:
            _log.warning("No se pudieron leer las fuentes de samples", exc_info=True)
            snack(self.page, i18n.t("samples.failed", error=ex))
            return None

    def _changed(self):
        try:
            self.on_changed()
        except Exception:
            _log.warning("No se pudo recargar la Biblioteca tras cambiar samples", exc_info=True)

    def _then(self, holder, step):
        """Cierra el diálogo de `holder` y abre otro (dos a la vez no se ven bien en Flet 0.25)."""
        def run(e=None):
            self.page.close(holder["dlg"])
            step()
        return run

    def _back_on_cancel(self, dlg, back):
        """«Cancelar» también vuelve al diálogo de antes (el primer botón de `form_dialog` y `confirm_dialog`)."""
        def cancel(e=None):
            self.page.close(dlg)
            back()
        dlg.actions[0].on_click = cancel

    def open_proof(self, proof):
        """Abre el justificante en el navegador si es un enlace http(s); si no, es una nota y no se abre."""
        proof = (proof or "").strip()
        if not catalog.is_web_link(proof):
            snack(self.page, i18n.t("samples.proof_not_link"))
            return False
        try:
            self.page.launch_url(proof)
        except Exception as ex:
            _log.warning("No se pudo abrir el enlace del justificante de un sample", exc_info=True)
            snack(self.page, i18n.t("samples.failed", error=ex))
            return False
        return True

    # ------------------------------------------------------------ los samples de una ficha
    def for_track(self, track, on_close=None):
        """Los samples de una ficha: cada uso con su fuente, permiso y fragmento; añadir, editar y quitar.
        Al cerrar se llama a `on_close()` (la ficha vuelve a abrirse)."""
        uses = self._read(lambda: catalog.track_samples(track["id"]))
        if uses is None:
            return None
        holder = {}
        back = lambda: self.for_track(track, on_close)  # noqa: E731

        def row(use):
            details = " · ".join(x for x in (permission_label(use["permission"]), use["fragment"]) if x)
            buttons = [ft.IconButton(ft.Icons.EDIT, tooltip=i18n.t("samples.edit_use"),
                                     on_click=self._then(holder, lambda: self.use_dialog(track, use, back))),
                       ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=self.theme["danger"],
                                     tooltip=i18n.t("samples.remove_use"),
                                     on_click=self._then(holder, lambda: self.remove_use(use, back)))]
            if catalog.is_web_link(use["proof"]):
                buttons.insert(0, ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip=i18n.t("samples.proof_open"),
                                                icon_color=self.theme["accent"],
                                                on_click=lambda e: self.open_proof(use["proof"])))
            return ft.Row([ft.Column([self._text(source_label(use["source"])),
                                      self._text(details, size=11, secondary=True)], spacing=0, expand=True),
                           *buttons], vertical_alignment=ft.CrossAxisAlignment.CENTER)

        controls = [row(u) for u in uses] or [self._text(i18n.t("samples.none_in_track"), size=12, secondary=True)]
        controls.append(ft.TextButton(i18n.t("samples.add_use"), icon=ft.Icons.ADD,
                                      on_click=self._then(holder, lambda: self.use_dialog(track, None, back))))
        controls.append(self._text(i18n.t("samples.help"), size=12, secondary=True, italic=True))

        def close():
            if on_close:
                on_close()
            return True

        holder["dlg"] = form_dialog(self.page, self.theme,
                                    i18n.t("samples.track_title", title=track.get("title") or ""),
                                    controls, i18n.t("library.close"), close, width=520)
        if on_close:
            self._back_on_cancel(holder["dlg"], on_close)
        return holder["dlg"]

    def use_dialog(self, track, use=None, back=None, draft=None):
        """Añadir (`use` None) o editar un uso: fuente (con buscador y «Nueva fuente…»), fragmento, permiso y
        justificante. `draft` conserva lo escrito al volver de crear una fuente."""
        sources = self._read(catalog.sample_sources)
        if sources is None:
            return None
        draft = draft or {"source_id": use["source_id"] if use else None, "search": "",
                          "fragment": use["fragment"] if use else "", "proof": use["proof"] if use else "",
                          "permission": use["permission"] if use else ""}
        th = self.theme
        holder = {}
        search = field(th, i18n.t("samples.search_hint"), label=i18n.t("samples.search"), value=draft["search"])
        picker = ft.Dropdown(label=i18n.t("samples.source"), bgcolor=th["dropdown_bg"], color=th["text_primary"],
                             border_color=th["border_color"])
        fragment = field(th, i18n.t("samples.fragment_hint"), label=i18n.t("samples.fragment"),
                         value=draft["fragment"])
        current = draft["permission"]
        keys = ("",) + catalog.PERMISSION_STATES + ((current,) if current and current not in catalog.PERMISSION_STATES
                                                    else ())
        permission = ft.Dropdown(label=i18n.t("samples.permission"), value=current or NO_PERMISSION,
                                 options=[ft.dropdown.Option(key=k or NO_PERMISSION, text=permission_label(k))
                                          for k in keys],
                                 bgcolor=th["dropdown_bg"], color=th["text_primary"], border_color=th["border_color"])
        proof = field(th, i18n.t("samples.proof_hint"), label=i18n.t("samples.proof"), value=draft["proof"],
                      multiline=True, min_lines=1, max_lines=4)

        def fill(text):
            shown = filter_sources(sources, text)
            chosen = draft["source_id"]
            if chosen is not None and all(s["id"] != chosen for s in shown):
                shown = [s for s in sources if s["id"] == chosen] + shown     # la elegida no desaparece al buscar
            picker.options = [ft.dropdown.Option(key=str(s["id"]), text=source_label(s)) for s in shown]
            picker.value = str(chosen) if chosen is not None else None

        def on_search(e=None):
            draft["source_id"] = int(picker.value) if picker.value else None
            fill(search.value)
            try:
                picker.update()
            except Exception:
                _log.debug("No se pudo refrescar el desplegable de fuentes", exc_info=True)

        search.on_change = on_search
        fill(search.value)

        def keep():
            draft.update(source_id=int(picker.value) if picker.value else None, search=search.value or "",
                         fragment=fragment.value or "", proof=proof.value or "",
                         permission="" if permission.value in (None, NO_PERMISSION) else permission.value)

        def new_source():
            keep()
            self.source_form(None, then=lambda new_id: self.use_dialog(
                track, use, back, dict(draft, source_id=new_id if new_id is not None else draft["source_id"])))

        def ok():
            keep()
            if draft["source_id"] is None:
                snack(self.page, i18n.t("samples.pick_source"))
                return False
            values = {k: draft[k] for k in catalog.USE_FIELDS}
            if use is None:
                action = lambda: catalog.add_sample_use(track["id"], draft["source_id"], **values)  # noqa: E731
            else:
                action = lambda: catalog.edit_sample_use(use["id"], source_id=draft["source_id"],  # noqa: E731
                                                         **values)
            if not self._save(action):
                return False
            self._changed()
            if back:
                back()
            return True

        controls = [search, picker,
                    ft.TextButton(i18n.t("samples.new_source"), icon=ft.Icons.ADD,
                                  on_click=self._then(holder, new_source)),
                    fragment, permission, proof]
        if not sources:
            controls.insert(0, self._text(i18n.t("samples.no_sources_yet"), size=12, secondary=True))
        title = i18n.t("samples.add_use") if use is None else i18n.t("samples.edit_use")
        holder["dlg"] = form_dialog(self.page, th, title, controls, i18n.t("library.save"), ok, width=520)
        if back:
            self._back_on_cancel(holder["dlg"], back)
        return holder["dlg"]

    def remove_use(self, use, back=None):
        def yes():
            if self._save(lambda: catalog.remove_sample_use(use["id"])):
                self._changed()
            if back:
                back()

        dlg = confirm_dialog(self.page, self.theme, i18n.t("samples.remove_use"),
                             i18n.t("samples.remove_use_text", source=source_label(use["source"])), yes,
                             ok_text=i18n.t("samples.remove"))
        if back:
            self._back_on_cancel(dlg, back)
        return dlg

    # ------------------------------------------------------------ una fuente
    def source_form(self, source=None, then=None):
        """Crear (`source` None) o editar una fuente. Al terminar llama a `then(id o None si se cancela)`."""
        th = self.theme
        source = source or {}
        texts = {"title": (i18n.t("samples.source_title"), i18n.t("samples.source_title_hint")),
                 "artist": (i18n.t("samples.source_artist"), i18n.t("samples.source_artist_hint")),
                 "obtained_from": (i18n.t("samples.source_obtained_from"),
                                   i18n.t("samples.source_obtained_from_hint")),
                 "conditions": (i18n.t("samples.source_conditions"), i18n.t("samples.source_conditions_hint"))}
        inputs = {name: field(th, texts[name][1], label=texts[name][0], value=source.get(name) or "",
                              **({"multiline": True, "min_lines": 1, "max_lines": 4} if name == "conditions" else {}))
                  for name in catalog.SOURCE_FIELDS}
        done = {"id": None}

        def ok():
            values = {k: c.value or "" for k, c in inputs.items()}
            if source.get("id") is None:
                ok_ = self._save(lambda: done.update(id=catalog.add_source(**values)))
            else:
                ok_ = self._save(lambda: catalog.edit_source(source["id"], **values))
                done["id"] = source["id"]
            if not ok_:
                return False
            self._changed()
            if then:
                then(done["id"])
            return True

        title = i18n.t("samples.new_source") if source.get("id") is None \
            else i18n.t("samples.edit_source", name=source_label(source))
        dlg = form_dialog(self.page, th, title, list(inputs.values()), i18n.t("library.save"), ok, width=480)
        if then:
            self._back_on_cancel(dlg, lambda: then(None))
        return dlg

    # ------------------------------------------------------------ «Fuentes de samples»
    def manage(self, e=None, search_text=""):
        sources = self._read(catalog.sample_sources)
        if sources is None:
            return None
        holder = {}
        back = lambda: self.manage(search_text=search.value or "")  # noqa: E731
        listing = ft.Column([], spacing=0)

        def row(s):
            return ft.Row([
                ft.Column([self._text(source_label(s)),
                           self._text(" · ".join(x for x in (s["obtained_from"],
                                                             i18n.t("samples.use_count", n=s["uses"])) if x),
                                      size=11, secondary=True)], spacing=0, expand=True),
                ft.IconButton(ft.Icons.LIST, tooltip=i18n.t("samples.where_used"),
                              on_click=self._then(holder, lambda: self.usage(s, back))),
                ft.IconButton(ft.Icons.EDIT, tooltip=i18n.t("samples.edit_source_short"),
                              on_click=self._then(holder, lambda: self.source_form(s, lambda _id: back()))),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=self.theme["danger"],
                              tooltip=i18n.t("samples.delete_source"),
                              on_click=self._then(holder, lambda: self.delete_source(s, back))),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def paint(text):
            shown = filter_sources(sources, text)
            empty = i18n.t("samples.no_match") if sources else i18n.t("samples.no_sources_yet")
            listing.controls = [row(s) for s in shown] or [self._text(empty, size=12, secondary=True)]   # otra lista

        def on_search(e=None):
            paint(search.value)
            try:
                listing.update()
            except Exception:
                _log.debug("No se pudo refrescar la lista de fuentes", exc_info=True)

        search = field(self.theme, i18n.t("samples.search_hint"), label=i18n.t("samples.search"), value=search_text,
                       on_change=on_search)
        paint(search_text)
        controls = [self._text(i18n.t("samples.manage_help"), size=12, secondary=True), search, listing,
                    ft.TextButton(i18n.t("samples.new_source"), icon=ft.Icons.ADD,
                                  on_click=self._then(holder, lambda: self.source_form(None, lambda _id: back())))]
        holder["dlg"] = form_dialog(self.page, self.theme, i18n.t("samples.manage_title"), controls,
                                    i18n.t("library.close"), lambda: None, width=560)
        return holder["dlg"]

    def usage(self, source, back=None):
        """Dónde se usa una fuente: cada ficha con su permiso y fragmento."""
        uses = self._read(lambda: catalog.source_usage(source["id"]))
        if uses is None:
            return None
        lines = [self._text(" · ".join(x for x in (u["title"] or u["path"], permission_label(u["permission"]),
                                                    u["fragment"]) if x)
                            + (" " + i18n.t("library.folder_missing") if u["missing"] else ""),
                            size=12, selectable=True) for u in uses]
        controls = lines or [self._text(i18n.t("samples.unused"), size=12, secondary=True)]

        def close():
            if back:
                back()
            return True

        dlg = form_dialog(self.page, self.theme, i18n.t("samples.usage_title", name=source_label(source)),
                          controls, i18n.t("library.close"), close, width=520)
        if back:
            self._back_on_cancel(dlg, back)
        return dlg

    def delete_source(self, source, back=None):
        """Pide confirmación; si la fuente está en uso, dice en cuántos sitios y que se quitará de ellos."""
        n = self._read(lambda: len(catalog.source_usage(source["id"])))
        if n is None:
            return None

        def yes():
            if self._save(lambda: catalog.delete_source(source["id"])):
                self._changed()
            if back:
                back()

        text = i18n.t("samples.delete_source_in_use", n=n) if n else i18n.t("samples.delete_source_text")
        dlg = confirm_dialog(self.page, self.theme, i18n.t("samples.delete_source_title", name=source_label(source)),
                             text, yes, ok_text=i18n.t("samples.remove"))
        if back:
            self._back_on_cancel(dlg, back)
        return dlg
