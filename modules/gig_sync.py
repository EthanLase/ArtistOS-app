"""
Pestaña «Gig Sync» de LaSelecta: copiar una tracklist a un USB o disco (ADR 0018).

Aquí solo está la pantalla; quien compara y copia es usb_copy.
- Al enseñar la pestaña la revisión es rápida (sin leer los archivos) y nada sale en verde.
- «Comprobar» compara el contenido sin escribir nada; «Sincronizar» compara y copia.
- Lo comprobado no se recuerda: al volver a la pestaña, el USB puede ser otro.
- Solo hay una operación a la vez en toda la app y salir de LaSelecta la cancela.
- Un original que falta no se sustituye por otro archivo que se llame igual (ds.expected_path).
- Con la casilla marcada, tras copiar deja en el destino las listas de gig_lists (ADR 0022).
  Si la copia se cancela o se detiene, las listas no se tocan.
"""
import os
import shutil
import threading

import flet as ft

from modules import applog
from modules import data_store as ds
from modules import gig_lists
from modules import i18n
from modules import usb_copy as usb
from modules.ui_helpers import btn, snack

_log = applog.get_logger("gig_sync")

# De toda la app: al salir de LaSelecta, la copia cancelada tarda un poco en soltar el disco.
_BUSY = threading.Lock()


def _spawn(fn):
    threading.Thread(target=fn, daemon=True).start()


def _upd(*controls):
    for control in controls:
        try:
            control.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def _megabytes(size):
    return -(-size // (1024 * 1024))                  # hacia arriba: «hacen falta» no se queda corto


def source_for(stored):
    """El original de una entrada de tracklist, esté o no en su sitio."""
    path = ds.expected_path(stored)
    return usb.Source(path) if path else usb.Source(None, os.path.basename(stored or ""))


# ----------------------------------------------------------------- textos de cada estado
def _reason_text(reason):
    return {
        usb.SOURCE_UNREADABLE: i18n.t("gig.reason_source_unreadable"),
        usb.SOURCE_CHANGED: i18n.t("gig.reason_source_changed"),
        usb.TARGET_TAKEN: i18n.t("gig.reason_target_taken"),
        usb.TARGET_CHANGED: i18n.t("gig.reason_target_changed"),
        usb.BAD_COPY: i18n.t("gig.reason_bad_copy"),
        usb.WRITE_FAILED: i18n.t("gig.reason_write_failed"),
        usb.DISCONNECTED: i18n.t("gig.reason_disconnected"),
        usb.NO_SPACE: i18n.t("gig.reason_no_space"),
    }.get(reason, i18n.t("gig.reason_write_failed"))


def _other_name(item):
    """El nombre que tiene (o tendrá) en el destino, si no es el del original."""
    return item.target if item.target and item.target != item.source.file_name else ""


def _on_destination_as(item):
    name = _other_name(item)
    return i18n.t("gig.detail_stored_as", name=name) if name else ""


def checked_view(item):
    """(texto, color, detalle) de un tema tras comparar su contenido, antes de copiar."""
    status = item.status
    if status == usb.SAME:
        return i18n.t("gig.state_same"), "ok", _on_destination_as(item)
    if status == usb.NEW:
        return i18n.t("gig.state_new"), "warn", ""
    if status == usb.RENAMED:
        return i18n.t("gig.state_occupied"), "warn", i18n.t("gig.detail_would_copy_as", name=item.target)
    if status == usb.UPDATE:
        return i18n.t("gig.state_update"), "warn", i18n.t("gig.detail_would_update", name=item.target)
    if status == usb.SHARED:
        return i18n.t("gig.state_new"), "warn", i18n.t("gig.detail_would_share", name=item.target)
    if status == usb.MISSING:
        return i18n.t("gig.state_missing"), "danger", ""
    return i18n.t("gig.state_unreadable"), "danger", ""


def quick_view(item):
    """(texto, color, detalle) tras la revisión rápida. Nunca en verde."""
    return {
        usb.UNCHECKED: (i18n.t("gig.state_unchecked"), "text_secondary", ""),
        usb.NEW: (i18n.t("gig.state_new"), "warn", ""),
        usb.OCCUPIED: (i18n.t("gig.state_occupied"), "warn", ""),
        usb.MISSING: (i18n.t("gig.state_missing"), "danger", ""),
    }.get(item.status, (i18n.t("gig.state_unreadable"), "danger", ""))


def result_views(result):
    """{id(item): (texto, color, detalle)} de lo que pasó con cada tema al copiar."""
    views = {}
    for item in result.copied:
        text = i18n.t("gig.state_copied")
        views[id(item)] = (text, "ok", _on_destination_as(item))
    for item in result.updated:
        views[id(item)] = (i18n.t("gig.state_updated"), "ok", _on_destination_as(item))
    for item in result.same:
        views[id(item)] = (i18n.t("gig.state_same"), "ok", _on_destination_as(item))
    for item in result.missing:
        views[id(item)] = (i18n.t("gig.state_missing"), "danger", "")
    for item, reason in result.failed:
        views[id(item)] = (i18n.t("gig.state_failed"), "danger", _reason_text(reason))
    for item in result.pending:
        views[id(item)] = (i18n.t("gig.state_pending"), "text_secondary", "")
    return views


def check_summary(plan):
    count = {status: sum(1 for i in plan.items if i.status == status)
             for status in {i.status for i in plan.items}}
    if set(count) <= {usb.SAME}:
        return i18n.t("gig.check_all_good")
    parts = []
    if count.get(usb.SAME):
        parts.append(i18n.t("gig.count_same", n=count[usb.SAME]))
    pending = sum(count.get(s, 0) for s in (usb.NEW, usb.RENAMED, usb.UPDATE, usb.SHARED))
    if pending:
        parts.append(i18n.t("gig.count_to_copy", n=pending))
    if count.get(usb.MISSING):
        parts.append(i18n.t("gig.count_missing", n=count[usb.MISSING]))
    if count.get(usb.UNREADABLE):
        parts.append(i18n.t("gig.count_unreadable", n=count[usb.UNREADABLE]))
    return i18n.t("gig.check_done", details=" · ".join(parts))


def copy_headline(result):
    if result.cancelled:
        return i18n.t("gig.copy_cancelled")
    if result.stopped == usb.DISCONNECTED:
        return i18n.t("gig.copy_stopped_disconnected")
    if result.stopped == usb.NO_SPACE:
        return i18n.t("gig.copy_stopped_no_space")
    return i18n.t("gig.copy_ok") if result.ok else i18n.t("gig.copy_with_problems")


def _list_text(item):
    """Qué ha pasado con una de las listas."""
    name = item.name
    if item.status == gig_lists.NEW:
        status = "new_other" if item.renamed else gig_lists.NEW
    else:
        status = item.status
    return {
        (gig_lists.SERATO, "new"): lambda: i18n.t("gig.list_serato_new", name=name),
        (gig_lists.SERATO, "new_other"): lambda: i18n.t("gig.list_serato_new_other", name=name),
        (gig_lists.SERATO, "updated"): lambda: i18n.t("gig.list_serato_updated", name=name),
        (gig_lists.SERATO, "unchanged"): lambda: i18n.t("gig.list_serato_unchanged", name=name),
        (gig_lists.SERATO, "failed"): lambda: i18n.t("gig.list_serato_failed", error=item.error),
        (gig_lists.M3U8, "new"): lambda: i18n.t("gig.list_m3u8_new", name=name),
        (gig_lists.M3U8, "new_other"): lambda: i18n.t("gig.list_m3u8_new_other", name=name),
        (gig_lists.M3U8, "updated"): lambda: i18n.t("gig.list_m3u8_updated", name=name),
        (gig_lists.M3U8, "unchanged"): lambda: i18n.t("gig.list_m3u8_unchanged", name=name),
        (gig_lists.M3U8, "failed"): lambda: i18n.t("gig.list_m3u8_failed", error=item.error),
    }[item.kind, status]()


def listed_tracks(dest, result, tracks, sources, items):
    """Los temas que están en el destino tras una copia, en el orden de la tracklist y con la
    ruta de su copia."""
    there = {id(i) for i in result.copied + result.updated + result.same}
    found = {i.source.key: i for i in items if i.source.path}
    listed = []
    for track, source in zip(tracks, sources):
        item = found.get(source.key) if source.path else None
        if item and id(item) in there:
            listed.append(dict(track, path=os.path.join(dest, item.target)))
    return listed


def copy_summary(result, extra=()):
    """Resumen de una copia: titular, cuentas y avisos, uno por línea. «extra» va antes del
    aviso de expulsar."""
    renamed = sum(1 for i in result.copied if i.status == usb.RENAMED)
    parts = []
    if result.copied:
        parts.append(i18n.t("gig.count_copied", n=len(result.copied)))
    if renamed:
        parts.append(i18n.t("gig.count_renamed", n=renamed))
    if result.updated:
        parts.append(i18n.t("gig.count_updated", n=len(result.updated)))
    if result.same:
        parts.append(i18n.t("gig.count_same", n=len(result.same)))
    if result.missing:
        parts.append(i18n.t("gig.count_missing", n=len(result.missing)))
    if result.failed:
        parts.append(i18n.t("gig.count_failed", n=len(result.failed)))
    if result.pending:
        parts.append(i18n.t("gig.count_pending", n=len(result.pending)))
    lines = [copy_headline(result)]
    if parts:
        lines.append(" · ".join(parts))
    if not result.registry_saved:
        lines.append(i18n.t("gig.registry_not_saved"))
    lines += extra
    if result.stopped != usb.DISCONNECTED:
        lines.append(i18n.t("gig.eject"))
    return "\n".join(lines)


# ----------------------------------------------------------------- pestaña
class GigSyncTab:
    """La pestaña. `playlist(id)` da la tracklist elegida (o la activa), `tracks_of(playlist)` sus
    temas con título y artista en el mismo orden, y `pill` es la etiqueta de color de LaSelecta.
    `find_original(ruta_guardada)`, si se da, pone «Buscar archivo» en los originales que faltan, y
    `find_all()`, un botón para buscar todos mientras `missing_count()` no sea cero."""

    def __init__(self, page, theme, cfg, *, playlists, playlist, tracks_of, artist_label, pill,
                 pick_destination, find_original=None, find_all=None, missing_count=None):
        self.page, self.theme, self.cfg = page, theme, cfg
        self.playlists, self.playlist, self.tracks_of = playlists, playlist, tracks_of
        self.artist_label, self.pill = artist_label, pill
        self.find_original, self.find_all, self.missing_count = find_original, find_all, missing_count
        self.running = False
        self.alive = True
        self.cancel_requested = False
        # Una revisión lee el USB y puede tardar: dos a la vez podrían dejar en pantalla la antigua.
        self._painting = threading.RLock()

        secondary = theme["text_secondary"]
        self.dropdown = ft.Dropdown(options=[], width=260, content_padding=8, bgcolor=theme["dropdown_bg"],
                                    color=theme["text_primary"], border_color=theme["border_color"],
                                    hint_text=i18n.t("gig.choose_playlist"), on_change=self.render)
        self.dest_button = btn(theme, i18n.t("gig.pick_destination"), ft.Icons.USB, pick_destination,
                               bgcolor=theme["neutral_btn"])
        self.check_button = btn(theme, i18n.t("gig.check"), ft.Icons.FACT_CHECK, self.check,
                                bgcolor=theme["neutral_btn"])
        self.sync_button = btn(theme, i18n.t("gig.sync"), ft.Icons.SYNC, self.sync, bgcolor=theme["accent"])
        self.cancel_button = btn(theme, i18n.t("gig.cancel"), ft.Icons.CANCEL, self.cancel,
                                 bgcolor=theme["danger"], visible=False)
        self.find_all_button = btn(theme, i18n.t("relocate.find_all", n=0), ft.Icons.SEARCH, self._find_all,
                                   bgcolor=theme["neutral_btn"], visible=False,
                                   tooltip=i18n.t("relocate.find_all_tooltip"))
        self.dest_text = ft.Text("", size=11)
        self.lists_check = ft.Checkbox(value=bool(cfg.get("sync_lists")), on_change=self._toggle_lists)
        self.lists_hint = ft.Text("", size=11, color=secondary)
        self.status = ft.Text("", size=12, color=theme["accent"])
        self.bar = ft.ProgressBar(value=0, visible=False, color=theme["accent"])
        self.list = ft.ListView(expand=True, spacing=6, padding=4)
        self._show_destination_text()
        self._show_lists_option()

        self.container = ft.Container(
            content=ft.Column([
                ft.Text(i18n.t("gig.title"), size=16, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
                ft.Text(i18n.t("gig.description"), size=12, color=secondary),
                ft.Divider(height=10, color=theme["border_color"]),
                ft.Row([self.dropdown, self.dest_button, self.check_button, self.sync_button,
                        self.cancel_button, self.find_all_button], wrap=True, spacing=8, run_spacing=6),
                ft.Row([ft.Text(i18n.t("gig.destination_label"), size=11, weight=ft.FontWeight.BOLD,
                                color=secondary), self.dest_text], wrap=True),
                # El texto va aparte de la casilla para que pueda partirse en pantallas estrechas.
                ft.Row([self.lists_check,
                        ft.Text(i18n.t("gig.lists_option"), size=12, color=theme["text_primary"], expand=True)],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.lists_hint,
                self.status,
                self.bar,
                ft.Divider(height=5, color=theme["border_color"]),
                self.list,
            ], spacing=10, expand=True), padding=15, expand=True)

    # ---------------- selector y destino
    def refresh_playlists(self):
        playlists = self.playlists()
        self.dropdown.options = [ft.dropdown.Option(key=p["id"], text=f"{p['name']} ({len(p['tracks'])})")
                                 for p in playlists]
        if self.dropdown.value not in {p["id"] for p in playlists}:   # p. ej. se acaba de borrar
            current = self.playlist(None)
            self.dropdown.value = current["id"] if current else None
        _upd(self.dropdown)

    def _show_destination_text(self):
        dest = self.cfg["sync_dest_dir"]
        self.dest_text.value = dest or i18n.t("gig.no_destination_set")
        self.dest_text.color = self.theme["text_secondary"] if dest else self.theme["warn"]

    def show_destination(self):
        """Se ha elegido otro destino."""
        self._show_destination_text()
        self._show_lists_option()
        _upd(self.dest_text, self.lists_check, self.lists_hint)
        self.render()

    # ---------------- listas para otros programas
    def _lists_place(self):
        """(raíz del disco, motivo): dónde irían las listas, o por qué no se pueden dejar."""
        dest = self.cfg["sync_dest_dir"]
        return gig_lists.disk_root(dest) if dest else ("", "")

    def _show_lists_option(self):
        root, reason = self._lists_place()
        self.lists_check.disabled = self.running or not root
        if root:
            hint = i18n.t("gig.lists_close_serato") if self.lists_check.value else ""
        else:
            hint = {gig_lists.SYSTEM_DISK: lambda: i18n.t("gig.lists_system_disk"),
                    gig_lists.NETWORK: lambda: i18n.t("gig.lists_network"),
                    gig_lists.NOT_WINDOWS: lambda: i18n.t("gig.lists_not_windows"),
                    }.get(reason, lambda: "")()
        self.lists_hint.value = hint
        self.lists_hint.visible = bool(hint)

    def _toggle_lists(self, e=None):
        self.cfg["sync_lists"] = bool(self.lists_check.value)
        ds.save_data()
        self._show_lists_option()
        _upd(self.lists_hint)

    def _destination(self):
        dest = self.cfg["sync_dest_dir"]
        return dest if dest and os.path.isdir(dest) else ""

    def _selection(self):
        playlist = self.playlist(self.dropdown.value)
        return playlist if playlist and playlist["tracks"] else None

    # ---------------- lista
    def _message(self, status, hint=""):
        self.status.value = status
        # Lista nueva, nunca clear() + append(): está en pantalla y esto puede correr en otro hilo.
        self.list.controls = [ft.Text(hint, size=12, italic=True,
                                      color=self.theme["text_secondary"])] if hint else []
        _upd(self.status, self.list)

    def _find(self, stored):
        if not self.running:                          # durante una copia no se toca la tracklist
            self.find_original(stored)

    def _find_all(self, e=None):
        if not self.running:
            self.find_all()

    def _update_find_all(self):
        if not (self.find_all and self.missing_count):
            return
        count = self.missing_count()
        self.find_all_button.text = i18n.t("relocate.find_all", n=count)
        self.find_all_button.visible = count > 0
        _upd(self.find_all_button)

    def _row(self, track, view, item):
        text, color, detail = view
        theme = self.theme
        lines = [
            ft.Text(track["title"], size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
            ft.Text(f"{self.artist_label(track['artist'])} · {track['file']}", size=11,
                    color=theme["text_secondary"]),
        ]
        if detail:
            lines.append(ft.Text(detail, size=11, color=theme["text_primary"]))
        stored = track["stored"]
        if item.status == usb.MISSING and stored and self.find_original:
            lines.append(ft.TextButton(text=i18n.t("relocate.find"), icon=ft.Icons.SEARCH,
                                       on_click=lambda e: self._find(stored)))
        return ft.Container(
            content=ft.Row([ft.Column(lines, spacing=2, expand=True), self.pill(theme, text, theme[color])],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=6, bgcolor=theme["card_bg"], border_radius=8,
            border=ft.border.all(1, theme["border_color"]),
        )

    def _show_rows(self, tracks, sources, items, view_of):
        """Una fila por entrada de la tracklist; dos entradas del mismo archivo comparten estado."""
        found = {i.source.key: i for i in items if i.source.path}
        unpathed = iter([i for i in items if not i.source.path])
        rows = []
        for track, source in zip(tracks, sources):
            item = found[source.key] if source.path else next(unpathed)
            rows.append(self._row(track, view_of(item), item))
        self.list.controls = rows
        _upd(self.list)

    def _collect(self, playlist):
        tracks = [dict(track, stored=entry["path"])
                  for track, entry in zip(self.tracks_of(playlist), playlist["tracks"])]
        return tracks, [source_for(entry["path"]) for entry in playlist["tracks"]]

    def render(self, e=None):
        """Revisión rápida. No hace nada mientras se compara o copia."""
        with self._painting:
            self._quick_review()

    def _quick_review(self):
        if self.running:
            return
        self._update_find_all()
        dest = self._destination()
        if not dest:
            self._message(i18n.t("gig.need_destination"), i18n.t("gig.need_destination_hint"))
            return
        playlist = self._selection()
        if not playlist:
            self._message(i18n.t("gig.need_playlist"), i18n.t("gig.empty_playlist_hint"))
            return
        tracks, sources = self._collect(playlist)
        try:
            items = usb.quick_check(sources, dest)
        except usb.DestinationUnavailable:
            self._message(i18n.t("gig.destination_gone"))
            return
        self.status.value = i18n.t("gig.quick_hint", check=i18n.t("gig.check"), sync=i18n.t("gig.sync"))
        _upd(self.status)
        self._show_rows(tracks, sources, items, quick_view)

    # ---------------- comprobar y copiar
    def check(self, e=None):
        self._start(copy=False)

    def sync(self, e=None):
        self._start(copy=True)

    def cancel(self, e=None):
        if self.running:
            self.cancel_requested = True
            self._say(i18n.t("gig.cancelling"))

    def close(self):
        """Se sale de LaSelecta: lo que esté en marcha se cancela."""
        self.alive = False
        self.cancel_requested = True

    def _cancelled(self):
        return self.cancel_requested or not self.alive

    def _say(self, text, fraction=None):
        if not self.alive:
            return
        self.status.value = text
        if fraction is not None:
            self.bar.value = fraction
        _upd(self.status, self.bar)

    def _set_running(self, running):
        self.running = running
        for control in (self.dropdown, self.dest_button, self.check_button, self.sync_button,
                        self.find_all_button):
            control.disabled = running
        self.cancel_button.visible = running
        self.bar.visible = running
        self._show_lists_option()
        _upd(self.dropdown, self.dest_button, self.check_button, self.sync_button, self.find_all_button,
             self.cancel_button, self.bar, self.lists_check, self.lists_hint)

    def _start(self, copy):
        if self.running:
            return
        dest = self._destination()
        if not dest:
            snack(self.page, i18n.t("gig.need_destination"))
            return
        playlist = self._selection()
        if not playlist:
            snack(self.page, i18n.t("gig.need_playlist"))
            return
        if not _BUSY.acquire(blocking=False):
            snack(self.page, i18n.t("gig.busy"))
            return
        try:
            tracks, sources = self._collect(playlist)
            root = self._lists_place()[0]
            lists = ((playlist["id"], ds.safe_name(playlist["name"]), root)
                     if copy and root and self.lists_check.value else None)
            self.cancel_requested = False
            self._set_running(True)
            self._say(i18n.t("gig.preparing"), 0)
            _spawn(lambda: self._work(copy, dest, tracks, sources, lists))
        except BaseException:
            self._set_running(False)
            _BUSY.release()
            raise

    def _work(self, copy, dest, tracks, sources, lists):
        show = None                                   # lo que se pinta al terminar
        try:
            show = self._run(copy, dest, tracks, sources, lists)
        except usb.Cancelled:
            show = (i18n.t("gig.check_cancelled"), None, None, "")
        except usb.DestinationUnavailable:
            show = (i18n.t("gig.destination_gone"), None, None, i18n.t("gig.destination_gone"))
        except Exception:
            _log.warning("Falló una operación de Gig Sync", exc_info=True)
            show = (i18n.t("gig.unexpected_error"), None, None, i18n.t("gig.unexpected_error"))
        finally:
            _BUSY.release()
            self.running = False
        if not self.alive:
            return
        self._set_running(False)
        status, items, view_of, notice = show
        if items is None:
            self.render()                             # no hay resultados: se vuelve a la revisión rápida
        else:
            self._show_rows(tracks, sources, items, view_of)
        self.status.value = status
        _upd(self.status)
        if notice:
            snack(self.page, notice)

    def _make_lists(self, lists, result, plan, tracks, sources):
        """Deja las listas tras una copia. Devuelve (líneas del resumen, aviso si algo ha fallado)."""
        if result.cancelled or result.stopped or self._cancelled():
            return [i18n.t("gig.lists_skipped")], ""
        list_id, name, root = lists
        listed = listed_tracks(plan.dest, result, tracks, sources, plan.items)
        if not listed:
            return [i18n.t("gig.lists_nothing")], ""
        outcome = gig_lists.write(plan.dest, root, list_id, name, listed)
        lines = [_list_text(item) for item in outcome.lists]
        failed = [text for text, item in zip(lines, outcome.lists) if item.status == gig_lists.FAILED]
        if len(listed) < len(tracks) and len(failed) < len(outcome.lists):
            lines.append(i18n.t("gig.lists_omitted", n=len(tracks) - len(listed)))
        if not outcome.record_saved:
            lines.append(i18n.t("gig.lists_record_not_saved"))
        return lines, "\n".join(failed)

    def _run(self, copy, dest, tracks, sources, lists):
        """Devuelve (texto de estado, items, función de vista, aviso emergente)."""
        def comparing(done, total):
            self._say(i18n.t("gig.comparing", done=done, total=total), done / total)

        plan = usb.make_plan(sources, dest, cancel=self._cancelled, progress=comparing)
        if not copy:
            return check_summary(plan), plan.items, checked_view, ""

        try:
            free = shutil.disk_usage(dest).free
        except OSError as ex:
            raise usb.DestinationUnavailable("No se puede medir el espacio libre") from ex
        needed = plan.space_needed()
        if needed > free:
            text = i18n.t("gig.does_not_fit", needed=_megabytes(needed), free=free // (1024 * 1024))
            return text, plan.items, checked_view, text

        total_bytes = max(plan.copy_bytes, 1)
        progress = {"bytes": 0, "percent": -1, "label": i18n.t("gig.preparing")}

        def on_item(item, number, total):
            progress["label"] = i18n.t("gig.copying", number=number, total=total, name=item.target)
            self._say(progress["label"], progress["bytes"] / total_bytes)

        def on_bytes(size):
            progress["bytes"] += size
            percent = int(100 * progress["bytes"] / total_bytes)
            if percent != progress["percent"]:        # sin esto, un refresco por cada trozo
                progress["percent"] = percent
                self._say(progress["label"], min(percent / 100, 1))

        result = usb.copy(plan, progress=on_bytes, cancel=self._cancelled, on_item=on_item)
        views = result_views(result)
        lines, problem = self._make_lists(lists, result, plan, tracks, sources) if lists else ([], "")
        return (copy_summary(result, lines), plan.items, lambda item: views.get(id(item)) or checked_view(item),
                problem or copy_headline(result))
