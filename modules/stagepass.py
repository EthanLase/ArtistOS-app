from datetime import datetime
import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    PAGE_PAD, badge, btn, build_appbar, confirm_dialog, date_block, empty_state, field, fmt_eur, form_dialog, icon_box,
    is_compact, on_compact_change, panel, parse_amount, parse_date, radius, segmented, status_color, two_lines,
)


def build_stagepass_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("StagePass")
    data = ds.get_data()
    ready = {"v": False}

    events_col = ft.Column(spacing=12)
    tabs_box = ft.Container()          # Próximos / Pasados
    shown = {"v": "next"}

    # ------------------------------------------------------------ lista
    def show(key):
        shown["v"] = key
        render_events()

    def money(label, value, color):
        """Un importe con su nombre. `None` sale como «—»: un bolo cancelado no deja caché ni neto."""
        return ft.Column([ft.Text(label, size=12, color=theme["text_secondary"]),
                          ft.Text("—" if value is None else fmt_eur(value), size=14, weight=ft.FontWeight.W_600, color=color)],
                         spacing=0, tight=True)

    def detail(label, text):
        return ft.Column([ft.Text(label, size=12, color=theme["text_secondary"]),
                          ft.Text(text, size=14, color=theme["text_primary"])],
                         spacing=1, col={"xs": 12, "md": 6})

    def event_card(evt, compact):
        fin = ds.get_finance(evt)
        income, spent, net = ds.finance_totals(fin)
        status = evt.get("status") or ds.CONFIRMED
        cancelled = status == ds.CANCELLED
        amounts = [
            money("Caché", None if cancelled else income, theme["text_secondary"] if cancelled else theme["text_primary"]),
            money("Gastos", spent, theme["text_primary"]),
            money("Neto", None if cancelled else net, theme["text_secondary"] if cancelled else theme["ok"] if net >= 0 else theme["danger"]),
        ]
        buttons = [
            ft.IconButton(ft.Icons.EDIT_OUTLINED, icon_size=20, icon_color=theme["text_secondary"],
                          tooltip="Editar el bolo, sus gastos y su equipo", on_click=lambda e: open_detail(evt)),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_size=20, icon_color=theme["text_secondary"],
                          tooltip="Eliminar bolo", on_click=lambda e: delete_event(evt)),
        ]
        state = badge(theme, status, status_color(theme, status))
        head = [date_block(theme, evt.get("date")), two_lines(theme, evt.get("title") or "", evt.get("venue") or "", 16)]
        if compact:
            rows = [ft.Row([*head, state], spacing=12),
                    ft.Row([ft.Row(amounts, spacing=16, expand=True, wrap=True), ft.Row(buttons, spacing=0, tight=True)])]
        else:
            rows = [ft.Row([*head, *amounts, state, ft.Row(buttons, spacing=0, tight=True)], spacing=20)]
        linked = [c.get("name") or "" for c in data["contacts"] if c["id"] in evt.get("contacts_linked", [])]
        extra = []
        if fin["expenses"]:
            extra.append(detail("Gastos", " · ".join(f"{x['concept']} {fmt_eur(x['amount'])}" for x in fin["expenses"])))
        if linked:
            extra.append(detail("Equipo", ", ".join(linked)))
        if extra:
            rows += [ft.Divider(height=1, color=theme["border_color"]), ft.ResponsiveRow(extra, run_spacing=8)]
        return panel(theme, ft.Column(rows, spacing=12))

    def render_events():
        upcoming, past = ds.split_events(data["events"])
        tabs_box.content = segmented(theme, [("next", f"Próximos ({len(upcoming)})"), ("past", f"Pasados ({len(past)})")],
                                     shown["v"], show)
        events, compact = (upcoming if shown["v"] == "next" else past), is_compact(page)
        # Lista nueva y no cambios en el sitio: ver la primera regla de la sección 5 de CLAUDE.md
        events_col.controls = [event_card(evt, compact) for evt in events] or [
            empty_state(theme, ft.Icons.EVENT, "Aún no hay bolos. Pulsa «Nuevo bolo» para añadir el primero."
                        if shown["v"] == "next" else "Todavía no hay bolos pasados.")]
        if ready["v"]:
            page.update()

    # ------------------------------------------------------------ detalle del bolo
    def open_detail(evt):
        fin = ds.get_finance(evt)
        mounted = {"v": False}

        title_in = field(theme, "Nombre del bolo", value=evt.get("title") or "")
        date_in = field(theme, "Fecha", value=evt.get("date") or "", expand=True)
        venue_in = field(theme, "Sala o ciudad", value=evt.get("venue") or "")
        concept_in = field(theme, "Concepto", expand=3)
        amount_in = field(theme, "Importe", expand=2, keyboard_type=ft.KeyboardType.NUMBER)
        cache_in = field(theme, "Caché pactado (€)", value=f"{float(evt.get('cache') or 0):g}".replace(".", ","),
                         keyboard_type=ft.KeyboardType.NUMBER)
        status_dd = ft.Dropdown(
            label="Estado", label_style=ft.TextStyle(color=theme["text_secondary"], size=14), expand=True,
            options=[ft.dropdown.Option(s) for s in ds.EVENT_STATUSES], value=evt.get("status") or ds.CONFIRMED,
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"],
            border_radius=radius(theme, 4))
        net_text = ft.Text("", size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"])
        expenses_col = ft.Column(spacing=0)

        def current_income():
            val = parse_amount(cache_in.value)
            return val if val is not None else float(evt.get("cache", 0.0))

        def refresh_expenses():
            expenses_col.controls.clear()
            for x in fin["expenses"]:
                expenses_col.controls.append(ft.Row([
                    ft.Text(f"{x['concept']}: {fmt_eur(x['amount'])}", size=14, expand=True,
                            color=theme["text_primary"]),
                    ft.IconButton(ft.Icons.CLOSE, icon_size=18, icon_color=theme["text_secondary"], tooltip="Quitar gasto",
                                  on_click=lambda e, ex=x: remove_expense(ex)),
                ]))
            total = sum(float(x["amount"]) for x in fin["expenses"])
            net_text.value = f"Neto: {fmt_eur(current_income() - total)}"
            if mounted["v"]:
                expenses_col.update()
                net_text.update()

        def remove_expense(x):
            fin["expenses"].remove(x)
            ds.save_data()
            refresh_expenses()

        def add_expense(e):
            concept = (concept_in.value or "").strip()
            amount = parse_amount(amount_in.value)
            if not concept:
                concept_in.error_text = "Obligatorio"
                concept_in.update()
                return
            if amount is None or amount < 0:
                amount_in.error_text = "Número"
                amount_in.update()
                return
            fin["expenses"].append({"concept": concept, "amount": amount})
            ds.save_data()
            concept_in.value = ""
            amount_in.value = ""
            concept_in.error_text = None
            amount_in.error_text = None
            concept_in.update()
            amount_in.update()
            refresh_expenses()

        cache_in.on_change = lambda e: refresh_expenses()

        checks = [(c["id"], ft.Checkbox(label=f"{c['name']} ({c.get('role', '')})",
                                        value=c["id"] in evt.get("contacts_linked", []),
                                        label_style=ft.TextStyle(size=14, color=theme["text_primary"])))
                  for c in data["contacts"]]

        refresh_expenses()

        def ok():
            val = check_event(title_in, date_in, cache_in)
            if val is None:
                return False
            evt.update(title=title_in.value.strip(), date=date_in.value.strip(),
                       venue=(venue_in.value or "").strip() or "Por confirmar", cache=val)
            fin["title"] = f"Finanzas: {evt['title']}"      # el nombre de los expedientes nuevos (data_store)
            fin["income"] = val
            evt["status"] = status_dd.value
            evt["contacts_linked"] = [cid for cid, chk in checks if chk.value]
            ds.save_data()
            render_events()

        def label(text):
            return ft.Text(text, size=14, weight=ft.FontWeight.W_600, color=theme["text_primary"])

        dlg = form_dialog(page, theme, "Editar bolo", [
            title_in, ft.Row([date_in, status_dd]), venue_in, cache_in,
            label("Gastos"),
            ft.Row([concept_in, amount_in, icon_box(theme, ft.Icons.ADD, "Añadir gasto", add_expense)]),
            expenses_col,
            net_text,
            label("Equipo"),
            ft.Column([chk for _cid, chk in checks] or [
                ft.Text("No hay contactos. Créalos en Roster.", size=14, color=theme["text_secondary"])], spacing=0),
        ], "Guardar", ok, width=440)
        mounted["v"] = True
        return dlg

    # ------------------------------------------------------------ alta / baja
    def check_event(title_in, date_in, cache_in):
        """Valida los campos de un bolo y marca los que están mal. Devuelve el caché, o None si algo falla."""
        cache = parse_amount(cache_in.value) if (cache_in.value or "").strip() else 0.0
        title_in.error_text = None if (title_in.value or "").strip() else "Obligatorio"
        date_in.error_text = None if parse_date(date_in.value) else "Formato AAAA-MM-DD"
        cache_in.error_text = None if cache is not None and 0 <= cache < float("inf") else "Importe no válido"
        if title_in.error_text or date_in.error_text or cache_in.error_text:
            page.update()
            return None
        return cache

    def add_event_dialog(e=None):
        title_in = field(theme, "Nombre del bolo", autofocus=True)
        date_in = field(theme, "Fecha", value=datetime.now().strftime("%Y-%m-%d"))
        venue_in = field(theme, "Sala o ciudad")
        cache_in = field(theme, "Caché pactado (€)", keyboard_type=ft.KeyboardType.NUMBER)

        def ok():
            cache = check_event(title_in, date_in, cache_in)
            if cache is None:
                return False
            evt = {
                "id": ds.new_id("evt"), "title": title_in.value.strip(), "date": date_in.value.strip(),
                "venue": (venue_in.value or "").strip() or "Por confirmar",
                "cache": cache, "status": ds.CONFIRMED, "contacts_linked": [],
            }
            data["events"].append(evt)
            ds.get_finance(evt)  # crea el expediente financiero vinculado
            ds.save_data()
            render_events()

        form_dialog(page, theme, "Nuevo bolo", [title_in, date_in, venue_in, cache_in],
                    "Crear", ok)

    def delete_event(evt):
        def do_delete():
            data["events"].remove(evt)
            data["finances"][:] = [f for f in data["finances"] if f.get("event_id") != evt["id"]]
            ds.save_data()
            render_events()

        confirm_dialog(page, theme, "Eliminar bolo",
                       f"¿Eliminar «{evt.get('title')}» y su expediente financiero?", do_delete)

    render_events()
    ready["v"] = True
    on_compact_change(page, render_events)

    return ft.View(
        route="/stagepass",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "StagePass", subtitle="Tus bolos, con caché, gastos y equipo",
                            actions=lambda: [btn(theme, "Nuevo bolo", ft.Icons.ADD, add_event_dialog)]),
        controls=[ft.Container(
            ft.Column([tabs_box, events_col], scroll=ft.ScrollMode.AUTO, expand=True, spacing=16),
            padding=ft.padding.symmetric(horizontal=PAGE_PAD, vertical=12), expand=True)],
    )
