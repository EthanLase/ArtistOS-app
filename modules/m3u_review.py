"""
La pantalla de «Importar M3U» (tarea 20 de LaSelecta): revisar la lista antes de crear la tracklist.

Lo que está en su ruta entra sin preguntar. Lo demás se enseña con sus candidatos de la biblioteca (por
nombre y duración, de modules/m3u_import.py) y solo viene marcado lo que no ofrece dudas (ADR 0020). No
se crea nada hasta pulsar «Importar». No se mueve ni modifica ningún archivo.
"""
import os

import flet as ft

from modules import applog
from modules import i18n
from modules import m3u_import as m3u
from modules import tracklists as tl
from modules.ui_helpers import btn, field, snack

_log = applog.get_logger("m3u_review")

_NONE = "-"                # «No importar» (un RadioGroup no admite bien el valor vacío)


def _upd(*controls):
    for control in controls:
        try:
            control.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def _error_text(reason):
    texts = {"too_big": lambda: i18n.t("m3u.error_too_big"), "empty": lambda: i18n.t("m3u.error_empty")}
    return texts.get(reason, lambda: i18n.t("m3u.error_unreadable"))()


class ImportReview:
    """`on_import(nombre, temas)` crea la tracklist con esos temas (diccionarios con "path" y sus datos)."""

    def __init__(self, page, theme, on_import):
        self.page, self.theme, self.on_import = page, theme, on_import
        self.dialog = None
        self.rows, self.choices, self.invalid = [], {}, 0
        self.name_in = self.apply_btn = None

    def _text(self, value, **kw):
        kw.setdefault("size", 12)
        kw.setdefault("color", self.theme["text_secondary"])
        return ft.Text(value, **kw)

    # ---------------- abrir
    def open(self, path, library, taken, read_info=None):
        """Lee la lista `path` y enseña la revisión. `library`: las fichas cuyo archivo está; `taken`: los
        nombres de las tracklists que ya hay."""
        try:
            parsed = m3u.parse(m3u.read_file(path))
            if not parsed["items"]:
                raise m3u.M3UError("empty")
        except m3u.M3UError as ex:
            if ex.reason != "empty":
                _log.warning("No se pudo leer la lista %s", path, exc_info=True)
            snack(self.page, _error_text(ex.reason))
            return
        self.rows = m3u.match(parsed, os.path.dirname(os.path.abspath(path)), library, read_info=read_info)
        self.choices = {i: row["suggested"] for i, row in enumerate(self.rows) if row["suggested"]}
        self.invalid = parsed["invalid"]
        name = m3u.playlist_name(parsed, path)
        self.name_in = field(self.theme, i18n.t("m3u.name_label"),
                             value=tl.copy_name(name, taken, lambda n: i18n.t("m3u.name", n=n, name=name)))
        self.apply_btn = btn(self.theme, i18n.t("m3u.apply", n=0), ft.Icons.PLAYLIST_ADD, self.apply)
        width = min(560, int((self.page.width or 560) - 60))
        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(i18n.t("m3u.title", name=os.path.basename(path)), color=self.theme["text_primary"],
                          size=17),
            content=ft.Column([self.name_in, self._text(self._counts()), self._text(i18n.t("m3u.hint"), size=11),
                               *self._review_rows()],
                              tight=True, width=width, scroll=ft.ScrollMode.AUTO, spacing=10),
            bgcolor=self.theme["surface_bg"],
            actions=[ft.TextButton(text=i18n.t("relocate.cancel"), on_click=lambda e: self.close(),
                                   style=ft.ButtonStyle(color=self.theme["text_secondary"])),
                     self.apply_btn],
        )
        self._refresh_apply()
        self.page.open(self.dialog)

    def close(self):
        if self.dialog is not None:
            self.page.close(self.dialog)
            self.dialog = None

    def _counts(self):
        found = m3u.counts(self.rows)
        sure = found.get(m3u.SURE, 0)
        parts = [i18n.t("m3u.count_path", n=found.get(m3u.BY_PATH, 0))]
        if sure:
            parts.append(i18n.t("m3u.count_sure", n=sure))
        if found.get(m3u.DOUBTFUL):
            parts.append(i18n.t("m3u.count_doubtful", n=found[m3u.DOUBTFUL]))
        if found.get(m3u.NONE):
            parts.append(i18n.t("m3u.count_none", n=found[m3u.NONE]))
        if found.get(m3u.REPEATED):
            parts.append(i18n.t("m3u.count_repeated", n=found[m3u.REPEATED]))
        if self.invalid:
            parts.append(i18n.t("m3u.count_invalid", n=self.invalid))
        return " · ".join(parts)

    # ---------------- filas: primero lo que pide decidir
    def _review_rows(self):
        order = {m3u.DOUBTFUL: 0, m3u.SURE: 1, m3u.NONE: 2}
        shown = sorted((order[row["status"]], i) for i, row in enumerate(self.rows) if row["status"] in order)
        return [self._row(i, self.rows[i]) for _rank, i in shown]

    def _heading(self, row):
        item = row["item"]
        return [ft.Text(item["label"] or m3u.file_name(item["location"]), size=13, weight=ft.FontWeight.BOLD,
                        color=self.theme["text_primary"]),
                self._text(i18n.t("m3u.in_list", path=item["location"]), size=11)]

    def _describe(self, t):
        artist = tl.clean_meta(t.get("artist"))
        name = f"{artist} — {t.get('title', '')}" if artist else t.get("title", "")
        seconds = float(t.get("duration") or 0)
        return name + (f" · {tl.fmt_hms(seconds)}" if seconds else "")

    def _row(self, i, row):
        lines = self._heading(row)
        if not row["candidates"]:
            lines.append(self._text(i18n.t("m3u.no_match"), color=self.theme["danger"]))
        else:
            options = [ft.Radio(value=_NONE, label=i18n.t("m3u.skip"))]
            for t in row["candidates"]:
                options.append(ft.Row([
                    ft.Radio(value=t["path"]),
                    ft.Column([ft.Text(self._describe(t), size=12, color=self.theme["text_primary"]),
                               self._text(t["path"], size=11)], spacing=0, tight=True, expand=True),
                ], vertical_alignment=ft.CrossAxisAlignment.CENTER))
            lines.append(ft.RadioGroup(value=self.choices.get(i) or _NONE,
                                       content=ft.Column(options, spacing=0, tight=True),
                                       on_change=lambda ev, i=i: self._choose(i, ev.control.value)))
        return ft.Container(ft.Column(lines, spacing=3, tight=True), padding=8,
                            border=ft.border.all(1, self.theme["border_color"]), border_radius=6)

    def _choose(self, i, value):
        self.choices[i] = "" if value == _NONE else value
        self._refresh_apply()

    def _refresh_apply(self):
        tracks, _repeated = m3u.chosen_tracks(self.rows, self.choices)
        self.apply_btn.text = i18n.t("m3u.apply", n=len(tracks))
        self.apply_btn.disabled = not tracks
        _upd(self.apply_btn)

    # ---------------- importar
    def apply(self, e=None):
        if self.dialog is None:
            return
        name = (self.name_in.value or "").strip()
        if not name:
            self.name_in.error_text = i18n.t("tracklist.name_required")
            _upd(self.name_in)
            return
        tracks, repeated = m3u.chosen_tracks(self.rows, self.choices)
        if not tracks:
            return
        self.close()
        self.on_import(name, tracks)
        left = len(self.rows) - len(tracks) - repeated + self.invalid
        message = i18n.t("m3u.done", n=len(tracks), name=name)
        if left:
            message += " " + i18n.t("m3u.done_left", n=left)
        snack(self.page, message)
