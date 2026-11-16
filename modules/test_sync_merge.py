"""Pruebas de la fusión de datos entre dos dispositivos (ADR 0010, tarea 5).

Son datos simulados: dos «dispositivos» A (local) y B (remoto) que parten de lo mismo y cambian cosas por su
lado. Nunca se lee ni se escribe el artist_os_data.json real. Que pasen NO prueba la sincronización real:
falta el transporte (tarea 6) y la pantalla (tarea 7).
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402
from modules import sync_merge as sm  # noqa: E402

T1 = "2030-01-01T00:00:00Z"
T2 = "2030-01-02T00:00:00Z"
T3 = "2030-01-03T00:00:00Z"
NOW = "2031-06-01T00:00:00Z"


def start():
    """Datos de partida, ya sincronizados, con un poco de todo."""
    return {
        "schema_version": ds.SCHEMA_VERSION, "deleted": [],
        "projects": [{"id": "proj_a", "name": "Álbum", "status": "Activo",
                      "tracks": [{"id": "track_1", "title": "Intro", "lyrics": "uno"},
                                 {"id": "track_2", "title": "Outro", "lyrics": "dos"}],
                      "subfolders": [{"id": "fold_1", "name": "Demos",
                                      "tracks": [{"id": "track_3", "title": "Demo", "lyrics": "tres"}]}]}],
        "contacts": [{"id": "cont_1", "name": "Ana", "role": "Promotor"}],
        "events": [{"id": "evt_1", "title": "Bolo", "cache": 300.0}],
        "finances": [{"id": "fin_1", "event_id": "evt_1", "title": "Finanzas: Bolo", "income": 300.0,
                      "expenses": [{"id": "exp_1", "concept": "Gasolina", "amount": 20.0}]}],
    }


def track(data, tid):
    for p in data["projects"]:
        for t in p["tracks"] + [t for s in p["subfolders"] for t in s["tracks"]]:
            if t["id"] == tid:
                return t


def ids(data, kind):
    """ids de un tipo de registro, en el orden en que salen."""
    if kind == "track":
        return [t["id"] for p in data["projects"] for t in p["tracks"] + [t for s in p["subfolders"] for t in s["tracks"]]]
    if kind == "folder":
        return [s["id"] for p in data["projects"] for s in p["subfolders"]]
    return [r["id"] for r in data[kind]]


def actions(result):
    return sorted((c.id, c.action) for c in result.changes)


class MergeBase(unittest.TestCase):
    def setUp(self):
        self.real_now = ds._now
        ds._now = lambda: NOW
        self.addCleanup(setattr, ds, "_now", self.real_now)
        self.real_new_id = ds.new_id
        counter = iter(range(1, 1000))
        ds.new_id = lambda prefix: f"{prefix}_nuevo{next(counter)}"
        self.addCleanup(setattr, ds, "new_id", self.real_new_id)
        self.a = start()                        # local
        self.b = start()                        # remoto
        self.base = sm.merge(self.a, self.b).base   # lo que los dos recuerdan

    def merge(self, **kw):
        return sm.merge(self.a, self.b, self.base, **kw)


class SinConflictosTest(MergeBase):
    def test_dos_copias_iguales_no_cambian_nada(self):
        result = self.merge()
        self.assertEqual((result.changes, result.conflicts, result.notes), ([], [], []))
        self.assertTrue(result.ready)
        self.assertEqual(result.merged, self.a)
        self.assertEqual(set(result.base), {"proj_a", "track_1", "track_2", "fold_1", "track_3", "cont_1",
                                            "evt_1", "fin@evt_1", "exp_1"})

    def test_la_base_no_depende_de_las_fechas_ni_de_los_ids_de_expediente(self):
        self.a["projects"][0]["tracks"][0]["updated_at"] = T1
        self.b["finances"][0]["id"] = "fin_otro"
        self.assertEqual(self.merge().changes, [])

    def test_solo_cambio_el_local(self):
        track(self.a, "track_1")["lyrics"] = "desde A"
        result = self.merge()
        self.assertEqual(actions(result), [("track_1", "update_remote")])
        self.assertEqual(result.conflicts, [])
        self.assertEqual(track(result.merged, "track_1")["lyrics"], "desde A")

    def test_solo_cambio_el_remoto(self):
        track(self.b, "track_1")["lyrics"] = "desde B"
        result = self.merge()
        self.assertEqual(actions(result), [("track_1", "update_local")])
        self.assertEqual(track(result.merged, "track_1")["lyrics"], "desde B")

    def test_cambios_en_registros_distintos_se_juntan(self):
        track(self.a, "track_1")["lyrics"] = "desde A"
        self.b["contacts"][0]["phone"] = "600"
        self.b["events"][0]["cache"] = 500.0
        self.a["projects"][0]["name"] = "Álbum 2"
        result = self.merge()
        self.assertEqual(result.conflicts, [])
        self.assertEqual(actions(result), [("cont_1", "update_local"), ("evt_1", "update_local"),
                                           ("proj_a", "update_remote"), ("track_1", "update_remote")])
        merged = result.merged
        self.assertEqual(track(merged, "track_1")["lyrics"], "desde A")
        self.assertEqual(merged["contacts"][0]["phone"], "600")
        self.assertEqual(merged["events"][0]["cache"], 500.0)
        self.assertEqual(merged["projects"][0]["name"], "Álbum 2")

    def test_el_mismo_cambio_en_los_dos_lados_no_es_conflicto(self):
        track(self.a, "track_1")["lyrics"] = "igual"
        track(self.b, "track_1")["lyrics"] = "igual"
        result = self.merge()
        self.assertEqual((result.changes, result.conflicts), ([], []))

    def test_lo_nuevo_se_copia_al_otro_lado_y_la_base_lo_incluye(self):
        self.a["projects"][0]["tracks"].append({"id": "track_a", "title": "Nuevo A", "lyrics": "a"})
        self.b["contacts"].append({"id": "cont_b", "name": "Luis"})
        result = self.merge()
        self.assertEqual(actions(result), [("cont_b", "add_local"), ("track_a", "add_remote")])
        self.assertEqual(ids(result.merged, "track"), ["track_1", "track_2", "track_a", "track_3"])
        self.assertEqual(ids(result.merged, "contacts"), ["cont_1", "cont_b"])
        self.assertIn("track_a", result.base)
        self.assertIn("cont_b", result.base)

    def test_mover_un_tema_de_carpeta_cuenta_como_cambio_y_se_reubica(self):
        moved = self.b["projects"][0]["tracks"].pop(1)
        self.b["projects"][0]["subfolders"][0]["tracks"].append(moved)
        result = self.merge()
        self.assertEqual(actions(result), [("track_2", "update_local")])
        proj = result.merged["projects"][0]
        self.assertEqual([t["id"] for t in proj["tracks"]], ["track_1"])
        # El orden dentro de una lista no se sincroniza: sale según el orden en que se conocen los registros
        self.assertEqual([t["id"] for t in proj["subfolders"][0]["tracks"]], ["track_2", "track_3"])

    def test_carpeta_nueva_con_su_tema_en_el_otro_lado(self):
        self.b["projects"][0]["subfolders"].append(
            {"id": "fold_b", "name": "Remixes", "tracks": [{"id": "track_b", "title": "Remix", "lyrics": "r"}]})
        result = self.merge()
        self.assertEqual(actions(result), [("fold_b", "add_local"), ("track_b", "add_local")])
        self.assertEqual(ids(result.merged, "folder"), ["fold_1", "fold_b"])
        self.assertEqual(result.merged["projects"][0]["subfolders"][1]["tracks"][0]["id"], "track_b")

    def test_el_orden_es_primero_el_local_y_despues_lo_nuevo_del_remoto(self):
        self.b["projects"][0]["tracks"].insert(0, {"id": "track_b", "title": "B", "lyrics": ""})
        result = self.merge()
        self.assertEqual(ids(result.merged, "track")[:3], ["track_1", "track_2", "track_b"])

    def test_no_modifica_lo_que_recibe(self):
        track(self.a, "track_1")["lyrics"] = "desde A"
        self.b["projects"][0]["tracks"].pop(1)
        before = copy.deepcopy((self.a, self.b, self.base))
        result = self.merge()
        result.merged["projects"][0]["name"] = "tocado después"
        self.assertEqual((self.a, self.b, self.base), before)

    def test_converge_una_segunda_pasada_sobre_el_resultado_no_cambia_nada(self):
        track(self.a, "track_1")["lyrics"] = "desde A"
        self.b["contacts"].append({"id": "cont_b", "name": "Luis"})
        self.b["projects"][0]["tracks"].pop(1)
        first = self.merge()
        again = sm.merge(first.merged, copy.deepcopy(first.merged), first.base)
        self.assertEqual((again.changes, again.conflicts), ([], []))
        self.assertEqual(again.merged, first.merged)

    def test_claves_que_no_son_registros_se_conservan(self):
        self.a["clave_futura"] = {"x": 1}
        self.b["clave_futura"] = {"x": 2}
        self.b["otra_futura"] = [1]
        merged = self.merge().merged
        self.assertEqual(merged["clave_futura"], {"x": 1})   # en lo que no son registros manda el local
        self.assertEqual(merged["otra_futura"], [1])


class BorradosTest(MergeBase):
    def test_borrado_en_un_lado_sin_tocar_en_el_otro_se_borra_y_deja_marca(self):
        del self.b["projects"][0]["tracks"][0]
        result = self.merge()
        self.assertEqual(actions(result), [("track_1", "delete_local")])
        self.assertEqual(ids(result.merged, "track"), ["track_2", "track_3"])
        self.assertEqual(result.merged["deleted"], [{"id": "track_1", "kind": "track", "deleted_at": NOW}])
        self.assertNotIn("track_1", result.base)

    def test_borrado_en_el_local_se_borra_en_el_remoto(self):
        del self.a["contacts"][0]
        result = self.merge()
        self.assertEqual(actions(result), [("cont_1", "delete_remote")])
        self.assertEqual(result.merged["contacts"], [])

    def test_se_respeta_la_fecha_de_la_marca_de_borrado_del_lado_que_borro(self):
        del self.b["projects"][0]["tracks"][0]
        self.b["deleted"].append({"id": "track_1", "kind": "track", "deleted_at": T2})
        self.assertEqual(self.merge().merged["deleted"], [{"id": "track_1", "kind": "track", "deleted_at": T2}])

    def test_lo_borrado_no_reaparece_en_la_siguiente_sincronizacion(self):
        del self.a["projects"][0]["tracks"][0]
        first = self.merge()
        # Los dos adoptan el resultado y vuelven a sincronizar sin cambios
        again = sm.merge(first.merged, copy.deepcopy(first.merged), first.base)
        self.assertEqual((again.changes, again.conflicts), ([], []))
        self.assertNotIn("track_1", ids(again.merged, "track"))
        # Un tercer dispositivo con la copia vieja y la base de antes: sigue borrado
        old = sm.merge(first.merged, start(), self.base)
        self.assertEqual(actions(old), [("track_1", "delete_remote")])
        self.assertNotIn("track_1", ids(old.merged, "track"))

    def test_sin_base_una_marca_de_borrado_borra_lo_que_no_se_ha_tocado_despues(self):
        del self.a["projects"][0]["tracks"][0]
        self.a["deleted"].append({"id": "track_1", "kind": "track", "deleted_at": T2})
        self.b["projects"][0]["tracks"][0]["updated_at"] = T1
        result = sm.merge(self.a, self.b)           # estado de sincronización perdido
        self.assertEqual(actions(result), [("track_1", "delete_remote")])
        self.assertEqual(result.conflicts, [])

    def test_sin_base_una_marca_de_borrado_anterior_a_una_edicion_es_conflicto(self):
        del self.a["projects"][0]["tracks"][0]
        self.a["deleted"].append({"id": "track_1", "kind": "track", "deleted_at": T1})
        self.b["projects"][0]["tracks"][0]["updated_at"] = T2
        result = sm.merge(self.a, self.b)
        self.assertEqual([c.reason for c in result.conflicts], ["local_delete_remote_edit"])

    def test_un_album_borrado_arrastra_sus_carpetas_y_temas_sin_tocar(self):
        self.b["projects"].clear()
        result = self.merge()
        self.assertEqual(result.conflicts, [])
        self.assertEqual(result.merged["projects"], [])
        self.assertEqual({m["id"]: m["kind"] for m in result.merged["deleted"]}, {
            "proj_a": "project", "fold_1": "folder", "track_1": "track", "track_2": "track", "track_3": "track"})

    def test_un_bolo_borrado_se_lleva_su_expediente_y_sus_gastos(self):
        self.b["events"].clear()
        self.b["finances"].clear()
        result = self.merge()
        self.assertEqual((result.merged["events"], result.merged["finances"]), ([], []))
        self.assertEqual(result.conflicts, [])
        self.assertEqual({m["id"] for m in result.merged["deleted"]}, {"evt_1", "exp_1"})   # sin marca del expediente

    def test_tema_nuevo_en_un_album_que_el_otro_borro_recupera_el_album(self):
        self.a["projects"].clear()
        self.b["projects"][0]["tracks"].append({"id": "track_b", "title": "Nuevo B", "lyrics": "b"})
        result = self.merge()
        self.assertEqual(result.conflicts, [])
        proj = result.merged["projects"][0]
        self.assertEqual(proj["id"], "proj_a")
        self.assertEqual([t["id"] for t in proj["tracks"]], ["track_b"])      # lo demás sigue borrado
        self.assertEqual(proj["subfolders"], [])
        self.assertTrue(any("Álbum" in n for n in result.notes))
        self.assertNotIn("proj_a", [m["id"] for m in result.merged["deleted"]])
        self.assertIn("proj_a", result.base)

    def test_una_marca_de_un_registro_que_vuelve_a_existir_se_descarta(self):
        self.a["deleted"].append({"id": "track_1", "kind": "track", "deleted_at": T1})
        self.assertEqual(self.merge().merged["deleted"], [])

    def test_las_marcas_de_los_dos_lados_se_juntan_sin_repetirse(self):
        self.a["deleted"] = [{"id": "x_1", "kind": "track", "deleted_at": T1}]
        self.b["deleted"] = [{"id": "x_1", "kind": "track", "deleted_at": T2}, {"id": "x_2", "kind": "contact",
                                                                              "deleted_at": T2}]
        merged = self.merge().merged
        self.assertEqual(sorted(m["id"] for m in merged["deleted"]), ["x_1", "x_2"])


class ConflictosTest(MergeBase):
    def conflict_on_track(self):
        track(self.a, "track_1")["lyrics"] = "letra de A"
        track(self.b, "track_1")["lyrics"] = "letra de B"
        track(self.a, "track_1")["updated_at"] = T2
        track(self.b, "track_1")["updated_at"] = T3

    def test_el_mismo_tema_cambiado_en_los_dos_lados_es_conflicto_y_no_se_pisa(self):
        self.conflict_on_track()
        before = copy.deepcopy((self.a, self.b))
        result = self.merge()
        self.assertFalse(result.ready)
        self.assertIsNone(result.merged)
        self.assertIsNone(result.base)
        (conflict,) = result.conflicts
        self.assertEqual((conflict.id, conflict.kind, conflict.reason), ("track_1", "track", "edit_edit"))
        self.assertEqual(conflict.title, "Intro")
        self.assertEqual((conflict.local["lyrics"], conflict.remote["lyrics"]), ("letra de A", "letra de B"))
        self.assertEqual(conflict.newer, "remote")
        self.assertEqual(conflict.options, ("local", "remote", "both"))
        self.assertEqual((self.a, self.b), before)

    def test_los_conflictos_no_impiden_ver_el_resto_de_cambios(self):
        self.conflict_on_track()
        self.b["contacts"][0]["phone"] = "600"
        result = self.merge()
        self.assertEqual(actions(result), [("cont_1", "update_local")])

    def test_resolver_con_el_lado_local_o_remoto(self):
        self.conflict_on_track()
        local = self.merge(resolutions={"track_1": "local"})
        remote = self.merge(resolutions={"track_1": "remote"})
        self.assertEqual(track(local.merged, "track_1")["lyrics"], "letra de A")
        self.assertEqual(track(remote.merged, "track_1")["lyrics"], "letra de B")
        self.assertTrue(local.ready and remote.ready)
        self.assertEqual(len(ids(local.merged, "track")), 3)

    def test_resolver_con_las_dos_versiones_guarda_la_otra_como_tema_nuevo(self):
        self.conflict_on_track()
        result = self.merge(resolutions={"track_1": "both"})
        merged = result.merged
        self.assertEqual(ids(merged, "track"), ["track_1", "track_2", "track_nuevo1", "track_3"])
        self.assertEqual(track(merged, "track_1")["lyrics"], "letra de A")
        copy_ = track(merged, "track_nuevo1")
        self.assertEqual((copy_["lyrics"], copy_["title"], copy_["updated_at"]),
                         ("letra de B", "Intro (otra versión)", NOW))
        self.assertIn("track_nuevo1", result.base)
        again = sm.merge(merged, copy.deepcopy(merged), result.base)
        self.assertEqual((again.changes, again.conflicts), ([], []))

    def test_dos_versiones_en_una_carpeta_quedan_en_la_misma_carpeta(self):
        track(self.a, "track_3")["lyrics"] = "A"
        track(self.b, "track_3")["lyrics"] = "B"
        merged = self.merge(resolutions={"track_3": "both"}).merged
        self.assertEqual([t["id"] for t in merged["projects"][0]["subfolders"][0]["tracks"]],
                         ["track_3", "track_nuevo1"])

    def test_borrado_en_un_lado_y_editado_en_el_otro_es_conflicto(self):
        del self.a["projects"][0]["tracks"][0]               # A borra
        track(self.b, "track_1")["lyrics"] = "editada en B"   # B edita
        (conflict,) = self.merge().conflicts
        self.assertEqual(conflict.reason, "local_delete_remote_edit")
        self.assertEqual((conflict.local, conflict.options), (None, ("local", "remote")))
        self.assertEqual(conflict.remote["lyrics"], "editada en B")

    def test_resolver_un_borrado_contra_una_edicion(self):
        del self.a["projects"][0]["tracks"][0]
        track(self.b, "track_1")["lyrics"] = "editada en B"
        keep = self.merge(resolutions={"track_1": "remote"})
        drop = self.merge(resolutions={"track_1": "local"})
        self.assertEqual(track(keep.merged, "track_1")["lyrics"], "editada en B")
        self.assertNotIn("track_1", ids(drop.merged, "track"))
        self.assertEqual([m["id"] for m in drop.merged["deleted"]], ["track_1"])
        self.assertEqual(keep.merged["deleted"], [])

    def test_editado_en_el_local_y_borrado_en_el_remoto(self):
        track(self.a, "track_2")["lyrics"] = "editada en A"
        del self.b["projects"][0]["tracks"][1]
        (conflict,) = self.merge().conflicts
        self.assertEqual(conflict.reason, "local_edit_remote_delete")
        self.assertIsNone(conflict.remote)
        kept = self.merge(resolutions={"track_2": "local"})
        self.assertEqual(track(kept.merged, "track_2")["lyrics"], "editada en A")

    def test_las_pistas_de_cual_es_mas_reciente(self):
        self.conflict_on_track()
        track(self.a, "track_1")["updated_at"] = T3
        track(self.b, "track_1")["updated_at"] = T2
        self.assertEqual(self.merge().conflicts[0].newer, "local")
        del track(self.b, "track_1")["updated_at"]
        del track(self.a, "track_1")["updated_at"]
        self.assertIsNone(self.merge().conflicts[0].newer)

    def test_resoluciones_no_validas(self):
        self.conflict_on_track()
        self.b["contacts"][0]["name"] = "Ana B"
        self.a["contacts"][0]["name"] = "Ana A"
        with self.assertRaises(ValueError):
            self.merge(resolutions={"track_1": "ninguno"})
        with self.assertRaises(ValueError):
            self.merge(resolutions={"cont_1": "both"})          # «las dos» solo vale para temas
        with self.assertRaises(ValueError):
            self.merge(resolutions={"no_existe": "local"})

    def test_un_conflicto_sin_resolver_deja_el_resultado_sin_listo_aunque_haya_otros_resueltos(self):
        self.conflict_on_track()
        self.a["contacts"][0]["name"] = "Ana A"
        self.b["contacts"][0]["name"] = "Ana B"
        result = self.merge(resolutions={"cont_1": "remote"})
        self.assertFalse(result.ready)
        self.assertEqual(sorted(c.id for c in result.conflicts), ["cont_1", "track_1"])

    def test_sin_base_lo_que_esta_en_los_dos_lados_con_contenido_distinto_es_conflicto(self):
        track(self.a, "track_1")["lyrics"] = "desde A"
        result = sm.merge(self.a, self.b)
        self.assertEqual([(c.id, c.reason) for c in result.conflicts], [("track_1", "edit_edit")])

    def test_sin_base_lo_igual_no_es_conflicto_y_se_obtiene_la_base(self):
        result = sm.merge(self.a, self.b)
        self.assertEqual(result.conflicts, [])
        self.assertEqual(result.base, self.base)


class PrimeraSincronizacionTest(MergeBase):
    def empty(self):
        return {"schema_version": ds.SCHEMA_VERSION, "deleted": [], "projects": [], "contacts": [], "events": [],
                "finances": []}

    def test_el_remoto_vacio_recibe_todo(self):
        result = sm.merge(self.a, self.empty())
        self.assertEqual(result.conflicts, [])
        self.assertTrue(all(c.action == "add_remote" for c in result.changes))
        self.assertEqual(len(result.changes), 9)
        self.assertEqual(result.merged, self.a)

    def test_el_local_vacio_recibe_todo(self):
        result = sm.merge(self.empty(), self.b)
        self.assertTrue(all(c.action == "add_local" for c in result.changes))
        self.assertEqual(result.merged, self.b)

    def test_los_dos_vacios(self):
        result = sm.merge(self.empty(), self.empty())
        self.assertEqual((result.changes, result.conflicts, result.base), ([], [], {}))
        self.assertTrue(result.ready)

    def test_cada_lado_con_lo_suyo_se_junta_sin_perder_nada(self):
        self.b["projects"][0]["id"] = "proj_b"
        for t in (self.b["projects"][0]["tracks"] + self.b["projects"][0]["subfolders"][0]["tracks"]):
            t["id"] += "_b"
        self.b["projects"][0]["subfolders"][0]["id"] = "fold_b"
        result = sm.merge(self.a, self.b)
        self.assertEqual(result.conflicts, [])
        self.assertEqual([p["id"] for p in result.merged["projects"]], ["proj_a", "proj_b"])


class VersionTest(MergeBase):
    def test_versiones_distintas_se_rechazan(self):
        for bad in (ds.SCHEMA_VERSION + 1, ds.SCHEMA_VERSION - 1, None, "2", True):
            for side in ("a", "b"):
                with self.subTest(bad=bad, side=side):
                    a, b = start(), start()
                    (a if side == "a" else b)["schema_version"] = bad
                    with self.assertRaises(ValueError):
                        sm.merge(a, b)
        with self.assertRaises(ValueError):
            sm.merge(start(), {})
        with self.assertRaises(ValueError):
            sm.merge(None, start())


class FinanzasTest(MergeBase):
    def test_dos_expedientes_del_mismo_bolo_se_funden_en_uno_con_todos_los_gastos(self):
        # Cada dispositivo creó el suyo, con id distinto, antes de sincronizar
        self.a["finances"] = [{"id": "fin_a", "event_id": "evt_1", "title": "Finanzas: Bolo", "income": 300.0,
                               "expenses": [{"id": "exp_a", "concept": "Gasolina", "amount": 20.0}]}]
        self.b["finances"] = [{"id": "fin_b", "event_id": "evt_1", "title": "Finanzas: Bolo", "income": 250.0,
                               "expenses": [{"id": "exp_b", "concept": "Comida", "amount": 15.0}]}]
        result = sm.merge(self.a, self.b)
        self.assertEqual(result.conflicts, [])
        (fin,) = result.merged["finances"]
        self.assertEqual((fin["id"], fin["event_id"]), ("fin_a", "evt_1"))
        self.assertEqual([x["id"] for x in fin["expenses"]], ["exp_a", "exp_b"])
        self.assertIn("fin@evt_1", result.base)

    def test_el_ingreso_y_el_titulo_del_expediente_no_provocan_conflictos(self):
        self.b["finances"][0]["income"] = 999.0
        self.b["finances"][0]["title"] = "Otro título"
        self.assertEqual(self.merge().changes, [])

    def test_un_gasto_nuevo_en_un_lado_y_otro_editado_en_el_otro(self):
        self.a["finances"][0]["expenses"].append({"id": "exp_a", "concept": "Peaje", "amount": 5.0})
        self.b["finances"][0]["expenses"][0]["amount"] = 25.0
        result = self.merge()
        self.assertEqual(result.conflicts, [])
        self.assertEqual([(x["id"], x["amount"]) for x in result.merged["finances"][0]["expenses"]],
                         [("exp_1", 25.0), ("exp_a", 5.0)])

    def test_el_mismo_gasto_editado_en_los_dos_lados_es_conflicto(self):
        self.a["finances"][0]["expenses"][0]["amount"] = 30.0
        self.b["finances"][0]["expenses"][0]["amount"] = 40.0
        (conflict,) = self.merge().conflicts
        self.assertEqual((conflict.kind, conflict.title, conflict.options), ("expense", "Gasolina", ("local", "remote")))

    def test_un_gasto_que_se_queda_recupera_su_expediente(self):
        self.a["finances"].clear()                        # A borra el expediente (y el bolo)
        self.a["events"].clear()
        self.b["finances"][0]["expenses"].append({"id": "exp_b", "concept": "Nuevo", "amount": 1.0})
        result = self.merge()
        self.assertEqual(result.conflicts, [])
        (fin,) = result.merged["finances"]
        self.assertEqual([x["id"] for x in fin["expenses"]], ["exp_b"])
        self.assertTrue(result.notes)


class ConDataStoreTest(unittest.TestCase):
    """Con datos de verdad: dos instalaciones que cargan su JSON con data_store y se sincronizan."""

    def setUp(self):
        self._saved = (ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR)
        self.dir = tempfile.mkdtemp(dir=TMP)
        ds.BASE_DIR = self.dir
        ds.DATA_FILE = os.path.join(self.dir, "artist_os_data.json")
        ds.BUNDLED_FILE = ds.DATA_FILE
        ds.MUSIC_DIR = os.path.join(self.dir, "Proyectos")
        ds._cache = None
        self.addCleanup(self.restore)

    def restore(self):
        ds.BASE_DIR, ds.DATA_FILE, ds.BUNDLED_FILE, ds.MUSIC_DIR = self._saved
        ds._cache = None

    def load(self, content):
        ds._cache = None
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(content, f)
        ds.get_data()

    def test_dos_instalaciones_con_el_mismo_bolo_y_sin_expediente_se_funden_en_uno(self):
        event = {"id": "evt_1", "title": "Bolo", "date": "2030-02-02", "cache": 300}
        project = {"id": "proj_a", "name": "Álbum", "tracks": [{"id": "track_1", "title": "Intro", "lyrics": "x"}]}
        self.load({"schema_version": ds.SCHEMA_VERSION, "events": [event], "projects": [project]})
        pc = ds.shared_data()
        self.load({"schema_version": ds.SCHEMA_VERSION, "events": [event], "projects": [project]})
        phone = ds.shared_data()
        self.assertNotEqual(pc["finances"][0]["id"], phone["finances"][0]["id"])   # los crea cada una
        result = sm.merge(pc, phone)
        self.assertEqual((result.conflicts, result.changes), ([], []))
        self.assertEqual(len(result.merged["finances"]), 1)

    def test_el_resultado_se_puede_aplicar_y_la_siguiente_sincronizacion_no_ve_cambios(self):
        project = {"id": "proj_a", "name": "Álbum", "tracks": [{"id": "track_1", "title": "Intro", "lyrics": "x"}],
                   "subfolders": [{"name": "Demos", "tracks": []}]}
        self.load({"schema_version": ds.SCHEMA_VERSION, "projects": [project],
                   "contacts": [{"id": "cont_1", "name": "Ana"}], "theme_mode": "Vintage"})
        pc = ds.shared_data()
        self.load({"schema_version": ds.SCHEMA_VERSION, "projects": [], "theme_mode": "Oscuro",
                   "contacts": [{"id": "cont_2", "name": "Luis"}]})
        phone = ds.shared_data()
        result = sm.merge(pc, phone)
        self.assertEqual(result.conflicts, [])
        ds.apply_shared(result.merged)                       # el móvil adopta el resultado
        ds.save_data()
        self.assertEqual(ds.get_data()["theme_mode"], "Oscuro")              # lo suyo no se toca
        self.assertEqual(ids(ds.get_data(), "contacts"), ["cont_1", "cont_2"])
        after = sm.merge(result.merged, ds.shared_data(), result.base)       # móvil frente a PC, ya sincronizados
        self.assertEqual((after.changes, after.conflicts), ([], []))
        self.assertEqual(after.merged, result.merged)

    def test_editar_en_el_movil_despues_de_sincronizar_es_un_cambio_solo_del_movil(self):
        self.load({"schema_version": ds.SCHEMA_VERSION,
                   "projects": [{"id": "proj_a", "name": "Álbum",
                                 "tracks": [{"id": "track_1", "title": "Intro", "lyrics": "x"}]}]})
        pc = ds.shared_data()
        first = sm.merge(pc, ds.shared_data())
        ds.get_data()["projects"][0]["tracks"][0]["lyrics"] = "escrita en el móvil"
        ds.save_data()
        again = sm.merge(pc, ds.shared_data(), first.base)
        self.assertEqual(actions(again), [("track_1", "update_local")])       # «local» = quien se aplica: el PC aquí
        self.assertEqual(again.conflicts, [])


if __name__ == "__main__":
    unittest.main()
