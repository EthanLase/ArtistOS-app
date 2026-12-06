"""
La ficha editable y «Escribir en los archivos» en pantalla (tarea 14 de LaSelecta, ADR 0013).

Editar la ficha **solo guarda en el catálogo** (`catalog.edit_track`, que marca los campos como escritos a mano para
que ningún escaneo los pise). Al archivo solo llega lo que el usuario pide con «Escribir en los archivos», después de
ver la vista previa (`tag_writer.preview` y `tag_writer.write`, en un hilo aparte).

    sheet = SheetDialogs(page, theme, on_changed=load_library)
    sheet.open(ficha)                 # al pulsar el título o «Ficha…» en el menú de la fila
    sheet.write_files(fichas)         # desde la ficha o desde la barra de la selección
    sheet.use_in_song(ficha)          # «Usar en un tema…» de un beat (tarea 15, ADR 0016; la lógica, en beat_use.py)

Tras guardar se llama a `on_changed()`, con el que LaSelecta recarga la Biblioteca. Escribir no cambia el catálogo:
no hace falta recargar.
"""
import os
import sqlite3
import threading

import flet as ft

from modules import applog
from modules import beat_use
from modules import catalog
from modules import data_store as ds
from modules import i18n
from modules import tag_writer
from modules.library_view import type_name
from modules.ui_helpers import field, snack

_log = applog.get_logger("library_sheet")

LIST_LIMIT = 30                 # archivos que la vista previa y el resultado enumeran; del resto, solo cuántos son


def field_label(name):
    texts = {"title": lambda: i18n.t("library.field_title"), "artist": lambda: i18n.t("library.field_artist"),
             "album": lambda: i18n.t("library.field_album"), "genre": lambda: i18n.t("library.field_genre"),
             "bpm": lambda: i18n.t("library.field_bpm"), "musical_key": lambda: i18n.t("library.field_musical_key")}
    return texts[name]()


def problem_label(problem):
    texts = {"unsupported": lambda: i18n.t("library.write_reason_unsupported"),
             "missing": lambda: i18n.t("library.write_reason_missing"),
             "unreadable": lambda: i18n.t("library.write_reason_unreadable")}
    return texts[problem]()


def _plain(value):
    return "" if value is None else str(value).strip()


def parse_edit(rec, values):
    """(cambios, error) al guardar la ficha `rec` con `values` ({campo: texto} de tag_writer.FIELDS).

    Solo entran los campos que cambian. El título no puede quedar vacío; el BPM, vacío o un número de 1 a 999."""
    changes = {}
    for name in tag_writer.FIELDS:
        new = _plain(values.get(name))
        if name == "title" and not new:
            return {}, i18n.t("library.sheet_title_empty")
        if name == "bpm":
            if new and not (new.isdigit() and 0 < int(new) < 1000):
                return {}, i18n.t("library.sheet_bad_bpm")
            new = int(new) if new else None
            if new != (int(rec["bpm"]) if rec.get("bpm") else None):
                changes[name] = new
        elif new != _plain(rec.get(name)):
            changes[name] = new
    return changes, None


def is_beat(track):
    """True si la ficha es del tipo inicial «Beat» (se llame como se llame ahora): solo esas se usan en un tema."""
    try:
        beat = catalog.builtin_type_id("beat")
    except Exception:
        _log.warning("No se pudo leer el tipo «Beat» del catálogo", exc_info=True)
        return False
    return beat is not None and track.get("type") == beat


class SheetDialogs:
    def __init__(self, page, theme, on_changed=lambda: None, run=None):
        self.page, self.theme, self.on_changed = page, theme, on_changed
        # `run(fn)` ejecuta fn fuera del hilo de la pantalla; las pruebas pasan uno que la llama sin más.
        self.run = run or (lambda fn: threading.Thread(target=fn, daemon=True).start())

    def _text(self, value, size=13, secondary=False, **kw):
        color = kw.pop("color", None) or (self.theme["text_secondary"] if secondary else self.theme["text_primary"])
        return ft.Text(value, size=size, color=color, **kw)

    def _width(self, width=560):
        return min(width, int((self.page.width or width) - 60))

    def _refresh(self, dlg):
        try:
            dlg.update()
        except Exception:
            _log.debug("No se pudo repintar un diálogo de la ficha (¿ya cerrado?)", exc_info=True)

    # ------------------------------------------------------------ la ficha
    def _info_lines(self, track, rec):
        """Tipo, etiquetas, carpeta, archivo y si su formato se puede escribir: lo que se ve pero no se edita aquí."""
        kind = next((k for k in catalog.types() if k["id"] == rec.get("type")), None)
        names = {g["id"]: g["name"] for g in catalog.tags()}
        tags = sorted((names[i] for i in track.get("tags") or () if i in names), key=str.casefold)
        folder = next((f["path"] for f in catalog.folders() if f["id"] == rec.get("folder_id")), "")
        kind_of_file = tag_writer.format_of(rec["path"])
        if kind_of_file is None:
            writable = i18n.t("library.sheet_format_no")
        elif tag_writer.UNSUPPORTED_FIELDS.get(kind_of_file):
            writable = i18n.t("library.sheet_format_partial")
        else:
            writable = i18n.t("library.sheet_format_yes")
        used = beat_use.songs_using(ds.get_data().get("projects"), rec["id"])
        rows = [(i18n.t("library.sheet_type"), type_name(kind) if kind else i18n.t("library.type_none_short")),
                (i18n.t("library.sheet_tags"), ", ".join(tags) or "—"),
                (i18n.t("library.sheet_folder"), folder or "—"),
                (i18n.t("library.sheet_file"), rec["path"]),
                (i18n.t("library.sheet_format"), writable),
                (i18n.t("library.sheet_used_in"), " · ".join(used) or "—")]
        return [self._text(f"{label}: {value}", size=12, secondary=True, selectable=True) for label, value in rows]

    def open(self, track):
        """La ficha de una pista: se edita y se guarda en el catálogo; el archivo no se toca."""
        rec = catalog.get_track(track.get("id"))
        if rec is None:
            snack(self.page, i18n.t("library.sheet_gone"))
            return None
        inputs = {}
        for name in tag_writer.FIELDS:
            value = rec.get(name)
            inputs[name] = field(self.theme, field_label(name), label=field_label(name),
                                 value="" if value is None else str(value),
                                 keyboard_type=ft.KeyboardType.NUMBER if name == "bpm" else None)
        error = self._text("", size=12, visible=False, color=self.theme["danger"])
        try:
            info = self._info_lines(track, rec)
        except Exception:
            _log.warning("No se pudieron leer los datos de la ficha %s", rec.get("id"), exc_info=True)
            info = []

        def save():
            changes, problem = parse_edit(rec, {k: f.value for k, f in inputs.items()})
            if problem:
                error.value, error.visible = problem, True
                self._refresh(dlg)
                return False
            if changes:
                try:
                    catalog.edit_track(rec["id"], **changes)
                except (sqlite3.Error, OSError, KeyError, ValueError) as ex:
                    _log.warning("No se pudo guardar la ficha %s", rec.get("id"), exc_info=True)
                    snack(self.page, i18n.t("library.sheet_save_failed", error=ex))
                    return False
                try:
                    self.on_changed()
                except Exception:
                    _log.warning("No se pudo recargar la Biblioteca tras editar una ficha", exc_info=True)
            return True

        def on_save(e):
            if save():
                self.page.close(dlg)

        def on_write(e):
            if save():
                self.page.close(dlg)
                self.write_files([track])

        def on_use(e):
            if save():
                self.page.close(dlg)
                self.use_in_song(track)

        use_button = []
        if is_beat(rec):
            use_button = [ft.TextButton(i18n.t("library.sheet_use"), icon=ft.Icons.MUSIC_NOTE, on_click=on_use,
                                        style=ft.ButtonStyle(color=self.theme["accent"]))]
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(i18n.t("library.sheet_title", title=rec.get("title") or os.path.basename(rec["path"])),
                          color=self.theme["text_primary"], size=17),
            content=ft.Column([*inputs.values(), error, *info,
                               self._text(i18n.t("library.sheet_catalog_only"), size=12, secondary=True,
                                          italic=True)],
                              tight=True, width=self._width(), scroll=ft.ScrollMode.AUTO, spacing=10),
            bgcolor=self.theme["surface_bg"],
            actions=[
                ft.TextButton(i18n.t("library.cancel"), on_click=lambda e: self.page.close(dlg),
                              style=ft.ButtonStyle(color=self.theme["text_secondary"])),
                *use_button,
                ft.TextButton(i18n.t("library.sheet_write"), icon=ft.Icons.SAVE_AS, on_click=on_write,
                              style=ft.ButtonStyle(color=self.theme["accent"])),
                ft.TextButton(i18n.t("library.save"), on_click=on_save,
                              style=ft.ButtonStyle(color=self.theme["accent"])),
            ],
        )
        self.page.open(dlg)
        return dlg

    # ------------------------------------------------------------ usar un beat en un tema (tarea 15)
    def use_in_song(self, track):
        """Elegir un tema de ControlRoom y copiar en él el audio de la ficha (ADR 0016). Avisa si ya tenía beat."""
        if track.get("missing"):
            snack(self.page, i18n.t("library.use_missing"))
            return None
        choices = beat_use.songs(ds.get_data().get("projects"))
        if not choices:
            snack(self.page, i18n.t("library.use_no_songs"))
            return None
        picker = ft.Dropdown(label=i18n.t("library.use_song"), value=None,
                             options=[ft.dropdown.Option(key=k, text=text) for k, text in choices],
                             bgcolor=self.theme["dropdown_bg"], color=self.theme["text_primary"],
                             border_color=self.theme["border_color"])
        warning = self._text("", size=12, visible=False, color=self.theme["danger"])

        def on_pick(e):
            _proj, song = beat_use.find_song(ds.get_data().get("projects"), picker.value)
            current = beat_use.current_beat_name(song) if song else ""
            warning.value = i18n.t("library.use_replaces", beat=current) if current else ""
            warning.visible = bool(current)
            self._refresh(dlg)

        picker.on_change = on_pick

        def on_ok(e):
            song_id = picker.value
            if not song_id:
                warning.value, warning.visible = i18n.t("library.use_pick_one"), True
                self._refresh(dlg)
                return
            self.page.close(dlg)
            self.run(lambda: self._use(song_id, track))

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(i18n.t("library.use_title", title=track.get("title") or os.path.basename(track["path"])),
                          color=self.theme["text_primary"], size=17),
            content=ft.Column([picker, warning, self._text(i18n.t("library.use_help"), size=12, secondary=True,
                                                           italic=True)],
                              tight=True, width=self._width(420), spacing=10),
            bgcolor=self.theme["surface_bg"],
            actions=[ft.TextButton(i18n.t("library.cancel"), on_click=lambda e: self.page.close(dlg),
                                   style=ft.ButtonStyle(color=self.theme["text_secondary"])),
                     ft.TextButton(i18n.t("library.use_ok"), on_click=on_ok,
                                   style=ft.ButtonStyle(color=self.theme["accent"]))])
        self.page.open(dlg)
        return dlg

    def _use(self, song_id, track):
        """Fuera del hilo de la pantalla: la copia de un WAV largo tarda."""
        data = ds.get_data()
        try:
            song = beat_use.use_beat(data, song_id, track)
            ds.save_data()
        except KeyError:
            snack(self.page, i18n.t("library.use_song_gone"))
            return
        except FileNotFoundError:
            snack(self.page, i18n.t("library.use_missing"))
            return
        except OSError as ex:
            _log.warning("No se pudo copiar el beat %s en el tema %s", track.get("path"), song_id, exc_info=True)
            snack(self.page, i18n.t("library.use_failed", error=ex))
            return
        snack(self.page, i18n.t("library.use_done", song=song.get("title") or "—"))

    # ------------------------------------------------------------ escribir en los archivos
    def write_files(self, tracks):
        """Vista previa de lo que cambiaría en cada archivo y, si se confirma, escribirlo. Nada se escribe antes."""
        ids = [t["id"] for t in tracks if t.get("id") is not None]
        if not ids:
            return None
        state = {"closed": False, "stop": False}

        def close(e=None):
            state["closed"] = state["stop"] = True
            self.page.close(dlg)

        dlg = ft.AlertDialog(
            modal=True, title=ft.Text(i18n.t("library.write_title"), color=self.theme["text_primary"], size=17),
            content=self._busy(i18n.t("library.write_reading", n=len(ids))),
            bgcolor=self.theme["surface_bg"],
            actions=[ft.TextButton(i18n.t("library.cancel"), on_click=close,
                                   style=ft.ButtonStyle(color=self.theme["text_secondary"]))])
        self.page.open(dlg)

        def read():
            try:
                plans = tag_writer.preview(ids)
            except Exception as ex:
                _log.warning("No se pudo preparar la vista previa de la escritura", exc_info=True)
                self._finish(dlg, state, [self._text(i18n.t("library.write_preview_failed", error=ex))], close)
                return
            if not state["closed"]:
                self._show_preview(dlg, state, plans, close)

        self.run(read)
        return dlg

    def _busy(self, text, bar=None):
        return ft.Column([bar or ft.ProgressRing(color=self.theme["accent"]), self._text(text)],
                         tight=True, width=self._width(), spacing=10,
                         horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    def _change_lines(self, plan):
        lines = [self._text(os.path.basename(plan["path"]), weight=ft.FontWeight.BOLD)]
        for name, old, new in plan["changes"]:
            lines.append(self._text(i18n.t("library.write_change", field=field_label(name), old=old or "—", new=new),
                                    size=12, secondary=True))
        return lines

    def preview_controls(self, plans):
        """Lo que enseña la vista previa: cuántos hay de cada caso, los avisos y los cambios archivo por archivo."""
        counts = tag_writer.summary(plans)
        out = [self._text(i18n.t("library.write_to_write", n=counts["to_write"]), weight=ft.FontWeight.BOLD)]
        if counts["unchanged"]:
            out.append(self._text(i18n.t("library.write_unchanged", n=counts["unchanged"]), size=12, secondary=True))
        warn = self.theme["danger"]
        if any(p["problem"] == "no_mutagen" for p in plans):
            out.append(self._text(i18n.t("library.write_no_mutagen"), size=12, color=warn))
        elif counts["unsupported"]:
            out.append(self._text(i18n.t("library.write_unsupported", n=counts["unsupported"]), size=12, color=warn))
        if counts["missing"]:
            out.append(self._text(i18n.t("library.write_missing", n=counts["missing"]), size=12, color=warn))
        if counts["unreadable"]:
            out.append(self._text(i18n.t("library.write_unreadable", n=counts["unreadable"]), size=12, color=warn))
        partial = sum(1 for p in plans if p["skipped_fields"] and not p["problem"])
        if partial:
            out.append(self._text(i18n.t("library.write_no_key", n=partial), size=12, color=warn))
        changing = [p for p in plans if p["changes"] and not p["problem"]]
        for plan in changing[:LIST_LIMIT]:
            out.extend(self._change_lines(plan))
        if len(changing) > LIST_LIMIT:
            out.append(self._text(i18n.t("library.write_more", n=len(changing) - LIST_LIMIT), size=12, secondary=True))
        problems = [p for p in plans if p["problem"] and p["problem"] != "no_mutagen"]
        for plan in problems[:LIST_LIMIT]:
            out.append(self._text(f"{os.path.basename(plan['path'])}: {problem_label(plan['problem'])}", size=12,
                                  secondary=True))
        if len(problems) > LIST_LIMIT:
            out.append(self._text(i18n.t("library.write_more", n=len(problems) - LIST_LIMIT), size=12, secondary=True))
        out.append(self._text(i18n.t("library.write_help"), size=12, secondary=True, italic=True))
        return out

    def _show_preview(self, dlg, state, plans, close):
        to_write = tag_writer.summary(plans)["to_write"]
        dlg.content = ft.Column(self.preview_controls(plans), tight=True, width=self._width(),
                                scroll=ft.ScrollMode.AUTO, spacing=6)
        cancel = ft.TextButton(i18n.t("library.cancel") if to_write else i18n.t("library.close"), on_click=close,
                               style=ft.ButtonStyle(color=self.theme["text_secondary"]))
        actions = [cancel]
        if to_write:
            actions.append(ft.TextButton(i18n.t("library.write_confirm", n=to_write), icon=ft.Icons.SAVE_AS,
                                         on_click=lambda e: self._start_write(dlg, state, plans, close),
                                         style=ft.ButtonStyle(color=self.theme["accent"])))
        dlg.actions = actions
        self._refresh(dlg)

    def _start_write(self, dlg, state, plans, close):
        total = tag_writer.summary(plans)["to_write"]
        bar = ft.ProgressBar(value=0, color=self.theme["accent"], bar_height=6)
        status = self._text(i18n.t("library.write_progress", done=0, total=total))
        dlg.content = ft.Column([bar, status], tight=True, width=self._width(), spacing=10)

        def stop(e):
            state["stop"] = True
            status.value = i18n.t("library.write_stopping")
            self._refresh(dlg)

        dlg.actions = [ft.TextButton(i18n.t("library.write_stop"), on_click=stop,
                                     style=ft.ButtonStyle(color=self.theme["danger"]))]
        self._refresh(dlg)

        def progress(done, count, path):
            bar.value = done / count if count else 1
            status.value = i18n.t("library.write_progress", done=done, total=count)
            self._refresh(dlg)

        def work():
            try:
                result = tag_writer.write(plans, progress=progress, cancel=lambda: state["stop"])
            except Exception as ex:
                _log.warning("La escritura en los archivos se cortó", exc_info=True)
                self._finish(dlg, state, [self._text(i18n.t("library.write_preview_failed", error=ex))], close)
                return
            self._finish(dlg, state, self.result_controls(result), close)

        self.run(work)

    def result_controls(self, result):
        """El resultado: cuántos se escribieron y cuáles fallaron, con el motivo."""
        out = [self._text(i18n.t("library.write_done", n=len(result["written"])), weight=ft.FontWeight.BOLD)]
        if result["unchanged"]:
            out.append(self._text(i18n.t("library.write_unchanged", n=result["unchanged"]), size=12, secondary=True))
        if result["cancelled"]:
            out.append(self._text(i18n.t("library.write_cancelled"), size=12, color=self.theme["danger"]))
        if result["failed"]:
            out.append(self._text(i18n.t("library.write_failed", n=len(result["failed"])), size=12,
                                  color=self.theme["danger"]))
            for path, err in result["failed"][:LIST_LIMIT]:
                out.append(self._text(f"{os.path.basename(path)}: {err}", size=12, secondary=True, selectable=True))
            if len(result["failed"]) > LIST_LIMIT:
                out.append(self._text(i18n.t("library.write_more", n=len(result["failed"]) - LIST_LIMIT), size=12,
                                      secondary=True))
        return out

    def _finish(self, dlg, state, controls, close):
        dlg.content = ft.Column(controls, tight=True, width=self._width(), scroll=ft.ScrollMode.AUTO, spacing=6)
        dlg.actions = [ft.TextButton(i18n.t("library.close"), on_click=close,
                                     style=ft.ButtonStyle(color=self.theme["accent"]))]
        if not state["closed"]:
            self._refresh(dlg)
