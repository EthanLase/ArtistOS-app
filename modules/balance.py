"""Balance: las cuentas de los bolos de StagePass, separadas por estado (ADR 0030)."""
import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    PAGE_PAD, badge, build_appbar, empty_state, fmt_date, fmt_eur, is_compact, on_compact_change, panel, rows_panel,
    status_color, two_lines,
)

COLS = {"status": 120, "money": 110}       # ancho de las columnas en pantallas anchas


def _plural(n, one, other):
    return f"{n} {one if n == 1 else other}"


def build_balance_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("Balance")
    data = ds.get_data()
    opened = set()                                # expedientes con los gastos desplegados
    list_box = ft.Container()
    ready = {"v": False}
    events = {e.get("id"): e for e in data["events"]}

    def stat(label, value, note, color=None):
        return panel(theme, ft.Column([
            ft.Text(label, size=13, color=theme["text_secondary"]),
            ft.Text(fmt_eur(value), size=22, weight=ft.FontWeight.W_600, color=color or theme["text_primary"],
                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ft.Text(note, size=12, color=theme["text_secondary"]),
        ], spacing=2), padding=14, col={"xs": 6, "md": 3})

    t = ds.balance_totals()
    summary = ft.ResponsiveRow([
        stat("Ingresos", t["income"], _plural(t["confirmed"], "bolo confirmado", "bolos confirmados")),
        stat("Gastos", t["expenses"], "de esos bolos"),
        stat("Beneficio", t["net"], "ingresos menos gastos", theme["ok"] if t["net"] >= 0 else theme["danger"]),
        stat("Por confirmar", t["pending_income"], _plural(t["pending"], "bolo pendiente", "bolos pendientes"),
             theme["warn"]),
    ], spacing=12, run_spacing=12)

    def amount(text, color=None, bold=False):
        return ft.Text(text, size=14, width=COLS["money"], text_align=ft.TextAlign.RIGHT,
                       color=color or theme["text_primary"], weight=ft.FontWeight.W_600 if bold else None)

    def toggle(fin):
        opened.symmetric_difference_update({fin["id"]})
        render()

    def finance_row(fin, compact):
        evt = events.get(fin.get("event_id")) or {}
        income, spent, net = ds.finance_totals(fin)
        status = ds.finance_status(fin)
        # Un bolo cancelado no deja caché ni neto
        income_text, net_text = ("—", "—") if status == ds.CANCELLED else (fmt_eur(income), fmt_eur(net))
        title = evt.get("title") or fin.get("title") or ""
        date = fmt_date(evt.get("date"))
        # Solo lo confirmado lleva color: es lo único que suma arriba
        tone = theme["text_secondary"] if status != ds.CONFIRMED else theme["ok"] if net >= 0 else theme["danger"]
        state = badge(theme, status, status_color(theme, status))
        is_open = fin["id"] in opened
        arrow = ft.Icon(ft.Icons.EXPAND_LESS if is_open else ft.Icons.EXPAND_MORE, size=20,
                        color=theme["text_secondary"])
        if compact:
            row = ft.Row([two_lines(theme, title, date),
                          ft.Column([ft.Text(net_text, size=14, weight=ft.FontWeight.W_600, color=tone), state],
                                    spacing=4, tight=True, horizontal_alignment=ft.CrossAxisAlignment.END),
                          arrow], spacing=10)
        else:
            row = ft.Row([two_lines(theme, title, date), ft.Container(state, width=COLS["status"],
                                                                      alignment=ft.alignment.center_left),
                          amount(income_text), amount(fmt_eur(spent)), amount(net_text, tone, True), arrow],
                         spacing=12)
        lines = [ft.Container(row, on_click=lambda e: toggle(fin), tooltip="Ver los gastos")]
        if is_open and compact:         # en el móvil no hay columnas: el caché se ve al desplegar
            lines.append(ft.Row([ft.Text("Caché", size=14, color=theme["text_secondary"], expand=True),
                                 ft.Text(income_text, size=14, color=theme["text_primary"])]))
        if is_open:
            lines += [ft.Row([ft.Text(x["concept"], size=14, color=theme["text_secondary"], expand=True),
                              ft.Text(fmt_eur(x["amount"]), size=14, color=theme["text_primary"])])
                      for x in fin.get("expenses", [])] or [
                ft.Text("Sin gastos. Se añaden al editar el bolo en StagePass.", size=14,
                        color=theme["text_secondary"])]
        return ft.Column(lines, spacing=8)

    def header():
        def head(text, **kw):
            return ft.Text(text, size=13, color=theme["text_secondary"], **kw)
        right = dict(width=COLS["money"], text_align=ft.TextAlign.RIGHT)
        return ft.Row([head("Bolo", expand=True), head("Estado", width=COLS["status"]), head("Ingresos", **right),
                       head("Gastos", **right), head("Neto", **right), ft.Container(width=20)], spacing=12)

    def render():
        compact = is_compact(page)
        fins = sorted(data["finances"], reverse=True,
                      key=lambda f: str((events.get(f.get("event_id")) or {}).get("date") or ""))
        rows = [finance_row(f, compact) for f in fins]
        list_box.content = rows_panel(theme, rows if compact else [header(), *rows]) if rows else empty_state(
            theme, ft.Icons.ACCOUNT_BALANCE_WALLET_OUTLINED,
            "Todavía no hay cuentas. Se crean solas al añadir bolos en StagePass.")
        if ready["v"]:
            list_box.update()

    render()
    ready["v"] = True
    on_compact_change(page, render)

    return ft.View(
        route="/balance",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "Balance", subtitle="Se calcula con los bolos de StagePass"),
        controls=[ft.Container(
            ft.Column([summary, list_box], scroll=ft.ScrollMode.AUTO, expand=True, spacing=16),
            padding=ft.padding.symmetric(horizontal=PAGE_PAD, vertical=12), expand=True)],
    )
