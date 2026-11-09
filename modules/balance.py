import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import build_appbar, fmt_eur


def build_balance_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("Balance")
    data = ds.get_data()

    cards = []
    sum_income = sum_exp = 0.0

    for fin in data["finances"]:
        income, total_exp, neto = ds.finance_totals(fin)
        sum_income += income
        sum_exp += total_exp
        exp_tiles = [
            ft.Text(f"• {x['concept']}: -{fmt_eur(x['amount'])}", size=12, color=theme["text_secondary"])
            for x in fin.get("expenses", [])
        ]
        cards.append(ft.Card(
            color=theme["card_bg"],
            content=ft.Container(
                content=ft.Column([
                    ft.Text(fin.get("title"), weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    ft.Row([
                        ft.Text(f"Ingresos: +{fmt_eur(income)}", size=12, color=theme["ok"]),
                        ft.Text(f"Gastos totales: -{fmt_eur(total_exp)}", size=12, color=theme["danger"]),
                        ft.Text(f"Beneficio neto: {fmt_eur(neto)}", weight=ft.FontWeight.BOLD, size=13,
                                color=theme["accent"]),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                    ft.Divider(height=8, color=theme["border_color"]),
                    ft.Text("Gastos detallados:", size=12, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
                    ft.Column(exp_tiles or [ft.Text("Sin gastos registrados", size=11, italic=True,
                                                    color=theme["text_secondary"])]),
                ]),
                padding=12, border=ft.border.all(1, theme["border_color"]), border_radius=8,
            ),
        ))

    if not cards:
        cards.append(ft.Text("Todavía no hay expedientes. Se crean automáticamente al añadir bolos en StagePass.",
                             size=12, italic=True, color=theme["text_secondary"]))

    summary = ft.Container(
        content=ft.Row([
            ft.Column([ft.Text("Ingresos totales", size=11, color=theme["text_secondary"]),
                       ft.Text(fmt_eur(sum_income), size=16, weight=ft.FontWeight.BOLD, color=theme["ok"])]),
            ft.Column([ft.Text("Gastos totales", size=11, color=theme["text_secondary"]),
                       ft.Text(fmt_eur(sum_exp), size=16, weight=ft.FontWeight.BOLD, color=theme["danger"])]),
            ft.Column([ft.Text("Beneficio neto", size=11, color=theme["text_secondary"]),
                       ft.Text(fmt_eur(sum_income - sum_exp), size=16, weight=ft.FontWeight.BOLD,
                               color=theme["accent"])]),
        ], alignment=ft.MainAxisAlignment.SPACE_AROUND, wrap=True),
        padding=12, bgcolor=theme["surface_bg"], border_radius=8, border=ft.border.all(1, theme["border_color"]),
    )

    return ft.View(
        route="/balance",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - Balance (Finanzas)"),
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Text("Expedientes financieros de giras y proyectos", size=18, weight=ft.FontWeight.BOLD,
                            color=theme["text_primary"]),
                    ft.Text("Sincronizado automáticamente con los eventos de StagePass.", size=12,
                            color=theme["text_secondary"]),
                    summary,
                    ft.Divider(height=10, color=theme["border_color"]),
                    *cards,
                ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=10),
                padding=15, expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]),
            )
        ],
    )
