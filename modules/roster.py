import unicodedata
import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    PAGE_PAD, btn, build_appbar, confirm_dialog, empty_state, field, form_dialog, is_compact, on_compact_change, radius,
    rows_panel, two_lines,
)


def _known(value):
    """Un dato que se dejó en blanco se guarda como «N/A»: para la pantalla es que no hay."""
    return "" if value == "N/A" else value or ""


def _plain(text):
    """Para buscar sin acentos ni mayúsculas."""
    text = unicodedata.normalize("NFD", str(text or "").casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def initials(name):
    return "".join(word[0] for word in str(name or "").split()[:2]).upper() or "?"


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
    search = field(theme, "Buscar por nombre o rol", prefix_icon=ft.Icons.SEARCH, on_change=lambda e: render_contacts())

    def contact_row(c, compact):
        phone, email = _known(c.get("phone")), _known(c.get("email"))

        def text(value, missing):
            return ft.Text(value or missing, size=14, width=180, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                           color=theme["text_primary"] if value else theme["text_secondary"])

        def action(icon, color, tooltip, on_click, shown=True):
            # Las que no aplican dejan su hueco, para que los iconos queden en columna
            if not shown:
                return ft.Container(width=0 if compact else 40)
            return ft.IconButton(icon, icon_size=20, width=40, height=40, icon_color=color, tooltip=tooltip,
                                 on_click=on_click)

        grey = theme["text_secondary"]
        return ft.Row([
            ft.Container(ft.Text(initials(c.get("name")), size=14, weight=ft.FontWeight.W_600, color=theme["accent"]),
                         width=40, height=40, alignment=ft.alignment.center, border_radius=radius(theme, 4),
                         bgcolor=ft.Colors.with_opacity(0.15, theme["accent"])),
            two_lines(theme, c.get("name") or "", c.get("role") or ""),
            *([] if compact else [text(phone, "Sin teléfono"), text(email, "Sin correo")]),
            ft.Row([
                action(ft.Icons.PHONE_OUTLINED, theme["accent"], "Llamar",
                       lambda e: page.launch_url(f"tel:{phone.replace(' ', '')}"), bool(phone)),
                action(ft.Icons.MAIL_OUTLINE, theme["accent"], "Enviar correo",
                       lambda e: page.launch_url(f"mailto:{email}"), bool(email)),
                action(ft.Icons.EDIT_OUTLINED, grey, "Editar", lambda e: contact_dialog(c)),
                action(ft.Icons.DELETE_OUTLINE, grey, "Eliminar", lambda e: delete_contact(c)),
            ], spacing=0, tight=True),
        ], spacing=12)

    def render_contacts():
        query, compact = _plain(search.value).split(), is_compact(page)
        found = sorted((c for c in data["contacts"]
                        if all(w in _plain(f"{c.get('name')} {c.get('role')}") for w in query)),
                       key=lambda c: _plain(c.get("name")))
        if found:
            total = f"{len(found)} contacto{'' if len(found) == 1 else 's'}"
            contacts_col.controls = [ft.Text(total, size=13, color=theme["text_secondary"]),
                                     rows_panel(theme, [contact_row(c, compact) for c in found])]
        else:
            contacts_col.controls = [empty_state(
                theme, ft.Icons.PEOPLE_OUTLINE, "Nadie coincide con la búsqueda." if data["contacts"]
                else "Agenda vacía. Pulsa «Nuevo contacto» para añadir el primero.")]
        if ready["v"]:
            contacts_col.update()

    def contact_dialog(contact=None):
        name_in = field(theme, "Nombre", value=contact.get("name", "") if contact else "",
                        autofocus=True)
        role_in = field(theme, "Rol (técnico, promotor, beatmaker…)", value=contact.get("role", "") if contact else "")
        phone_in = field(theme, "Teléfono", keyboard_type=ft.KeyboardType.PHONE,
                         value=(contact.get("phone", "") if contact else "").replace("N/A", ""))
        email_in = field(theme, "Correo electrónico", keyboard_type=ft.KeyboardType.EMAIL,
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

        form_dialog(page, theme, "Editar contacto" if contact else "Nuevo contacto",
                    [name_in, role_in, phone_in, email_in], "Guardar", ok)

    def delete_contact(contact):
        def do_delete():
            data["contacts"].remove(contact)
            unlink_contact(data, contact["id"])  # sin vínculos huérfanos en bolos ni proyectos
            ds.save_data()
            render_contacts()

        confirm_dialog(page, theme, "Eliminar contacto",
                       f"¿Eliminar a «{contact.get('name')}»? También se desvinculará de los bolos "
                       "y de los proyectos.", do_delete)

    render_contacts()
    ready["v"] = True
    on_compact_change(page, render_contacts)

    return ft.View(
        route="/roster",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "Roster", subtitle="Tus contactos del oficio",
                            actions=lambda: [btn(theme, "Nuevo contacto", ft.Icons.ADD, lambda _: contact_dialog())]),
        controls=[ft.Container(
            ft.Column([search, contacts_col], scroll=ft.ScrollMode.AUTO, expand=True, spacing=12),
            padding=ft.padding.symmetric(horizontal=PAGE_PAD, vertical=12), expand=True)],
    )
