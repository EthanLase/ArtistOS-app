import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import btn, field, build_appbar, form_dialog, confirm_dialog


def unlink_contact(data, contact_id):
    """Quita un contacto de los bolos (StagePass) y de los equipos de proyecto (ControlRoom)."""
    for evt in data["events"]:
        if contact_id in evt.get("contacts_linked", []):
            evt["contacts_linked"].remove(contact_id)
    for proj in data["projects"]:
        team = proj.get("team")
        if isinstance(team, list):
            team[:] = [m for m in team if not (isinstance(m, dict) and m.get("contact_id") == contact_id)]


def build_roster_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("Roster")
    data = ds.get_data()
    ready = {"v": False}

    contacts_col = ft.Column(spacing=10)

    def render_contacts():
        contacts_col.controls.clear()
        if not data["contacts"]:
            contacts_col.controls.append(ft.Text("Agenda vacía. Pulsa «Nuevo Contacto».", size=12, italic=True,
                                                 color=theme["text_secondary"]))
        for c in data["contacts"]:
            phone = c.get("phone", "")
            email = c.get("email", "")
            has_phone = phone and phone != "N/A"
            has_email = email and email != "N/A"
            contacts_col.controls.append(ft.Card(
                color=theme["card_bg"],
                content=ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(c.get("name"), weight=ft.FontWeight.BOLD, size=15, expand=True,
                                    color=theme["text_primary"]),
                            ft.Chip(label=ft.Text(c.get("role", ""), color=ft.Colors.WHITE),
                                    bgcolor=theme["dark_accent"]),
                        ]),
                        ft.Text(f"📞 {phone} | ✉️ {email}", size=12, color=theme["text_secondary"]),
                        ft.Row([
                            ft.IconButton(ft.Icons.PHONE, icon_color=theme["accent"], tooltip="Llamar",
                                          disabled=not has_phone,
                                          on_click=lambda e, p=phone: page.launch_url(f"tel:{p.replace(' ', '')}")),
                            ft.IconButton(ft.Icons.EMAIL, icon_color=theme["accent"], tooltip="Enviar correo",
                                          disabled=not has_email,
                                          on_click=lambda e, m=email: page.launch_url(f"mailto:{m}")),
                            ft.IconButton(ft.Icons.EDIT, icon_color=theme["text_secondary"], tooltip="Editar",
                                          on_click=lambda e, ct=c: contact_dialog(ct)),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=theme["danger"], tooltip="Eliminar",
                                          on_click=lambda e, ct=c: delete_contact(ct)),
                        ], spacing=0),
                    ], spacing=4),
                    padding=12, border=ft.border.all(1, theme["border_color"]), border_radius=8,
                ),
            ))
        if ready["v"]:
            contacts_col.update()

    def contact_dialog(contact=None):
        name_in = field(theme, "Nombre del Contacto...", value=contact.get("name", "") if contact else "",
                        autofocus=True)
        role_in = field(theme, "Rol (Técnico, Promotor, Beatmaker...)", value=contact.get("role", "") if contact else "")
        phone_in = field(theme, "Teléfono", keyboard_type=ft.KeyboardType.PHONE,
                         value=(contact.get("phone", "") if contact else "").replace("N/A", ""))
        email_in = field(theme, "Correo Electrónico", keyboard_type=ft.KeyboardType.EMAIL,
                         value=(contact.get("email", "") if contact else "").replace("N/A", ""))

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                name_in.update()
                return False
            values = {
                "name": name,
                "role": (role_in.value or "").strip() or "Colaborador",
                "phone": (phone_in.value or "").strip() or "N/A",
                "email": (email_in.value or "").strip() or "N/A",
            }
            if contact:
                contact.update(values)
            else:
                data["contacts"].append({"id": ds.new_id("cont"), **values})
            ds.save_data()
            render_contacts()

        form_dialog(page, theme, "Editar Contacto" if contact else "Nuevo Contacto CRM",
                    [name_in, role_in, phone_in, email_in], "Guardar en CRM", ok)

    def delete_contact(contact):
        def do_delete():
            data["contacts"].remove(contact)
            unlink_contact(data, contact["id"])  # sin vínculos huérfanos en bolos ni proyectos
            ds.save_data()
            render_contacts()

        confirm_dialog(page, theme, "Eliminar contacto",
                       f"¿Eliminar a «{contact.get('name')}»? También se desvinculará de los bolos y de los proyectos.", do_delete)

    render_contacts()
    ready["v"] = True

    return ft.View(
        route="/roster",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - Roster (CRM & Contactos)"),
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text("Agenda de Contactos Musicales", size=18, weight=ft.FontWeight.BOLD,
                                color=theme["text_primary"]),
                        btn(theme, "Nuevo Contacto", ft.Icons.PERSON_ADD, lambda _: contact_dialog()),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                    ft.Divider(height=10, color=theme["border_color"]),
                    contacts_col,
                ], scroll=ft.ScrollMode.AUTO, expand=True),
                padding=15, expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]),
            )
        ],
    )
