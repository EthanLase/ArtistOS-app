from datetime import datetime
import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    btn, field, snack, build_appbar, form_dialog, confirm_dialog, parse_amount, fmt_eur,
)

STATUSES = ["Confirmado", "Pendiente", "Cancelado"]


def _valid_date(text):
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def build_stagepass_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("StagePass")
    data = ds.get_data()
    ready = {"v": False}

    events_col = ft.Column(spacing=10)

    # ------------------------------------------------------------ lista
    def render_events():
        events_col.controls.clear()
        events = sorted(data["events"], key=lambda e: e.get("date", ""))
        if not events:
            events_col.controls.append(ft.Text("Aún no hay conciertos. Pulsa «Nuevo Bolo».", size=12,
                                               italic=True, color=theme["text_secondary"]))
        for evt in events:
            fin = ds.get_finance(evt)
            income, total_exp, neto = ds.finance_totals(fin)
            linked = [c for c in data["contacts"] if c["id"] in evt.get("contacts_linked", [])]
            chips = [ft.Chip(label=ft.Text(f"{c['name']} ({c.get('role', '')})", size=11,
                                           color=theme["text_primary"]), bgcolor=theme["surface_bg"])
                     for c in linked]
            exp_controls = [ft.Text(f"• {x['concept']}: -{fmt_eur(x['amount'])}", size=11,
                                    color=theme["text_secondary"]) for x in fin.get("expenses", [])]

            events_col.controls.append(ft.Card(
                color=theme["card_bg"],
                content=ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(evt.get("title"), weight=ft.FontWeight.BOLD, size=16, expand=True,
                                    color=theme["text_primary"]),
                            ft.Chip(label=ft.Text(evt.get("status", ""), color=ft.Colors.WHITE),
                                    bgcolor=theme["dark_accent"]),
                            ft.IconButton(ft.Icons.SETTINGS_ROUNDED, icon_size=18, icon_color=theme["accent"],
                                          tooltip="Gestionar gastos y vínculos",
                                          on_click=lambda e, ev=evt: open_detail(ev)),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_size=18, icon_color=theme["danger"],
                                          tooltip="Eliminar bolo", on_click=lambda e, ev=evt: delete_event(ev)),
                        ], spacing=2),
                        ft.Text(f"📅 {evt.get('date')} | 📍 {evt.get('venue')}", size=12,
                                color=theme["text_secondary"]),
                        ft.Divider(height=8, color=theme["border_color"]),
                        ft.Row([
                            ft.Text(f"Caché: {fmt_eur(income)}", size=12, color=theme["ok"]),
                            ft.Text(f"Gastos: {fmt_eur(total_exp)}", size=12, color=theme["danger"]),
                            ft.Text(f"Neto: {fmt_eur(neto)}", weight=ft.FontWeight.BOLD, size=13,
                                    color=theme["accent"]),
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                        ft.Divider(height=6, color=theme["border_color"]),
                        ft.Text("Gastos desglosados:", size=11, weight=ft.FontWeight.BOLD,
                                color=theme["text_primary"]),
                        ft.Column(exp_controls or [ft.Text("Sin gastos añadidos", size=11, italic=True,
                                                           color=theme["text_secondary"])]),
                        ft.Divider(height=6, color=theme["border_color"]),
                        ft.Text("Equipo / Contactos vinculados (Roster):", size=11, weight=ft.FontWeight.BOLD,
                                color=theme["text_primary"]),
                        ft.Row(chips or [ft.Text("Ningún contacto asignado", size=11, italic=True,
                                                 color=theme["text_secondary"])], wrap=True),
                    ]),
                    padding=12, border=ft.border.all(1, theme["border_color"]), border_radius=8,
                ),
            ))
        if ready["v"]:
            events_col.update()

    # ------------------------------------------------------------ detalle del bolo
    def open_detail(evt):
        fin = ds.get_finance(evt)
        mounted = {"v": False}

        concept_in = field(theme, "Concepto (Hotel, Dietas...)", text_size=12, width=190)
        amount_in = field(theme, "Importe (€)", text_size=12, width=110, keyboard_type=ft.KeyboardType.NUMBER)
        cache_in = field(theme, "Caché pactado (€)", value=str(evt.get("cache", 0.0)), text_size=12,
                         keyboard_type=ft.KeyboardType.NUMBER)
        status_dd = ft.Dropdown(
            options=[ft.dropdown.Option(s) for s in STATUSES], value=evt.get("status", "Confirmado"),
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])
        net_text = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color=theme["accent"])
        expenses_col = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)

        def current_income():
            val = parse_amount(cache_in.value)
            return val if val is not None else float(evt.get("cache", 0.0))

        def refresh_expenses():
            expenses_col.controls.clear()
            for x in fin["expenses"]:
                expenses_col.controls.append(ft.Row([
                    ft.Text(f"• {x['concept']}: -{fmt_eur(x['amount'])}", size=12, expand=True,
                            color=theme["text_primary"]),
                    ft.IconButton(ft.Icons.DELETE, icon_size=16, icon_color=theme["danger"],
                                  on_click=lambda e, ex=x: remove_expense(ex)),
                ]))
            total = sum(float(x["amount"]) for x in fin["expenses"])
            net_text.value = f"Neto en tiempo real: {fmt_eur(current_income() - total)}"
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
                                        label_style=ft.TextStyle(size=12, color=theme["text_primary"])))
                  for c in data["contacts"]]

        refresh_expenses()

        def ok():
            val = parse_amount(cache_in.value)
            if val is None or val < 0:
                cache_in.error_text = "Importe no válido"
                cache_in.update()
                return False
            evt["cache"] = val
            fin["income"] = val
            evt["status"] = status_dd.value
            evt["contacts_linked"] = [cid for cid, chk in checks if chk.value]
            ds.save_data()
            render_events()

        dlg = form_dialog(page, theme, f"Gestionar: {evt['title']}", [
            ft.Row([ft.Text("Estado:", size=12, color=theme["text_secondary"]), status_dd]),
            cache_in,
            ft.Text("Añadir gastos desglosados:", size=12, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
            ft.Row([concept_in, amount_in, btn(theme, "Añadir", ft.Icons.ADD, add_expense)], wrap=True),
            ft.Container(expenses_col, height=110, padding=5, border=ft.border.all(1, theme["border_color"]),
                         border_radius=6),
            net_text,
            ft.Divider(height=8, color=theme["border_color"]),
            ft.Text("Asignar contactos del Roster:", size=12, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
            ft.Column([chk for _cid, chk in checks] or [
                ft.Text("No hay contactos. Créalos en Roster.", size=11, italic=True, color=theme["text_secondary"])],
                height=110, scroll=ft.ScrollMode.AUTO),
        ], "Guardar y Cerrar", ok, width=440)
        mounted["v"] = True
        return dlg

    # ------------------------------------------------------------ alta / baja
    def add_event_dialog(e=None):
        title_in = field(theme, "Nombre del Evento / Bolo...", autofocus=True)
        date_in = field(theme, "AAAA-MM-DD", value=datetime.now().strftime("%Y-%m-%d"))
        venue_in = field(theme, "Sala / Ciudad")
        cache_in = field(theme, "Caché pactado (€)", keyboard_type=ft.KeyboardType.NUMBER)

        def ok():
            title = (title_in.value or "").strip()
            date = (date_in.value or "").strip()
            cache = parse_amount(cache_in.value) if (cache_in.value or "").strip() else 0.0
            bad = False
            if not title:
                title_in.error_text = "Obligatorio"
                bad = True
            if not _valid_date(date):
                date_in.error_text = "Formato AAAA-MM-DD"
                bad = True
            if cache is None or cache < 0:
                cache_in.error_text = "Importe no válido"
                bad = True
            if bad:
                page.update()
                return False
            evt = {
                "id": ds.new_id("evt"), "title": title, "date": date,
                "venue": (venue_in.value or "").strip() or "Por confirmar",
                "cache": cache, "status": "Confirmado", "contacts_linked": [],
            }
            data["events"].append(evt)
            ds.get_finance(evt)  # crea el expediente financiero vinculado
            ds.save_data()
            render_events()

        form_dialog(page, theme, "Nuevo Concierto / Bolo", [title_in, date_in, venue_in, cache_in],
                    "Crear y Vincular", ok)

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

    return ft.View(
        route="/stagepass",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - StagePass (Giras y Bolos)"),
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text("Próximos Conciertos", size=18, weight=ft.FontWeight.BOLD,
                                color=theme["text_primary"]),
                        btn(theme, "Nuevo Bolo", ft.Icons.ADD_LOCATION, add_event_dialog),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                    ft.Divider(height=10, color=theme["border_color"]),
                    events_col,
                ], scroll=ft.ScrollMode.AUTO, expand=True),
                padding=15, expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]),
            )
        ],
    )
