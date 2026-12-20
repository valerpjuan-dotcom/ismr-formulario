"""
Herramientas de administración dentro de "📊 Ver Datos":
  - Tablas editables con confirmación (y listas desplegables en campos de catálogo)
  - Eliminación de casos protegida por clave maestra + OT-TE  → papelera
  - Papelera (restaurar / eliminar definitivamente) e historial de auditoría
"""
import hmac
import re
import time

import pandas as pd
import streamlit as st

from data.diccionarios import (
    _ESTRUCTURAS, _ROLES, _LUGAR_ACREDITACION, _INSTITUCIONES,
    _MUNICIPIOS, _TIPOS_POBLACION, _GENEROS, _ORIENTACIONES_SEXUALES,
    _JEFATURA_HOGAR, _SI_NO_REPORTA, _SI_NO, _DISCAPACIDAD, _ETNIA, _CUIDADOR,
    _PA_NIVEL_EDUCATIVO, _PA_FUENTE_INGRESOS, _PA_ESTADO_PROYECTO_ARN, _PA_ACTIVIDAD_ECONOMICA,
    _PA_INSTANCIAS_PARTIDO, _PA_ROLES_PARTIDO, _PA_CONSEJERIA_NACIONAL, _PA_TIPO_ORG,
    _PA_AMBITO_ORG, _PA_ESCALA_ORG, _PA_CARGO_ELECCION, _TIPOS_RUTA_ANTECEDENTE,
    _TIPOS_HECHO, _TIPOS_ACTOR_GENERADOR, _MEDIOS_HECHO, _VICTIMAS_SITUACION_HECHO,
    _TIPOS_AMENAZA, _DESP_MOTIVOS, _DESP_FRECUENCIAS, _DESP_TIPOS_VIA, _DESP_DEPARTAMENTOS,
    _FUENTES_VERIFICACION, _VER_OPCIONES, _IMPACTO_SI_NR,
)
from data.mongo.admin_repo import (
    aplicar_cambios, mover_caso_a_papelera, listar_papelera,
    restaurar_de_papelera, purgar_de_papelera, listar_auditoria, agregar_registro,
    mover_registro_a_papelera,
)
from data.mongo.casos_repo import WorksheetProxy, _CABECERAS_CASOS
from configuration.settings import TAB_NOMBRES

# ── Catálogos para las casillas especiales ───────────────────────────────────

_DEPARTAMENTOS = list(_MUNICIPIOS.keys())
_TODOS_MUNICIPIOS = sorted({m for lst in _MUNICIPIOS.values() for m in lst})
_NIVELES_RIESGO = ["ORDINARIO", "EXTRAORDINARIO", "EXTRAORDINARIO DE GÉNERO", "EXTREMO"]
_SI_NO_SIMPLE = ["SI", "NO"]
_SI_NO_TILDE = ["Sí", "No"]

_CATALOGOS = {
    # Casos
    "Tipo de Estudio": ["Orden de Trabajo", "Trámite de Emergencia"],
    "Tipo de Evaluacion": ["EVALUACIÓN POR PRIMERA VEZ", "REEVALUACIÓN POR HECHOS SOBREVINIENTES",
                           "REEVALUACIÓN POR TEMPORALIDAD"],
    "Tipo de Colectivo": ["Familiar", "Gremial (Asociaciones, Cooperativas, etc.)",
                          "ETCR, NAR, ETC.", "Estructura de partido"],
    "Tipo de Estructura": ["Comuna", "Local", "Municipal", "Metropolitana", "Departamental", "Nacional"],
    "Estructura Adscrita": ["Municipal", "Local", "Metropolitana", "Departamental"],
    "Tipo de Poblacion": _TIPOS_POBLACION,
    "Sexo": ["Hombre", "Mujer", "Intersexual"],
    "Género": _GENEROS,
    "Orientación Sexual": _ORIENTACIONES_SEXUALES,
    "Jefatura del Hogar": _JEFATURA_HOGAR,
    "Zona Rural": _SI_NO_REPORTA,
    "Zona de Reserva Campesina": _SI_NO_REPORTA,
    "Departamento": _DEPARTAMENTOS,
    "Municipio": _TODOS_MUNICIPIOS,
    "Solicitante": ["TERCEROS", "A NOMBRE PROPIO", "ONG", "INSTITUCIÓN DEL ESTADO COLOMBIANO",
                    "ORGANIZACIÓN INTERNACIONAL"],
    "Nivel de Riesgo": _NIVELES_RIESGO,
    "Companero Permanente": _SI_NO,
    "Comp Proyecto Productivo": _SI_NO_TILDE,
    "Factor Discapacidad": _DISCAPACIDAD,
    "Factor Etnia": _ETNIA,
    "Factor Campesino": _SI_NO_REPORTA,
    "Factor Cuidador": _CUIDADOR,
    # Hechos
    "Tipo de Hecho": _TIPOS_HECHO,
    "Tipo Actor Generador": _TIPOS_ACTOR_GENERADOR,
    "Medio Hecho": _MEDIOS_HECHO,
    "Victima Situacion": _VICTIMAS_SITUACION_HECHO,
    "Tipo Amenaza": _TIPOS_AMENAZA,
    "Nexo Causal": _SI_NO_SIMPLE,
    # Antecedentes
    "Registra OT Antecedentes": _SI_NO_SIMPLE,
    "Tipo Ruta Antecedente": _TIPOS_RUTA_ANTECEDENTE,
    "Recomendacion Nivel Riesgo OT-TE Anterior": _NIVELES_RIESGO + ["INACTIVACIÓN"],
    "Registra Resoluciones o Medidas Vigentes": ["SI", "NO", "SI MEDIDAS COLECTIVAS"],
    # Perfil antiguo
    "Modo de Participación": ["Combatiente", "Miliciano/a", "Colaborador/a",
                              "Privado de la libertad", "Otro"],
    "Bloque de Operación": list(_ESTRUCTURAS.keys()),
    "Estructura": sorted({e for lst in _ESTRUCTURAS.values() for e in lst}),
    "Lugar de Acreditación": _LUGAR_ACREDITACION,
    "Rol/Actividades": _ROLES,
    "Tipo Institución Penitenciaria": _INSTITUCIONES,
    "Pabellón Alta Seguridad": _SI_NO_TILDE,
    # Perfil actual
    "Nivel Educativo": _PA_NIVEL_EDUCATIVO,
    "Fuente Principal de Ingresos": _PA_FUENTE_INGRESOS,
    "Estado Proyecto ARN": _PA_ESTADO_PROYECTO_ARN,
    "Actividad Economica": _PA_ACTIVIDAD_ECONOMICA,
    "Victima JEP": _SI_NO_REPORTA,
    "Participacion TOAR": _SI_NO_REPORTA,
    "Busqueda Desaparecidos": _SI_NO_REPORTA,
    "Participacion PNIS": _SI_NO_REPORTA,
    "Desminado": _SI_NO_REPORTA,
    "Cargo Eleccion": _PA_CARGO_ELECCION,
    # Instancias Comunes / Otras organizaciones
    "Instancias Partido": _PA_INSTANCIAS_PARTIDO,
    "Roles Partido": _PA_ROLES_PARTIDO,
    "Consejeria Nacional": _SI_NO,
    "Tipo Consejeria": _PA_CONSEJERIA_NACIONAL,
    "Tipo Org": _PA_TIPO_ORG,
    "Ambito Org": _PA_AMBITO_ORG,
    "Escala Org": _PA_ESCALA_ORG,
    "Departamento Org": _DEPARTAMENTOS,
    "Municipio Org": _TODOS_MUNICIPIOS,
    # Desplazamientos
    "Motivo Desplazamiento": _DESP_MOTIVOS,
    "Departamento Origen": _DESP_DEPARTAMENTOS,
    "Departamento Destino": _DESP_DEPARTAMENTOS,
    "Municipio Origen": _TODOS_MUNICIPIOS,
    "Municipio Destino": _TODOS_MUNICIPIOS,
    "Frecuencia": _DESP_FRECUENCIAS,
    "Tipo de Via": _DESP_TIPOS_VIA,
    # Verificaciones
    "Fuente Verificacion": _FUENTES_VERIFICACION,
}
# Columnas cuyo nombre empieza por un prefijo comparten catálogo
_CATALOGOS_PREFIJO = [("Imp ", _IMPACTO_SI_NR), ("V ", _VER_OPCIONES)]

_PARES_DEP_MUN = [("Departamento", "Municipio"), ("Departamento Origen", "Municipio Origen"),
                  ("Departamento Destino", "Municipio Destino"), ("Departamento Org", "Municipio Org")]

_COLUMNAS_BLOQUEADAS = {"Timestamp", "Analista", "Usuario Analista"}


def _catalogo(columna: str):
    if columna in _CATALOGOS:
        return _CATALOGOS[columna]
    for prefijo, cat in _CATALOGOS_PREFIJO:
        if columna.startswith(prefijo):
            return cat
    return None


def _nativo(v):
    """numpy → tipos de Python (BSON no acepta numpy)."""
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:
            pass
    return v


def _texto(v) -> str:
    v = _nativo(v)
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v)


def _coercionar(original, nuevo):
    """Respeta el tipo original (número/texto) al guardar."""
    nuevo = "" if nuevo is None else str(nuevo).strip()
    original = _nativo(original)
    if isinstance(original, bool):
        return nuevo
    if isinstance(original, int):
        try:
            return int(nuevo)
        except ValueError:
            return nuevo
    if isinstance(original, float):
        try:
            return float(nuevo)
        except ValueError:
            return nuevo
    return nuevo


def _flash(nivel: str, mensaje: str):
    st.session_state.setdefault("flash_edicion", []).append((nivel, mensaje))


def mostrar_flash():
    for nivel, msg in st.session_state.pop("flash_edicion", []):
        getattr(st, nivel)(msg)


# ═════════════════════════════════════════════════════════════════════════════
# Tabla editable
# ═════════════════════════════════════════════════════════════════════════════

def tabla_editable(df_vista: pd.DataFrame, proxy, tipo: str, etiqueta: str,
                   proxies_hijos: list | None = None):
    """Muestra df_vista como tabla editable. Los cambios no se guardan hasta
    que el administrador los revisa y confirma."""
    if df_vista is None or df_vista.empty or proxy is None:
        st.dataframe(df_vista, use_container_width=True, hide_index=True)
        return

    campo_id = proxy.campo_id
    es_casos = campo_id == "ID_Caso"
    df_raw = df_vista.astype(object)
    df_str = df_raw.map(_texto)

    bloqueadas = [c for c in df_str.columns
                  if c.startswith("ID_") or c in _COLUMNAS_BLOQUEADAS
                  or (c == "OT-TE" and not es_casos)]

    config = {}
    for col in df_str.columns:
        if col in bloqueadas:
            continue
        cat = _catalogo(col)
        existentes = [v for v in df_str[col].unique().tolist() if v]
        # Campos de selección múltiple (valores "a | b") se editan como texto
        if cat is None or any(" | " in v for v in existentes):
            continue
        opciones = [""] + list(dict.fromkeys(
            [o for o in cat if isinstance(o, str) and o and o != "Seleccione..."] + existentes))
        config[col] = st.column_config.SelectboxColumn(col, options=opciones, required=False)

    ver_key = f"edv_{tipo}_{etiqueta}"
    version = st.session_state.setdefault(ver_key, 0)

    st.caption("✏️ Modo edición: haga doble clic en una casilla para cambiarla. "
               "Las columnas grises (IDs, analista, fecha de registro) no son editables."
               + ("" if es_casos else " El OT-TE se corrige desde la pestaña 📋 Casos."))
    editado = st.data_editor(
        df_str, key=f"editor_{tipo}_{etiqueta}_{version}", disabled=bloqueadas,
        column_config=config, hide_index=True, use_container_width=True, num_rows="fixed",
    )

    if not es_casos:
        formulario_agregar(proxy, tipo, etiqueta, proxies_hijos or [], df_raw)
        formulario_eliminar_registro(proxy, tipo, etiqueta, proxies_hijos or [], df_raw)

    # ── Detectar cambios ─────────────────────────────────────────────────────
    cambios, errores = [], []
    filas_tocadas = set()
    editables = [c for c in df_str.columns if c not in bloqueadas]
    nuevo_df = editado[editables].map(lambda v: "" if v is None else str(v).strip())
    distintos = (nuevo_df != df_str[editables].map(str.strip)).stack()
    for (idx, col), es_distinto in distintos.items():
        if es_distinto:
            nuevo_txt = nuevo_df.at[idx, col]
            antes = _nativo(df_raw.at[idx, col])
            despues = _coercionar(antes, nuevo_txt)
            cambios.append({
                "id": _nativo(df_raw.at[idx, campo_id]), "campo": col,
                "antes": "" if antes is None else antes, "despues": despues,
                "ot_te": df_str.at[idx, "OT-TE"] if "OT-TE" in df_str.columns else "",
            })
            filas_tocadas.add(idx)

    if not cambios:
        return

    # ── Validaciones ─────────────────────────────────────────────────────────
    for idx in filas_tocadas:
        fila = editado.loc[idx]
        for c_dep, c_mun in _PARES_DEP_MUN:
            if c_dep in fila and c_mun in fila:
                dep, mun = str(fila[c_dep] or ""), str(fila[c_mun] or "")
                if dep and mun and dep in _MUNICIPIOS and mun not in _MUNICIPIOS[dep]:
                    errores.append(f"{campo_id} {df_str.at[idx, campo_id]}: el municipio '{mun}' "
                                   f"no pertenece a '{dep}'.")
    if es_casos:
        ot_finales = editado["OT-TE"].astype(str).str.strip()
        for c in cambios:
            if c["campo"] == "OT-TE":
                if not str(c["despues"]):
                    errores.append(f"ID_Caso {c['id']}: el OT-TE no puede quedar vacío.")
                elif (ot_finales == str(c["despues"])).sum() > 1:
                    errores.append(f"ID_Caso {c['id']}: el OT-TE '{c['despues']}' ya está en uso.")

    # ── Revisión y confirmación ──────────────────────────────────────────────
    with st.container(border=True):
        st.warning(f"⚠️ Hay **{len(cambios)} cambio(s) sin guardar** en {etiqueta}. Revíselos:")
        st.dataframe(pd.DataFrame([{
            campo_id: str(c["id"]), "OT-TE": c["ot_te"], "Campo": c["campo"],
            "Valor anterior": _texto(c["antes"]), "Valor nuevo": _texto(c["despues"]),
        } for c in cambios]), use_container_width=True, hide_index=True)

        if errores:
            st.error("❌ Corrija lo siguiente antes de guardar:")
            for e in errores:
                st.write(f"• {e}")

        confirmo = st.checkbox("Confirmo que revisé los cambios y deseo guardarlos",
                               key=f"conf_{tipo}_{etiqueta}_{version}")
        b1, b2 = st.columns(2)
        guardar = b1.button("💾 Guardar cambios", type="primary", use_container_width=True,
                            disabled=bool(errores) or not confirmo,
                            key=f"guardar_{tipo}_{etiqueta}_{version}")
        descartar = b2.button("↩️ Descartar cambios", use_container_width=True,
                              key=f"descartar_{tipo}_{etiqueta}_{version}")

    if descartar:
        st.session_state[ver_key] = version + 1
        st.rerun()

    if guardar:
        res = aplicar_cambios(proxy, cambios, st.session_state.username, tipo,
                              proxies_hijos=proxies_hijos if es_casos else None)
        if res["ok"]:
            _flash("success", f"✅ {res['ok']} cambio(s) guardado(s) en {etiqueta}.")
        for c in res["conflictos"]:
            _flash("warning", f"⚠️ {c}")
        for e in res["errores"]:
            _flash("error", f"❌ {e}")
        st.session_state[ver_key] = version + 1
        st.rerun()


# ═════════════════════════════════════════════════════════════════════════════
# Eliminación protegida, papelera e historial
# ═════════════════════════════════════════════════════════════════════════════

_MAX_INTENTOS = 3
_BLOQUEO_SEG = 300


@st.cache_resource
def _intentos_fallidos():
    """{username: [n_fallos, bloqueado_hasta]} compartido entre sesiones del servidor."""
    return {}


def _clave_configurada():
    try:
        return st.secrets.get("admin", {}).get("clave_eliminacion")
    except Exception:
        return None


def _verificar_clave(ingresada: str) -> tuple[bool, str]:
    usuario = st.session_state.username
    registro = _intentos_fallidos().setdefault(usuario, [0, 0.0])
    if time.time() < registro[1]:
        mins = int((registro[1] - time.time()) // 60) + 1
        return False, f"⛔ Demasiados intentos fallidos. Intente de nuevo en {mins} min."
    clave = _clave_configurada()
    if clave and hmac.compare_digest(str(ingresada).encode(), str(clave).encode()):
        registro[0] = 0
        return True, ""
    registro[0] += 1
    if registro[0] >= _MAX_INTENTOS:
        registro[0], registro[1] = 0, time.time() + _BLOQUEO_SEG
        return False, "⛔ Clave incorrecta. Se bloqueó la eliminación por 5 minutos."
    return False, f"❌ Clave de eliminación incorrecta ({_MAX_INTENTOS - registro[0]} intento(s) restante(s))."


def panel_eliminacion(tipo: str, proxy_casos, proxies_hijos: list, df_casos: pd.DataFrame):
    db = proxy_casos.coleccion.database

    panel_agregar_general(tipo, proxies_hijos)
    st.markdown("---")

    st.subheader("🗑️ Eliminar caso")
    st.caption("El caso y todos sus registros asociados (hechos, perfiles, antecedentes, "
               "desplazamientos, verificaciones…) se mueven a la papelera. El OT-TE queda "
               "libre para volver a registrarlo, y el caso se puede restaurar si fue un error.")

    if not _clave_configurada():
        st.warning("🔒 La eliminación está deshabilitada: falta configurar la clave maestra. "
                   "Agregue en los *Secrets* de Streamlit:\n\n"
                   "```toml\n[admin]\nclave_eliminacion = \"una-clave-larga-y-secreta\"\n```")
    elif df_casos.empty or "OT-TE" not in df_casos.columns:
        st.info("📭 No hay casos para eliminar.")
    else:
        ots = sorted(df_casos["OT-TE"].astype(str).unique().tolist())
        ot_sel = st.selectbox("Caso a eliminar", ["Seleccione..."] + ots, key=f"elim_sel_{tipo}")
        if ot_sel != "Seleccione...":
            fila = df_casos[df_casos["OT-TE"].astype(str) == ot_sel].iloc[0]
            id_caso = _nativo(fila.get("ID_Caso"))
            filtro = {"ID_Caso": {"$in": list({id_caso, str(id_caso)})}}
            conteos = {p.nombre: p.coleccion.count_documents(filtro) for p in proxies_hijos}
            with st.container(border=True):
                st.markdown(f"**Caso:** `{ot_sel}` · **ID:** {id_caso} · "
                            f"**Registrado por:** {fila.get('Analista', '')} · "
                            f"**Fecha:** {fila.get('Timestamp', '')}")
                detalle = ", ".join(f"{n}: {c}" for n, c in conteos.items() if c) or "ninguno"
                st.markdown(f"**Registros asociados que también se moverán:** {detalle}")

            with st.form(f"form_elim_{tipo}", clear_on_submit=True):
                motivo = st.text_area("Motivo de la eliminación *",
                                      placeholder="Ej.: registro duplicado / datos de prueba / error de digitación")
                confirm_ot = st.text_input(f"Escriba el OT-TE exacto para confirmar: {ot_sel}")
                clave = st.text_input("Clave maestra de eliminación *", type="password")
                entiendo = st.checkbox("Entiendo que el caso dejará de aparecer en la base activa")
                enviar = st.form_submit_button("🗑️ Mover a papelera", type="primary",
                                               use_container_width=True)
            if enviar:
                if len(motivo.strip()) < 10:
                    st.error("❌ Escriba un motivo (mínimo 10 caracteres).")
                elif confirm_ot.strip() != ot_sel:
                    st.error("❌ El OT-TE escrito no coincide con el caso seleccionado.")
                elif not entiendo:
                    st.error("❌ Marque la casilla de confirmación.")
                else:
                    ok_clave, msg = _verificar_clave(clave)
                    if not ok_clave:
                        st.error(msg)
                    else:
                        ok, msg = mover_caso_a_papelera(
                            proxy_casos, proxies_hijos, ot_sel,
                            st.session_state.username, tipo, motivo.strip())
                        _flash("success" if ok else "error", ("✅ " if ok else "❌ ") + msg)
                        st.session_state.pop(f"elim_sel_{tipo}", None)
                        st.rerun()

    # ── Papelera ─────────────────────────────────────────────────────────────
    st.markdown("---")
    st.subheader("♻️ Papelera")
    items = listar_papelera(db, tipo)
    if not items:
        st.info("La papelera está vacía.")
    for it in items:
        pid = it["_id"]
        es_registro = it.get("clase") == "registro"
        if es_registro:
            titulo = (f"{_ETIQUETAS_TABLA.get(it.get('campo_id'), it.get('campo_id'))} "
                      f"#{it.get('id_registro')} de {it.get('ot_te')}")
        else:
            titulo = f"📋 Caso completo {it.get('ot_te')}"
        with st.expander(f"{titulo} — eliminado por {it.get('eliminado_por')} "
                         f"el {it.get('eliminado_en')}"):
            st.write(f"**Motivo:** {it.get('motivo', '')}")
            if es_registro:
                if it.get("total_hijos"):
                    st.write(f"**Registros dependientes guardados:** {it.get('total_hijos')}")
            else:
                st.write(f"**Registros asociados guardados:** {it.get('total_hijos', 0)}")
            c1, c2 = st.columns(2)
            with c1:
                if st.button("♻️ Restaurar registro" if es_registro else "♻️ Restaurar caso",
                             key=f"rest_{pid}", use_container_width=True):
                    ok, msg = restaurar_de_papelera(db, pid, st.session_state.username)
                    _flash("success" if ok else "error", ("✅ " if ok else "❌ ") + msg)
                    st.rerun()
            with c2:
                purgar = st.toggle("🔥 Eliminar definitivamente", key=f"purga_tg_{pid}")
            if purgar:
                with st.container(border=True):
                    st.caption("Esta acción no se puede deshacer.")
                    clave_p = st.text_input("Clave maestra", type="password", key=f"purga_clave_{pid}")
                    ot_p = st.text_input(f"Escriba {it.get('ot_te')}", key=f"purga_ot_{pid}")
                    if st.button("Eliminar para siempre", type="primary", key=f"purga_btn_{pid}"):
                        if ot_p.strip() != str(it.get("ot_te")):
                            st.error("El OT-TE no coincide.")
                        else:
                            ok_clave, msg = _verificar_clave(clave_p)
                            if not ok_clave:
                                st.error(msg)
                            else:
                                ok, msg = purgar_de_papelera(db, pid, st.session_state.username)
                                _flash("success" if ok else "error", ("✅ " if ok else "❌ ") + msg)
                                st.rerun()

    # ── Historial ────────────────────────────────────────────────────────────
    st.markdown("---")
    st.subheader("🕓 Historial de cambios")
    hist = [h for h in listar_auditoria(db) if h.get("tipo") in (tipo, None)]
    if hist:
        cols = ["fecha", "usuario", "accion", "ot_te", "id_registro", "coleccion",
                "campo", "antes", "despues", "motivo", "detalle"]
        df_hist = pd.DataFrame(hist)
        st.dataframe(df_hist[[c for c in cols if c in df_hist.columns]],
                     use_container_width=True, hide_index=True)
    else:
        st.info("Aún no hay cambios registrados.")


# ═════════════════════════════════════════════════════════════════════════════
# Añadir registros (hechos, perfiles, antecedentes, ...) a una OT existente
# ═════════════════════════════════════════════════════════════════════════════

_ETIQUETAS_TABLA = {
    "ID_Hecho": "⚠️ Hechos de Riesgo", "ID_Perfil": "🧑‍🤝‍🧑 Perfil Antiguo",
    "ID_Antecedente": "📁 Antecedentes", "ID_Perfil_Actual": "🎯 Perfil Actual",
    "ID_Desplazamiento": "🚗 Desplazamientos", "ID_Verificacion": "✅ Verificaciones",
    "ID_Instancia_Comunes": "🏛️ Instancias Comunes", "ID_Otra_Org": "🤝 Otras Orgs",
}
# Campo mínimo que debe diligenciarse en cada tabla
_OBLIGATORIOS = {
    "ID_Hecho": ["Tipo de Hecho"], "ID_Perfil": ["Modo de Participación"],
    "ID_Antecedente": ["Registra OT Antecedentes"], "ID_Desplazamiento": ["Motivo Desplazamiento"],
    "ID_Verificacion": ["Fuente Verificacion"], "ID_Instancia_Comunes": ["Instancias Partido"],
    "ID_Otra_Org": ["Tipo Org"],
}
_CAMPOS_AUTOMATICOS = {"ID_Caso", "OT-TE", "ID_Perfil_Actual", "Analista", "Usuario Analista", "Timestamp"}
_CAMPOS_LARGOS = {"Descripcion", "Criterios Verificacion"}
_PREFIJOS_NUMERICOS = ("Ambito ", "Col ", "Num ")
_SIN_DATO = "— Sin dato —"
_RE_FECHA_HECHO = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def _proxy_casos(tipo: str, db):
    return WorksheetProxy(db[f"casos_{TAB_NOMBRES[tipo]['casos'].lower()}"], _CABECERAS_CASOS)


def _es_numerica(campo: str, existentes: list) -> bool:
    llenos = [v for v in existentes if v not in ("", None)]
    if llenos:
        return all(isinstance(v, int) and not isinstance(v, bool) for v in llenos)
    return campo.startswith(_PREFIJOS_NUMERICOS)


def _widget_campo(campo: str, valores: dict, existentes: list, k):
    """Dibuja el control adecuado para un campo y devuelve su valor."""
    cat = _catalogo(campo)
    multiple = any(" | " in str(v) for v in existentes)

    # Municipio dependiente del departamento elegido en el mismo formulario
    for c_dep, c_mun in _PARES_DEP_MUN:
        if campo == c_mun and valores.get(c_dep) in _MUNICIPIOS:
            cat = _MUNICIPIOS[valores[c_dep]]

    if campo in _CAMPOS_LARGOS:
        return st.text_area(campo, key=k(campo)).strip()
    if campo == "Fecha del Hecho":
        return st.text_input(campo, placeholder="AAAA, AAAA-MM o AAAA-MM-DD", key=k(campo)).strip()
    if cat is not None:
        opciones = [o for o in cat if isinstance(o, str) and o and o != "Seleccione..."]
        if multiple:
            return " | ".join(st.multiselect(campo, opciones, key=k(campo)))
        valor = st.selectbox(campo, [_SIN_DATO] + opciones, key=k(campo))
        return "" if valor == _SIN_DATO else valor
    if _es_numerica(campo, existentes):
        return int(st.number_input(campo, min_value=0, step=1, value=0, key=k(campo)))
    return st.text_input(campo, key=k(campo)).strip()


def formulario_agregar(proxy, tipo: str, etiqueta: str, proxies_hijos: list,
                       df_existente: pd.DataFrame | None = None, prefijo: str = "add"):
    """Formulario para añadir un registro nuevo a una OT ya registrada."""
    clave = f"{prefijo}_{tipo}_{etiqueta}"
    version = st.session_state.setdefault(f"{clave}_v", 0)
    k = lambda nombre: f"{clave}_{nombre}_{version}"
    campo_id = proxy.campo_id
    nombre_tabla = _ETIQUETAS_TABLA.get(campo_id, etiqueta)

    with st.expander(f"➕ Añadir {nombre_tabla} a una OT existente"):
        db = proxy.coleccion.database
        casos = _proxy_casos(tipo, db).get_all_records()
        ots = sorted({str(c.get("OT-TE")) for c in casos if c.get("OT-TE")})
        if not ots:
            st.info("No hay casos registrados.")
            return
        ot = st.selectbox("OT-TE del caso *", ["Seleccione..."] + ots, key=k("ot"))
        if ot == "Seleccione...":
            st.caption("Seleccione la OT a la que le falta información.")
            return
        caso = next(c for c in casos if str(c.get("OT-TE")) == ot)
        id_caso = _nativo(caso.get("ID_Caso"))

        df_ex = df_existente if df_existente is not None else pd.DataFrame(proxy.get_all_records())
        if not df_ex.empty and "ID_Caso" in df_ex.columns:
            ya = int((df_ex["ID_Caso"].astype(str) == str(id_caso)).sum())
            st.caption(f"Esta OT ya tiene {ya} registro(s) en {nombre_tabla}.")

        # Instancias Comunes / Otras Orgs cuelgan de un Perfil Actual
        id_pa = None
        if "ID_Perfil_Actual" in proxy.cabeceras and campo_id != "ID_Perfil_Actual":
            ppa = next((p for p in proxies_hijos if p.campo_id == "ID_Perfil_Actual"), None)
            pas = [r for r in (ppa.get_all_records() if ppa else [])
                   if str(r.get("ID_Caso")) == str(id_caso)]
            if not pas:
                st.warning("Esta OT no tiene Perfil Actual. Añádalo primero en 🎯 Perfil Actual.")
                return
            opciones_pa = {f"Perfil Actual #{_nativo(p['ID_Perfil_Actual'])}": _nativo(p["ID_Perfil_Actual"])
                           for p in pas}
            id_pa = opciones_pa[st.selectbox("Perfil Actual al que pertenece *",
                                             list(opciones_pa), key=k("pa"))]

        campos = [c for c in proxy.cabeceras if c != campo_id and c not in _CAMPOS_AUTOMATICOS]
        valores = {}
        cols = st.columns(2)
        for i, campo in enumerate(campos):
            existentes = df_ex[campo].tolist() if campo in df_ex.columns else []
            if campo in _CAMPOS_LARGOS:
                valores[campo] = _widget_campo(campo, valores, existentes, k)
            else:
                with cols[i % 2]:
                    valores[campo] = _widget_campo(campo, valores, existentes, k)

        # ── Validaciones ────────────────────────────────────────────────────
        errores = []
        for obligatorio in _OBLIGATORIOS.get(campo_id, []):
            if not str(valores.get(obligatorio, "")).strip():
                errores.append(f"Diligencie el campo obligatorio: {obligatorio}.")
        if not any(str(v).strip() not in ("", "0") for v in valores.values()):
            errores.append("Diligencie al menos un campo.")
        fecha = valores.get("Fecha del Hecho", "")
        if fecha and not _RE_FECHA_HECHO.match(fecha):
            errores.append("La fecha del hecho debe tener formato AAAA, AAAA-MM o AAAA-MM-DD.")
        for c_dep, c_mun in _PARES_DEP_MUN:
            dep, mun = valores.get(c_dep, ""), valores.get(c_mun, "")
            if dep and mun and dep in _MUNICIPIOS and mun not in _MUNICIPIOS[dep]:
                errores.append(f"El municipio '{mun}' no pertenece a '{dep}'.")

        for e in errores:
            st.caption(f"⚠️ {e}")
        confirmo = st.checkbox(f"Confirmo que deseo añadir este registro a {ot}", key=k("conf"))
        if st.button(f"➕ Añadir a {ot}", type="primary", use_container_width=True,
                     disabled=bool(errores) or not confirmo, key=k("btn")):
            valores.update({
                "ID_Caso": id_caso, "OT-TE": ot,
                "Analista": st.session_state.get("nombre_completo", ""),
                "Usuario Analista": st.session_state.get("username", ""),
            })
            if id_pa is not None:
                valores["ID_Perfil_Actual"] = id_pa
            ok, msg = agregar_registro(proxy, valores, st.session_state.get("username", ""), tipo)
            _flash("success" if ok else "error", ("✅ " if ok else "❌ ") + msg)
            if ok:
                st.session_state[f"{clave}_v"] = version + 1
            st.rerun()


def _resumen_registro(fila: dict, campo_id: str) -> str:
    """Texto corto para reconocer un registro en el selector de eliminación."""
    partes = [f"#{_texto(fila.get(campo_id))}", _texto(fila.get("OT-TE"))]
    for campo in ("Tipo de Hecho", "Fecha del Hecho", "Municipio", "Modo de Participación",
                  "Estructura", "Tipo Ruta Antecedente", "OT-TE Antecede", "Motivo Desplazamiento",
                  "Municipio Destino", "Fuente Verificacion", "Nombre Fuente", "Nivel Educativo",
                  "Instancias Partido", "Tipo Org", "Nombre Org"):
        v = _texto(fila.get(campo))
        if v:
            partes.append(v[:40])
        if len(partes) >= 5:
            break
    return " · ".join(partes)


def formulario_eliminar_registro(proxy, tipo: str, etiqueta: str, proxies_hijos: list,
                                 df_raw: pd.DataFrame):
    """Elimina UN registro de la tabla (p. ej. un solo hecho) sin tocar el caso."""
    campo_id = proxy.campo_id
    nombre_tabla = _ETIQUETAS_TABLA.get(campo_id, etiqueta)
    clave = f"delreg_{tipo}_{etiqueta}"
    version = st.session_state.setdefault(f"{clave}_v", 0)
    k = lambda nombre: f"{clave}_{nombre}_{version}"

    with st.expander(f"🗑️ Eliminar un registro de {nombre_tabla}"):
        if not _clave_configurada():
            st.warning("🔒 Falta configurar `clave_eliminacion` en los Secrets de Streamlit.")
            return
        filas = df_raw.to_dict("records")
        opciones = {_resumen_registro(f, campo_id): f for f in filas}
        sel = st.selectbox("Registro a eliminar", ["Seleccione..."] + list(opciones), key=k("sel"))
        if sel == "Seleccione...":
            st.caption("Solo se elimina el registro elegido; el caso y sus demás registros no cambian.")
            return
        fila = opciones[sel]
        id_reg = _nativo(fila.get(campo_id))
        dependientes = []
        if campo_id == "ID_Perfil_Actual":
            dependientes = [p for p in proxies_hijos if p is not None
                            and p.campo_id in ("ID_Instancia_Comunes", "ID_Otra_Org")]
            n_dep = sum(p.coleccion.count_documents(
                {"ID_Perfil_Actual": {"$in": list({id_reg, str(id_reg)})}}) for p in dependientes)
            if n_dep:
                st.warning(f"Este Perfil Actual tiene {n_dep} registro(s) en Instancias Comunes / "
                           f"Otras Orgs que también se moverán a la papelera.")
        st.dataframe(pd.DataFrame([{c: _texto(v) for c, v in fila.items()}]),
                     use_container_width=True, hide_index=True)

        motivo = st.text_area("Motivo de la eliminación *", key=k("motivo"),
                              placeholder="Ej.: hecho duplicado / registrado en la OT equivocada")
        clave_ing = st.text_input("Clave maestra de eliminación *", type="password", key=k("clave"))
        confirmo = st.checkbox(f"Confirmo que deseo eliminar {campo_id} {id_reg} de {_texto(fila.get('OT-TE'))}",
                               key=k("conf"))
        if st.button("🗑️ Mover registro a papelera", type="primary", use_container_width=True,
                     key=k("btn")):
            if len(motivo.strip()) < 10:
                st.error("❌ Escriba un motivo (mínimo 10 caracteres).")
            elif not confirmo:
                st.error("❌ Marque la casilla de confirmación.")
            else:
                ok_clave, msg = _verificar_clave(clave_ing)
                if not ok_clave:
                    st.error(msg)
                else:
                    db = proxy.coleccion.database
                    ok, msg = mover_registro_a_papelera(
                        proxy, id_reg, dependientes, _proxy_casos(tipo, db).nombre,
                        st.session_state.get("username", ""), tipo, motivo.strip())
                    _flash("success" if ok else "error", ("✅ " if ok else "❌ ") + msg)
                    st.session_state[f"{clave}_v"] = version + 1
                    st.session_state[f"edv_{tipo}_{etiqueta}"] = \
                        st.session_state.get(f"edv_{tipo}_{etiqueta}", 0) + 1
                    st.rerun()


def panel_agregar_general(tipo: str, proxies_hijos: list):
    """Selector de tabla para añadir registros aunque la tabla aún esté vacía."""
    st.subheader("➕ Añadir información a una OT")
    st.caption("Use esta sección para añadir hechos, perfiles, antecedentes, etc. a una OT ya "
               "registrada, incluso si esa tabla todavía no tiene registros.")
    disponibles = {p.campo_id: p for p in proxies_hijos
                   if p is not None and p.campo_id in _ETIQUETAS_TABLA}
    if not disponibles:
        return
    por_etiqueta = {_ETIQUETAS_TABLA[c]: c for c in disponibles}
    elegido = por_etiqueta[st.selectbox("¿Qué desea añadir?", list(por_etiqueta),
                                        key=f"gen_tabla_{tipo}")]
    formulario_agregar(disponibles[elegido], tipo, elegido, proxies_hijos, prefijo="gen")
