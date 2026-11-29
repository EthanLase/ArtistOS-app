"""Exportar una tracklist a las carpetas de Serato: pregunta antes de tocar lo que había (ADR 0021)."""
import flet as ft
from modules import applog
from modules import i18n
from modules import serato
from modules.ui_helpers import confirm_dialog, snack

_log = applog.get_logger("serato_ui")

_MESSAGE_MS = 12000     # son varias frases: que dé tiempo a leerlas


def _disks(drives):
    return ", ".join(dict.fromkeys(d or i18n.t("serato.main_disk") for d in drives))


def _others_text(plan):
    return i18n.t("serato.others_text", name=plan.name, disks=_disks(d for d, _ in plan.others))


def export(page, theme, plan, notes=()):
    """Guarda el plan de `serato.plan_export`. «notes» son avisos que acompañan al resultado."""
    if not plan.parts:
        snack(page, i18n.t("serato.nothing_usable"))
        return
    if not plan.to_write or not (plan.to_replace or plan.others):
        _save(page, plan, notes)
        return
    question = []
    if plan.to_replace:
        question.append(i18n.t("serato.replace_text", name=plan.name,
                               disks=_disks(p.drive for p in plan.to_replace)))
    if plan.others:
        question.append(_others_text(plan))
    if plan.to_replace:
        title, ok_text = i18n.t("serato.replace_title"), i18n.t("serato.replace_ok")
    else:
        title, ok_text = i18n.t("serato.merge_title"), i18n.t("serato.export_ok")
    confirm_dialog(page, theme, title, "\n\n".join(question), lambda: _save(page, plan, notes), ok_text=ok_text)


def _save(page, plan, notes):
    lines = []
    if plan.to_write:
        try:
            backups = serato.write(plan)
        except OSError as ex:
            _log.warning("No se ha podido guardar la lista de Serato", exc_info=True)
            _show(page, [i18n.t("serato.failed", error=ex)])
            return
        lines.append(i18n.t("serato.saved", n=sum(len(p.paths) for p in plan.parts), name=plan.name,
                            disks=_disks(p.drive for p in plan.parts)))
        if backups:
            lines.append(i18n.t("serato.backup_saved"))
    else:
        lines.append(i18n.t("serato.unchanged", name=plan.name))
        if plan.others:
            lines.append(_others_text(plan))
    if len(plan.parts) + len(plan.others) > 1:
        lines.append(i18n.t("serato.multi_disk"))
    if plan.network:
        lines.append(i18n.t("serato.network_skipped", n=len(plan.network)))
    _show(page, lines + list(notes))


def _show(page, lines):
    page.open(ft.SnackBar(ft.Text("\n".join(lines)), duration=_MESSAGE_MS))
