"""
Operaciones de administración sobre los casos: edición de celdas,
eliminación a papelera, restauración y auditoría.

Todas las funciones reciben los WorksheetProxy que devuelve
conectar_sheet_casos(), así que trabajan sobre las mismas colecciones.
"""
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from pymongo.errors import DuplicateKeyError

logger = logging.getLogger(__name__)
_BOGOTA = ZoneInfo("America/Bogota")

COL_PAPELERA = "papelera_casos"
COL_AUDITORIA = "auditoria_admin"


def _ahora() -> str:
    return datetime.now(tz=_BOGOTA).strftime("%Y-%m-%d %H:%M:%S")


def _variantes(valor) -> list:
    """Un mismo ID puede estar guardado como número o como texto."""
    vals = [valor]
    s = str(valor).strip()
    if s not in vals:
        vals.append(s)
    if s.lstrip("-").isdigit() and int(s) not in vals:
        vals.append(int(s))
    return vals


def _filtro_valor_anterior(valor):
    """Filtro que coincide con el valor previo (los vacíos pueden no existir)."""
    if valor is None or (isinstance(valor, str) and valor == ""):
        return {"$in": ["", None]}
    return {"$in": _variantes(valor)}


# ── Auditoría ────────────────────────────────────────────────────────────────

def registrar_auditoria(db, accion: str, usuario: str, **datos) -> None:
    try:
        db[COL_AUDITORIA].insert_one({
            "fecha": _ahora(), "accion": accion, "usuario": usuario, **datos
        })
    except Exception:
        logger.exception("No se pudo registrar auditoría (%s)", accion)


def listar_auditoria(db, limite: int = 300) -> list:
    try:
        return list(db[COL_AUDITORIA].find({}, {"_id": 0}).sort("fecha", -1).limit(limite))
    except Exception:
        logger.exception("No se pudo leer la auditoría")
        return []


def listar_actividad_usuario(db, usuario: str, colecciones_casos: dict,
                             limite: int = 100) -> list | None:
    """Lo que ha hecho un usuario, de lo más reciente a lo más antiguo.
    Incluye las OT que registró antes de que existiera la auditoría.
    Retorna None si no se pudo consultar."""
    try:
        items = list(db[COL_AUDITORIA].find({"usuario": usuario}, {"_id": 0})
                     .sort("fecha", -1).limit(limite))
        ya = {(a.get("tipo"), a.get("id_registro")) for a in items if a.get("accion") == "registrar"}
        for tipo, nombre in colecciones_casos.items():
            for c in (db[nombre].find({"Usuario Analista": usuario},
                                      {"_id": 0, "ID_Caso": 1, "OT-TE": 1, "Timestamp": 1})
                      .sort("Timestamp", -1).limit(limite)):
                if (tipo, str(c.get("ID_Caso"))) not in ya:
                    items.append({"fecha": str(c.get("Timestamp", "")), "accion": "registrar",
                                  "tipo": tipo, "coleccion": nombre, "ot_te": c.get("OT-TE", ""),
                                  "id_registro": str(c.get("ID_Caso"))})
        items.sort(key=lambda a: str(a.get("fecha", "")), reverse=True)
        return items[:limite]
    except Exception:
        logger.exception("No se pudo leer la actividad del usuario")
        return None


# ── Edición ──────────────────────────────────────────────────────────────────

def aplicar_cambios(proxy, cambios: list, usuario: str, tipo: str,
                    proxies_hijos: list | None = None) -> dict:
    """
    Aplica una lista de cambios de celda sobre la colección del proxy.

    cambios: [{"id": <valor ID>, "campo": str, "antes": valor, "despues": valor,
               "ot_te": str}]
    Cada actualización solo se aplica si la celda sigue teniendo el valor
    "antes" (control de concurrencia: si otro admin la cambió mientras tanto,
    se reporta como conflicto en lugar de sobrescribirla).

    proxies_hijos: si se edita el OT-TE de un caso, se propaga a estos.
    Retorna {"ok": int, "aplicados": [cambios guardados], "conflictos": [..], "errores": [..]}.
    """
    col = proxy.coleccion
    db = col.database
    campo_id = proxy.campo_id
    resultado = {"ok": 0, "aplicados": [], "conflictos": [], "errores": []}

    for c in cambios:
        filtro = {campo_id: {"$in": _variantes(c["id"])},
                  c["campo"]: _filtro_valor_anterior(c["antes"])}
        try:
            r = col.update_one(filtro, {"$set": {c["campo"]: c["despues"]}})
        except DuplicateKeyError:
            resultado["errores"].append(
                f"{campo_id} {c['id']}: el valor '{c['despues']}' ya existe en otro registro ({c['campo']}).")
            continue
        except Exception as e:
            resultado["errores"].append(f"{campo_id} {c['id']} / {c['campo']}: {e}")
            continue

        if r.matched_count == 0:
            resultado["conflictos"].append(
                f"{campo_id} {c['id']} / {c['campo']}: otro usuario lo modificó o eliminó. Revise el valor actual y vuelva a guardar.")
            continue

        resultado["ok"] += 1
        resultado["aplicados"].append(c)
        registrar_auditoria(db, "editar", usuario, tipo=tipo, coleccion=col.name,
                            id_registro=str(c["id"]), ot_te=str(c.get("ot_te", "")),
                            campo=c["campo"], antes=str(c["antes"]), despues=str(c["despues"]))

        # Propagar cambio de OT-TE a los registros asociados del caso
        if c["campo"] == "OT-TE" and campo_id == "ID_Caso" and proxies_hijos:
            for hijo in proxies_hijos:
                try:
                    hijo.coleccion.update_many({"ID_Caso": {"$in": _variantes(c["id"])}},
                                               {"$set": {"OT-TE": c["despues"]}})
                except Exception as e:
                    resultado["errores"].append(f"No se pudo propagar OT-TE a {hijo.nombre}: {e}")
    return resultado


# ── Añadir registros a un caso existente ─────────────────────────────────────

def agregar_registro(proxy, valores: dict, usuario: str, tipo: str) -> tuple[bool, str]:
    """Inserta un registro nuevo (hecho, perfil, antecedente, ...) asociado a un
    caso existente. El ID se reserva con el contador, así nunca se repite."""
    try:
        nuevo_id = proxy.reservar_ids(1)
        fila = dict(valores)
        fila[proxy.campo_id] = nuevo_id
        proxy.append_row([fila.get(c, "") for c in proxy.cabeceras])
    except Exception as e:
        logger.exception("Error al añadir registro en %s", proxy.nombre)
        return False, f"No se pudo añadir el registro: {e}"

    registrar_auditoria(proxy.coleccion.database, "agregar", usuario, tipo=tipo,
                        coleccion=proxy.nombre, id_registro=str(nuevo_id),
                        ot_te=str(valores.get("OT-TE", "")),
                        detalle=f"Nuevo {proxy.campo_id} {nuevo_id}")
    return True, f"Registro {proxy.campo_id} {nuevo_id} añadido a {valores.get('OT-TE', '')}."


# ── Papelera ─────────────────────────────────────────────────────────────────

def mover_caso_a_papelera(proxy_casos, proxies_hijos: list, ot_te: str,
                          usuario: str, tipo: str, motivo: str) -> tuple[bool, str]:
    """
    Mueve el caso (y todos sus registros asociados) a la papelera.
    Primero guarda la copia completa y luego borra, de modo que nunca se
    pierde información aunque falle a mitad de camino.
    """
    col_casos = proxy_casos.coleccion
    db = col_casos.database
    caso = col_casos.find_one({"OT-TE": ot_te})
    if not caso:
        return False, f"No existe un caso con OT-TE '{ot_te}'."

    id_caso = caso.get("ID_Caso")
    filtro_hijos = {"ID_Caso": {"$in": _variantes(id_caso)}}

    # Fijar contadores antes de borrar: los IDs eliminados no se reutilizan
    for p in [proxy_casos, *proxies_hijos]:
        try:
            p.asegurar_contador()
        except Exception:
            logger.exception("No se pudo asegurar contador de %s", p.nombre)

    hijos = {p.nombre: list(p.coleccion.find(filtro_hijos)) for p in proxies_hijos}
    total_hijos = sum(len(v) for v in hijos.values())

    try:
        res = db[COL_PAPELERA].insert_one({
            "tipo": tipo, "ot_te": ot_te, "id_caso": id_caso,
            "eliminado_por": usuario, "eliminado_en": _ahora(), "motivo": motivo,
            "coleccion_casos": col_casos.name, "caso": caso, "hijos": hijos,
            "total_hijos": total_hijos,
        })
    except Exception as e:
        logger.exception("Error guardando en papelera")
        return False, f"No se pudo copiar a la papelera; no se eliminó nada. ({e})"

    try:
        for p in proxies_hijos:
            p.coleccion.delete_many(filtro_hijos)
        col_casos.delete_one({"_id": caso["_id"]})
    except Exception as e:
        logger.exception("Error eliminando caso %s", ot_te)
        return False, (f"El caso quedó copiado en la papelera (id {res.inserted_id}) "
                       f"pero falló el borrado: {e}. Reintente.")

    registrar_auditoria(db, "eliminar", usuario, tipo=tipo, coleccion=col_casos.name,
                        id_registro=str(id_caso), ot_te=ot_te, motivo=motivo,
                        detalle=f"{total_hijos} registros asociados movidos a papelera")
    return True, (f"Caso {ot_te} movido a la papelera junto con {total_hijos} registros "
                  f"asociados. El OT-TE quedó libre para volver a registrarse.")


def mover_registro_a_papelera(proxy, id_registro, proxies_dependientes: list,
                              coleccion_casos: str, usuario: str, tipo: str,
                              motivo: str) -> tuple[bool, str]:
    """
    Mueve UN registro (p. ej. un hecho de riesgo) a la papelera sin tocar el
    caso. Si el registro es un Perfil Actual, se llevan también sus Instancias
    Comunes y Otras Organizaciones (proxies_dependientes).
    """
    col = proxy.coleccion
    db = col.database
    campo_id = proxy.campo_id
    registro = col.find_one({campo_id: {"$in": _variantes(id_registro)}})
    if not registro:
        return False, f"No existe el registro {campo_id} {id_registro} (¿ya fue eliminado?)."

    try:
        proxy.asegurar_contador()  # el ID eliminado no se reutiliza
    except Exception:
        logger.exception("No se pudo asegurar contador de %s", proxy.nombre)

    hijos = {}
    if campo_id == "ID_Perfil_Actual":
        filtro_dep = {"ID_Perfil_Actual": {"$in": _variantes(id_registro)}}
        hijos = {p.nombre: list(p.coleccion.find(filtro_dep)) for p in proxies_dependientes}
    total_hijos = sum(len(v) for v in hijos.values())
    ot_te = str(registro.get("OT-TE", ""))

    try:
        db[COL_PAPELERA].insert_one({
            "clase": "registro", "tipo": tipo, "ot_te": ot_te,
            "id_caso": registro.get("ID_Caso"), "campo_id": campo_id,
            "id_registro": registro.get(campo_id), "coleccion": col.name,
            "coleccion_casos": coleccion_casos,
            "eliminado_por": usuario, "eliminado_en": _ahora(), "motivo": motivo,
            "registro": registro, "hijos": hijos, "total_hijos": total_hijos,
        })
    except Exception as e:
        logger.exception("Error guardando registro en papelera")
        return False, f"No se pudo copiar a la papelera; no se eliminó nada. ({e})"

    try:
        for p in proxies_dependientes if hijos else []:
            p.coleccion.delete_many({"ID_Perfil_Actual": {"$in": _variantes(id_registro)}})
        col.delete_one({"_id": registro["_id"]})
    except Exception as e:
        logger.exception("Error eliminando registro %s", id_registro)
        return False, f"El registro quedó copiado en la papelera pero falló el borrado: {e}. Reintente."

    registrar_auditoria(db, "eliminar registro", usuario, tipo=tipo, coleccion=col.name,
                        id_registro=str(id_registro), ot_te=ot_te, motivo=motivo,
                        detalle=(f"{total_hijos} registros dependientes movidos a papelera"
                                 if total_hijos else ""))
    extra = f" junto con {total_hijos} registros dependientes" if total_hijos else ""
    return True, f"{campo_id} {id_registro} de {ot_te} movido a la papelera{extra}."


def _restaurar_registro(db, doc, usuario: str) -> tuple[bool, str]:
    ot_te = doc.get("ot_te", "")
    etiqueta = f"{doc.get('campo_id')} {doc.get('id_registro')}"
    col_casos = db[doc["coleccion_casos"]]
    if not col_casos.find_one({"ID_Caso": {"$in": _variantes(doc.get("id_caso"))}}):
        return False, (f"El caso {ot_te} ya no está activo (puede estar en la papelera). "
                       f"Restaure primero el caso y luego este registro.")
    try:
        db[doc["coleccion"]].insert_one(doc["registro"])
        for nombre_col, registros in (doc.get("hijos") or {}).items():
            if registros:
                db[nombre_col].insert_many(registros, ordered=False)
    except Exception as e:
        logger.exception("Error restaurando %s", etiqueta)
        return False, f"Error al restaurar (la copia sigue en la papelera): {e}"

    db[COL_PAPELERA].delete_one({"_id": doc["_id"]})
    registrar_auditoria(db, "restaurar registro", usuario, tipo=doc.get("tipo"),
                        coleccion=doc["coleccion"], id_registro=str(doc.get("id_registro")),
                        ot_te=ot_te)
    return True, f"{etiqueta} restaurado en {ot_te}."


def listar_papelera(db, tipo: str) -> list:
    try:
        return list(db[COL_PAPELERA].find(
            {"tipo": tipo},
            {"caso": 0, "hijos": 0, "registro": 0}).sort("eliminado_en", -1))
    except Exception:
        logger.exception("No se pudo leer la papelera")
        return []


def restaurar_de_papelera(db, id_papelera, usuario: str) -> tuple[bool, str]:
    doc = db[COL_PAPELERA].find_one({"_id": id_papelera})
    if not doc:
        return False, "El elemento ya no está en la papelera."
    if doc.get("clase") == "registro":
        return _restaurar_registro(db, doc, usuario)
    col_casos = db[doc["coleccion_casos"]]
    ot_te = doc["ot_te"]
    if col_casos.find_one({"OT-TE": ot_te}):
        return False, (f"Ya existe un caso activo con OT-TE '{ot_te}'. Elimínelo o cambie "
                       f"su OT-TE antes de restaurar.")
    try:
        col_casos.insert_one(doc["caso"])
        for nombre_col, registros in (doc.get("hijos") or {}).items():
            if registros:
                db[nombre_col].insert_many(registros, ordered=False)
    except Exception as e:
        logger.exception("Error restaurando %s", ot_te)
        return False, f"Error al restaurar (la copia sigue en la papelera): {e}"

    db[COL_PAPELERA].delete_one({"_id": id_papelera})
    registrar_auditoria(db, "restaurar", usuario, tipo=doc.get("tipo"),
                        coleccion=doc["coleccion_casos"], id_registro=str(doc.get("id_caso")),
                        ot_te=ot_te)
    return True, f"Caso {ot_te} restaurado con todos sus registros."


def purgar_de_papelera(db, id_papelera, usuario: str) -> tuple[bool, str]:
    doc = db[COL_PAPELERA].find_one({"_id": id_papelera}, {"caso": 0, "hijos": 0, "registro": 0})
    if not doc:
        return False, "El elemento ya no está en la papelera."
    db[COL_PAPELERA].delete_one({"_id": id_papelera})
    es_registro = doc.get("clase") == "registro"
    registrar_auditoria(db, "purgar", usuario, tipo=doc.get("tipo"),
                        coleccion=doc.get("coleccion") if es_registro else doc.get("coleccion_casos"),
                        id_registro=str(doc.get("id_registro") if es_registro else doc.get("id_caso")),
                        ot_te=doc.get("ot_te"))
    if es_registro:
        return True, (f"{doc.get('campo_id')} {doc.get('id_registro')} de {doc.get('ot_te')} "
                      f"eliminado definitivamente.")
    return True, f"Caso {doc.get('ot_te')} eliminado definitivamente."
