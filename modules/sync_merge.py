"""Comparar y fusionar los datos de dos dispositivos (ADR 0010, tarea 5). Lógica pura: sin red, sin interfaz, sin disco.

Trabaja con lo que devuelve `data_store.shared_data()` en cada lado y con la **base**: el estado en que
los dos quedaron la última vez que sincronizaron, como `{clave: huella}` (la que devuelve `MergeResult.base`).
Con la base se sabe qué lado ha cambiado cada registro desde entonces, sin depender de que los relojes de
los dos dispositivos estén de acuerdo; `updated_at` solo sirve para orientar al usuario.

Para cada registro (proyecto, carpeta, tema, bolo, expediente, gasto, contacto):

- igual en los dos lados: nada;
- cambiado solo en un lado: se copia al otro;
- solo en un lado: si la base (o una marca de borrado) dice que el otro lado lo borró, se borra aquí si no se
  ha tocado desde entonces; si se ha tocado, es un conflicto; si no, es nuevo y se copia;
- cambiado en los dos lados de forma distinta, o borrado en uno y editado en el otro: **conflicto**. Nada se
  pisa: el resultado no está listo hasta que el usuario elige (`resolutions`).

Los expedientes de finanzas se emparejan por el bolo (`event_id`), no por su id: cada dispositivo crea el suyo
con un id al azar. Sin base (primera sincronización o estado perdido), lo que está en los dos lados con
contenido distinto es siempre un conflicto.

Lo que sigue lo hace quien use esto (tarea 6): guardar la base **solo cuando los dos lados hayan aplicado el
resultado**; si una app guarda la base nueva y la otra no, hay que tratarlo como «sin base».
"""
import copy
import hashlib
import json
from dataclasses import dataclass, field

from modules import data_store as ds

# Claves de primer nivel que son listas de registros (o la lista de borrados): el resto se conserva tal cual.
_RECORD_KEYS = ("projects", "events", "contacts", "finances", "deleted")
# Lo que no cuenta como contenido propio de un registro al compararlo
_NEVER_COMPARED = ("id", "updated_at")
# Un expediente solo tiene de propio el bolo al que pertenece: título e ingreso son copias de datos del bolo
# que pueden quedarse viejas y distintas en cada dispositivo sin que nadie las haya editado.
_FINANCE_DERIVED = ("title", "income")


@dataclass
class Change:
    """Algo que la fusión hace sin preguntar. `action`: add_local | add_remote | update_local | update_remote |
    delete_local | delete_remote («local» y «remote» son el dispositivo donde se aplica)."""
    id: str
    kind: str
    title: str
    action: str


@dataclass
class Conflict:
    """Un registro que no se puede decidir solo. `reason`: edit_edit | local_edit_remote_delete |
    local_delete_remote_edit. `local` y `remote` son el registro en cada lado (None si lo borró)."""
    id: str
    kind: str
    title: str
    reason: str
    local: dict | None
    remote: dict | None
    newer: str | None            # «local», «remote» o None, según `updated_at`; solo es una pista
    options: tuple


@dataclass
class MergeResult:
    changes: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    merged: dict | None = None   # datos resultantes, listos para ds.apply_shared; None si falta resolver conflictos
    base: dict | None = None     # la base nueva; None si falta resolver conflictos

    @property
    def ready(self):
        return self.merged is not None


@dataclass
class _Rec:
    key: str
    kind: str
    parent: tuple                # claves del contenedor: () arriba del todo; (proyecto, carpeta o "") en un tema
    own: dict                    # el registro sin sus hijos
    hash: str


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _hash(kind, parent, own):
    skip = _NEVER_COMPARED + (_FINANCE_DERIVED if kind == "finance" else ())
    content = {k: v for k, v in own.items() if k not in skip}
    text = json.dumps([kind, list(parent), content], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _index(data):
    """{clave: _Rec} de todo lo que se sincroniza, en el orden en que aparece. Mismos tipos que data_store."""
    recs = {}

    def add(key, kind, parent, rec, children):
        if not key:
            return
        own = {k: copy.deepcopy(v) for k, v in rec.items() if k not in children}
        recs[key] = _Rec(key, kind, parent, own, _hash(kind, parent, own))

    for rec in _dicts(data.get("contacts")):
        add(rec.get("id"), "contact", (), rec, ())
    for rec in _dicts(data.get("events")):
        add(rec.get("id"), "event", (), rec, ())
    for fin in _dicts(data.get("finances")):
        if not fin.get("event_id"):
            continue
        fkey = f"fin@{fin['event_id']}"
        add(fkey, "finance", (), fin, ("expenses",))
        for exp in _dicts(fin.get("expenses")):
            add(exp.get("id"), "expense", (fkey,), exp, ())
    for proj in _dicts(data.get("projects")):
        pid = proj.get("id")
        add(pid, "project", (), proj, ("tracks", "subfolders"))
        for trk in _dicts(proj.get("tracks")):
            add(trk.get("id"), "track", (pid, ""), trk, ())
        for sub in _dicts(proj.get("subfolders")):
            add(sub.get("id"), "folder", (pid,), sub, ("tracks",))
            for trk in _dicts(sub.get("tracks")):
                add(trk.get("id"), "track", (pid, sub.get("id")), trk, ())
    return recs


def _title(rec):
    own = rec.own
    return str(own.get("title") or own.get("name") or own.get("concept") or own.get("id") or rec.key)


def _tombstones(data):
    """{id: deleted_at} de las marcas de borrado de un lado."""
    return {t["id"]: t.get("deleted_at") or "" for t in _dicts(data.get("deleted")) if t.get("id")}


def _check_versions(local, remote):
    for name, data in (("local", local), ("remoto", remote)):
        version = data.get("schema_version") if isinstance(data, dict) else None
        if isinstance(version, bool) or version != ds.SCHEMA_VERSION:
            raise ValueError(f"Los datos {name} son de la versión {version!r} y esta app usa la "
                             f"{ds.SCHEMA_VERSION}: actualiza la app que tenga la versión más antigua")


def _gone_state(present, base_hash, tombstone_at):
    """Qué pasa con un registro que está en un lado y falta en el otro: «new», «deleted» o «conflict»."""
    if base_hash is not None:                       # los dos lo tenían: el otro lo ha borrado
        return "deleted" if present.hash == base_hash else "conflict"
    if tombstone_at is not None:                    # sin base, pero el otro lado dejó marca de borrado
        return "conflict" if (present.own.get("updated_at") or "") > tombstone_at else "deleted"
    return "new"


def _parent_keys(rec):
    """Claves de los contenedores que necesita un registro (un tema en una carpeta necesita álbum y carpeta)."""
    return [k for k in rec.parent if k]


def merge(local, remote, base=None, resolutions=None):
    """Compara `local` y `remote` (datos de ds.shared_data) y devuelve un MergeResult. No modifica nada.

    `base`: la base de la última sincronización (None si no la hay).
    `resolutions`: {id del registro en conflicto: «local» | «remote» | «both»}. «local» y «remote» adoptan el
    estado de ese lado (si allí estaba borrado, se borra); «both» solo vale para dos versiones de un tema y
    guarda también la otra como un tema nuevo. Lanza ValueError si las versiones de datos no coinciden o
    una resolución no es válida.
    """
    _check_versions(local, remote)
    base = base or {}
    resolutions = resolutions or {}
    L, R = _index(local), _index(remote)
    tomb_l, tomb_r = _tombstones(local), _tombstones(remote)
    keys = list(L) + [k for k in R if k not in L]
    order = {k: i for i, k in enumerate(keys)}
    now = ds._now()

    result = MergeResult()
    chosen, deleted, copies = {}, {}, []
    unresolved = False

    def take(rec, action):
        chosen[rec.key] = rec
        if action:
            result.changes.append(Change(rec.key, rec.kind, _title(rec), action))

    for key in keys:
        l, r, b = L.get(key), R.get(key), base.get(key)
        sample = l or r
        reason = None
        if l and r:
            if l.hash == r.hash:
                chosen[key] = l
                continue
            changed_l, changed_r = (b is not None and l.hash != b), (b is not None and r.hash != b)
            if changed_l and not changed_r:
                take(l, "update_remote")
                continue
            if changed_r and not changed_l:
                take(r, "update_local")
                continue
            reason = "edit_edit"
        elif l:
            state = _gone_state(l, b, tomb_r.get(key))
            if state == "new":
                take(l, "add_remote")
                continue
            if state == "deleted":
                deleted[key] = (l.kind, tomb_r.get(key))
                result.changes.append(Change(key, l.kind, _title(l), "delete_local"))
                continue
            reason = "local_edit_remote_delete"
        else:
            state = _gone_state(r, b, tomb_l.get(key))
            if state == "new":
                take(r, "add_local")
                continue
            if state == "deleted":
                deleted[key] = (r.kind, tomb_l.get(key))
                result.changes.append(Change(key, r.kind, _title(r), "delete_remote"))
                continue
            reason = "local_delete_remote_edit"

        # ---- conflicto
        up_l = (l.own.get("updated_at") or "") if l else ""
        up_r = (r.own.get("updated_at") or "") if r else ""
        newer = "local" if up_l > up_r else "remote" if up_r > up_l else None
        both_ok = reason == "edit_edit" and sample.kind == "track"
        options = ("local", "remote") + (("both",) if both_ok else ())
        result.conflicts.append(Conflict(key, sample.kind, _title(sample), reason,
                                         copy.deepcopy(l.own) if l else None, copy.deepcopy(r.own) if r else None,
                                         newer, options))
        choice = resolutions.get(key)
        if choice is None:
            unresolved = True
            continue
        if choice not in options:
            raise ValueError(f"La resolución {choice!r} no es válida para «{_title(sample)}»")
        if choice == "both":
            chosen[key] = l
            copies.append(r)
        else:
            side = l if choice == "local" else r
            if side:
                chosen[key] = side
            else:
                deleted[key] = (sample.kind, now)

    unknown = [k for k in resolutions if k not in {c.id for c in result.conflicts}]
    if unknown:
        raise ValueError(f"No hay ningún conflicto con el id {unknown[0]!r}")
    if unresolved:
        return result

    # Segunda versión de un tema que cambió en los dos lados: se guarda como tema nuevo
    for rec in copies:
        own = copy.deepcopy(rec.own)
        own["id"] = ds.new_id("track")
        own["title"] = f"{own.get('title') or 'Tema'} (otra versión)"
        own["updated_at"] = now
        copy_rec = _Rec(own["id"], "track", rec.parent, own, _hash("track", rec.parent, own))
        order[copy_rec.key] = len(order)
        chosen[copy_rec.key] = copy_rec

    _restore_containers(chosen, deleted, L, R, result.notes)

    result.merged = _assemble(local, remote, chosen, deleted, order, now)
    result.base = {key: rec.hash for key, rec in chosen.items()}
    return result


def _restore_containers(chosen, deleted, L, R, notes):
    """Un registro que se queda necesita su contenedor: si la fusión lo había borrado, se recupera.

    Pasa, por ejemplo, con un tema nuevo dentro de un álbum que el otro dispositivo había borrado.
    Es preferible recuperar el álbum a perder el tema.
    """
    pending = list(chosen.values())
    while pending:
        rec = pending.pop()
        for pkey in _parent_keys(rec):
            if pkey in chosen:
                continue
            source = L.get(pkey) or R.get(pkey)
            if source is None:                      # el contenedor no existe en ningún lado: datos dañados
                chosen.pop(rec.key, None)
                notes.append(f"«{_title(rec)}» se ha descartado: no está su contenedor")
                break
            chosen[pkey] = source
            deleted.pop(pkey, None)
            notes.append(f"Se recupera «{_title(source)}» porque tiene contenido que se conserva")
            pending.append(source)


def _assemble(local, remote, chosen, deleted, order, now):
    """Reconstruye los datos a partir de los registros elegidos."""
    merged = {}
    for source in (remote, local):                  # el lado local manda en lo que no son registros
        for key, value in source.items():
            merged[key] = copy.deepcopy(value)

    by_parent = {}
    for rec in sorted(chosen.values(), key=lambda r: order[r.key]):
        by_parent.setdefault((rec.kind, rec.parent), []).append(rec)

    def kids(kind, *parent):
        return [copy.deepcopy(r.own) for r in by_parent.get((kind, tuple(parent)), [])]

    def top(kind):
        return [r for r in by_parent.get((kind, ()), [])]

    merged["contacts"] = [copy.deepcopy(r.own) for r in top("contact")]
    merged["events"] = [copy.deepcopy(r.own) for r in top("event")]
    finances = []
    for rec in top("finance"):
        fin = copy.deepcopy(rec.own)
        fin["expenses"] = kids("expense", rec.key)
        finances.append(fin)
    merged["finances"] = finances
    projects = []
    for rec in top("project"):
        pid = rec.own.get("id")
        proj = copy.deepcopy(rec.own)
        proj["tracks"] = kids("track", pid, "")
        folders = []
        for frec in by_parent.get(("folder", (pid,)), []):
            folder = copy.deepcopy(frec.own)
            folder["tracks"] = kids("track", pid, frec.own.get("id"))
            folders.append(folder)
        proj["subfolders"] = folders
        projects.append(proj)
    merged["projects"] = projects

    # Marcas de borrado: las de los dos lados más las de ahora, sin las de lo que sigue existiendo
    marks = {}
    for source in (local, remote):
        for mark in _dicts(source.get("deleted")):
            if mark.get("id") and mark["id"] not in marks:
                marks[mark["id"]] = copy.deepcopy(mark)
    for key, (kind, at) in deleted.items():
        if kind != "finance":                       # su clave no es un id real y siempre va con su bolo
            marks.setdefault(key, {"id": key, "kind": kind, "deleted_at": at or now})
    alive = {key for key in chosen} | {r.own.get("id") for r in chosen.values()}
    merged["deleted"] = [m for m in marks.values() if m["id"] not in alive]
    return merged
