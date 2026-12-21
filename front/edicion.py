"""
Herramientas de administración dentro de "📊 Ver Datos":
  - Tablas editables con confirmación (listas desplegables y checklist del formulario)
  - Eliminación de casos protegida por clave maestra + OT-TE  → papelera
  - Papelera (restaurar / eliminar definitivamente) e historial de auditoría
"""
import hmac
import re
import time

import numpy as np
import pandas as pd
import streamlit as st

from data.diccionarios import (
    _ESTRUCTURAS, _ROLES, _LUGAR_ACREDITACION, _INSTITUCIONES,
    _MUNICIPIOS, _TIPOS_POBLACION, _GENEROS, _ORIENTACIONES_SEXUALES,
    _JEFATURA_HOGAR, _SI_NO_REPORTA, _SI_NO, _DISCAPACIDAD, _ETNIA, _CUIDADOR,
    _PA_NIVEL_EDUCATIVO, _PA_ESTADO_PROYECTO_ARN, _PA_ACTIVIDAD_ECONOMICA,
    _PA_INSTANCIAS_PARTIDO, _PA_ROLES_PARTIDO, _PA_CONSEJERIA_NACIONAL, _PA_TIPO_ORG,
    _PA_AMBITO_ORG, _PA_ESCALA_ORG, _PA_CARGO_ELECCION, _TIPOS_RUTA_ANTECEDENTE,
    _TIPOS_HECHO, _TIPOS_ACTOR_GENERADOR, _MEDIOS_HECHO, _VICTIMAS_SITUACION_HECHO,
    _TIPOS_AMENAZA, _DESP_MOTIVOS, _DESP_FRECUENCIAS, _DESP_TIPOS_VIA, _DESP_DEPARTAMENTOS,
    _FUENTES_VERIFICACION, _VER_OPCIONES, _IMPACTO_SI_NR,
    _SUBPOBLACIONES, _VICTIMA_CONFLICTO_ARMADO, _LIDER_SOCIAL_DDHH, _FACTORES_DIFER_COL,
    _ACTIVIDADES_ECONOMICAS_COLECTIVO, _PA_MACROCASOS_JEP, _DESP_MEDIOS_TRANSPORTE,
)
from data.mongo.admin_repo import (
    aplicar_cambios, mover_caso_a_papelera, listar_papelera,
    restaurar_de_papelera, purgar_de_papelera, listar_auditoria, agregar_registro,
    mover_registro_a_papelera,
)
from data.mongo.casos_repo import WorksheetProxy, _CABECERAS_CASOS
from configuration.settings import TAB_NOMBRES
from front.notificaciones import notificar, borradores_edicion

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
    "Tipo Institución Penitenciaria": _INSTITUCIONES,
    "Pabellón Alta Seguridad": _SI_NO_TILDE,
    # Perfil actual
    "Nivel Educativo": _PA_NIVEL_EDUCATIVO,
    "Estado Proyecto ARN": _PA_ESTADO_PROYECTO_ARN,
    "Actividad Economica": _PA_ACTIVIDAD_ECONOMICA,
    "Familiar Parte Comunes": _SI_NO_REPORTA,
    "Comparecencia JEP": _SI_NO_REPORTA,
    "Participa Otras Org": _SI_NO,
    "Victima JEP": _SI_NO_REPORTA,
    "Participacion TOAR": _SI_NO_REPORTA,
    "Busqueda Desaparecidos": _SI_NO_REPORTA,
    "Participacion PNIS": _SI_NO_REPORTA,
    "Desminado": _SI_NO_REPORTA,
    "Cargo Eleccion": _PA_CARGO_ELECCION,
    # Instancias Comunes / Otras organizaciones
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
# En el formulario colectivo estos campos son distintos (None = texto o número libre)
_CATALOGOS_COLECTIVO = {"Factor Campesino": None, "Cargo Eleccion": _SI_NO}
# Columnas cuyo nombre empieza por un prefijo comparten catálogo
_CATALOGOS_PREFIJO = [("Imp ", _IMPACTO_SI_NR), ("V ", _VER_OPCIONES)]

# ── Campos que en el formulario son checklist ("a | b | c" en la base) ────────

_sin_seleccione = lambda opciones: [o for o in opciones if o != "Seleccione..."]
_LISTAS = {
    "Subpoblacion": _SUBPOBLACIONES,
    "Factor Victima Conflicto Armado": _VICTIMA_CONFLICTO_ARMADO,
    "Factor Lider Social DDHH": _LIDER_SOCIAL_DDHH,
    "Rol/Actividades": _sin_seleccione(_ROLES),
    "Macrocasos JEP": _PA_MACROCASOS_JEP,
    "Macrocaso Victima": _PA_MACROCASOS_JEP,
    "Instancias Partido": _sin_seleccione(_PA_INSTANCIAS_PARTIDO),
    "Roles Partido": _sin_seleccione(_PA_ROLES_PARTIDO),
    "Medios de Transporte": _DESP_MEDIOS_TRANSPORTE,
    # Mismos nombres que _CRITERIOS_VER en front/pages.py
    "Criterios Verificacion": ["Pertinencia", "Fiabilidad", "Suficiencia", "Veracidad", "Necesidad"],
}
_LISTAS_COLECTIVO = {"Comp Actividad Economica": _ACTIVIDADES_ECONOMICAS_COLECTIVO}
# En colectivo estos se diligencian como cantidad por opción ("opción:3 | otra:1")
_subfactores = {clave: [nombre for _, nombre in subs] for clave, _, subs in _FACTORES_DIFER_COL}
_CONTEOS_COLECTIVO = {
    "Subpoblacion": _SUBPOBLACIONES,
    "Factor Discapacidad": _subfactores["discapacidad"],
    "Factor Etnia": _subfactores["etnico"],
    "Factor Cuidador": _subfactores["cuidadora"],
    "Factor Victima Conflicto Armado": _subfactores["victima_ca"],
    "Factor Lider Social DDHH": _subfactores["lider_ddhh"],
}
# Checklist que el formulario solo muestra si otro campo tiene cierto valor
_DEPENDE_DE = {
    "Macrocasos JEP": ("Comparecencia JEP", "SI"),
    "Macrocaso Victima": ("Victima JEP", "SI"),
    "Comp Actividad Economica": ("Comp Proyecto Productivo", "Sí"),
}

_PARES_DEP_MUN = [("Departamento", "Municipio"), ("Departamento Origen", "Municipio Origen"),
                  ("Departamento Destino", "Municipio Destino"), ("Departamento Org", "Municipio Org")]

_COLUMNAS_BLOQUEADAS = {"Timestamp", "Analista", "Usuario Analista"}


def _catalogo(columna: str, tipo: str = "individual"):
    if tipo == "colectivo" and columna in _CATALOGOS_COLECTIVO:
        return _CATALOGOS_COLECTIVO[columna]
    if columna in _CATALOGOS:
        return _CATALOGOS[columna]
    for prefijo, cat in _CATALOGOS_PREFIJO:
        if columna.startswith(prefijo):
            return cat
    return None


def _campo_lista(columna: str, tipo: str):
    """("lista"|"conteo", opciones) si el campo es un checklist del formulario; si no, None."""
    if tipo == "colectivo":
        if columna in _CONTEOS_COLECTIVO:
            return "conteo", _CONTEOS_COLECTIVO[columna]
        if columna in _LISTAS_COLECTIVO:
            return "lista", _LISTAS_COLECTIVO[columna]
    return ("lista", _LISTAS[columna]) if columna in _LISTAS else None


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


def _avisar(ok: bool, titulo: str, mensaje: str):
    """Cartel centrado con el resultado de una acción."""
    notificar("success" if ok else "error", titulo if ok else "No se completó la acción", [mensaje])


def _anotar(key: str):
    st.session_state[f"_val_{key}"] = st.session_state[key]


def recordar(key: str, inicial) -> dict:
    """Argumentos para un control que debe conservar su valor aunque deje de estar en
    pantalla (Streamlit olvida los que no se dibujan): st.radio(..., **recordar(k, v)).
    El valor vigente se guarda aparte y se repone cuando el control reaparece."""
    ss = st.session_state
    corrida, dibujados = ss.get("_corrida", 0), ss.setdefault("_dibujados", {})
    valor = ss.setdefault(f"_val_{key}", inicial)
    if dibujados.get(key, -1) < corrida - 1 or ss.get(key) != valor:
        ss[key] = valor
    dibujados[key] = corrida
    return {"key": key, "on_change": _anotar, "args": (key,)}


def selector_estable(etiqueta: str, opciones: list, key: str, conservar: bool = True):
    """st.selectbox que conserva lo elegido aunque cambien las opciones (Streamlit
    lo reinicia cuando otro usuario agrega datos y la lista ya no es igual).
    conservar: si lo elegido dejó de existir, mantenerlo (filtros) o volver a la
    primera opción (selectores de registros)."""
    ss, opciones = st.session_state, list(opciones)
    valor = ss.setdefault(f"_val_{key}", opciones[0])
    if valor not in opciones:
        if conservar:
            opciones.append(valor)
        else:
            valor = ss[f"_val_{key}"] = opciones[0]
    if ss.get(f"_ops_{key}") != opciones:
        ss[f"_ops_{key}"] = opciones
        ss[key] = valor
    return st.selectbox(etiqueta, opciones, **recordar(key, valor))


def valor_selector(key: str):
    """Último valor elegido en un selector_estable, aunque ahora no esté en pantalla."""
    return st.session_state.get(f"_val_{key}")


class ErrorLectura(Exception):
    """La base no respondió. No debe confundirse con una tabla vacía."""


_SEG_LECTURA = 60


def leer_tabla(proxy, fresca: bool = False) -> pd.DataFrame:
    """Registros de una tabla. Se reutilizan hasta por un minuto para que editar una
    casilla no obligue a releer la base; al guardar, añadir o eliminar se releen.
    No hay riesgo de pisar a otro usuario: aplicar_cambios() compara contra la base."""
    lecturas = st.session_state.setdefault("_lecturas", {})
    previa = lecturas.get(proxy.nombre)
    if previa and not fresca and time.time() - previa[0] < _SEG_LECTURA:
        return previa[1]
    try:
        df = pd.DataFrame([proxy._completar_cabeceras(d) for d in proxy.coleccion.find({}, {"_id": 0})])
    except Exception as e:
        if previa and not fresca:
            # Falla momentánea: seguir trabajando con lo ya leído y reintentar en 10 s
            lecturas[proxy.nombre] = (time.time() - _SEG_LECTURA + 10, previa[1])
            return previa[1]
        raise ErrorLectura(str(e)[:200]) from e
    lecturas[proxy.nombre] = (time.time(), df)
    return df


def interruptor_edicion(tipo: str) -> bool:
    """Al volver a Ver Datos con cambios pendientes, reabre el modo edición."""
    ss, key = st.session_state, f"modo_edicion_{tipo}"
    recien_llegado = ss.get("_dibujados", {}).get(key, -1) < ss.get("_corrida", 0) - 1
    if recien_llegado and any(v for (t, _), v in borradores_edicion().items() if t == tipo):
        ss[f"_val_{key}"] = True
    return st.toggle("✏️ Modo edición", **recordar(key, False),
                     help="Permite modificar las casillas. Cada cambio se revisa y confirma antes de guardarse.")


def conservar_formularios(tipo: str, etiqueta: str):
    """Guarda lo escrito en los formularios de añadir de la sección abierta y lo repone
    al volver a ella: un registro a medio llenar no se pierde por mirar otra sección.
    Llamar antes de dibujar la sección, y formularios_listos() al terminar."""
    ss = st.session_state
    prefijo = f"gen_{tipo}_" if etiqueta.startswith("🗑️") else f"add_{tipo}_{etiqueta}_"
    guardados, corrida = ss.setdefault("_formularios", {}), ss.get("_corrida", 0)
    sigue_abierta = ss.get("_form_abierto") == (prefijo, corrida - 1)
    if sigue_abierta:
        guardados[prefijo] = {k: ss[k] for k in list(ss.keys())
                              if isinstance(k, str) and k.startswith(prefijo)
                              and "_btn_" not in k and not k.endswith("_v")}
    if not sigue_abierta or ss.get("_form_listo") != corrida - 1:
        for k, v in guardados.get(prefijo, {}).items():
            ss[k] = v
    ss["_form_abierto"] = (prefijo, corrida)


def formularios_listos():
    st.session_state["_form_listo"] = st.session_state.get("_corrida", 0)


def _refrescar_tablas():
    """Pide a las tablas que vuelvan a leer la base (tras añadir, quitar o restaurar)."""
    st.session_state["_rev_tablas"] = st.session_state.get("_rev_tablas", 0) + 1


# ═════════════════════════════════════════════════════════════════════════════
# Campos con checklist
# ═════════════════════════════════════════════════════════════════════════════

def _partes(valor: str) -> list:
    return list(dict.fromkeys(p.strip() for p in valor.split("|") if p.strip()))


def _separar_conteos(valor: str, opciones: list) -> tuple[dict, list]:
    """"Madre:2 | otro" → ({"Madre": 2}, ["otro"])"""
    conteos, resto = {}, []
    for parte in _partes(valor):
        nombre, _, n = parte.rpartition(":")
        if nombre.strip() in opciones and n.strip().isdigit():
            conteos[nombre.strip()] = int(n)
        else:
            resto.append(parte)
    return conteos, resto


def _checklist(campo: str, tipo: str, guardado: str, actual: str, k) -> str:
    """Dibuja el campo con las mismas opciones del formulario y devuelve el texto
    a guardar. guardado: valor en la base; actual: valor con cambios sin guardar.
    Lo que ya estaba guardado y no es una opción del formulario se muestra
    marcado, para que no se borre sin que el usuario lo decida."""
    modo, opciones = _campo_lista(campo, tipo)

    def control(columna, dibujar, nombre, inicial, **kw):
        key = k(f"{campo}_{nombre}")
        if key not in st.session_state:
            st.session_state[key] = inicial
        return getattr(columna, dibujar)(key=key, **kw)

    cols = st.columns(2)
    if modo == "conteo":
        previos, resto_g = _separar_conteos(guardado, opciones)
        iniciales, resto_a = _separar_conteos(actual, opciones)
        conteos = {op: int(control(cols[i % 2], "number_input", op, iniciales.get(op, 0),
                                   label=op, min_value=0, step=1))
                   for i, op in enumerate(opciones)}
    else:
        previos, conteos, iniciales = {}, {}, _partes(actual)
        resto_g = [p for p in _partes(guardado) if p not in opciones]
        resto_a = [p for p in iniciales if p not in opciones]
        marcadas = [op for i, op in enumerate(opciones)
                    if control(cols[i % 2], "checkbox", op, op in iniciales, label=op)]

    extras = [op for op in dict.fromkeys(resto_g + resto_a)
              if control(st, "checkbox", f"extra_{op}", op in resto_a,
                         label=f"{op}  (valor anterior, no está en el formulario)")]

    # Si queda igual a lo guardado se devuelve el mismo texto: así un orden
    # distinto de las opciones no cuenta como cambio.
    if modo == "conteo":
        sin_ceros = lambda d: {o: n for o, n in d.items() if n}
        if sin_ceros(conteos) == sin_ceros(previos) and set(extras) == set(resto_g):
            return guardado
        # El formulario guarda Subpoblacion con los ceros; los factores, sin ellos
        return " | ".join([f"{o}:{n}" for o, n in conteos.items()
                           if n or campo == "Subpoblacion"] + extras)
    elegidas = marcadas + extras
    return guardado if set(elegidas) == set(_partes(guardado)) else " | ".join(elegidas)


def _panel_checklist(campos: list, campo_id: str, tipo: str, etiqueta: str, estado: dict):
    """Edición de los campos de checklist (Streamlit no permite varias opciones
    dentro de una casilla). Lo marcado queda en estado["listas"] como un cambio
    sin guardar más de la tabla."""
    base, mostrado, listas = estado["base"], estado["mostrado"], estado["listas"]
    prefijo = f"lst_{tipo}_{etiqueta}"
    with st.expander(f"☑️ Editar campos con checklist: {', '.join(campos)}", expanded=True):
        nombres = {}
        for i in base.index:
            ot = _texto(base.at[i, "OT-TE"]) if "OT-TE" in base.columns else ""
            nombres[f"{ot} · {campo_id} {_texto(base.at[i, campo_id])}"] = i
        sel = selector_estable("Registro", ["Seleccione..."] + list(nombres),
                               key=f"{prefijo}_reg", conservar=False)
        if sel == "Seleccione...":
            st.caption("Elija el registro para ver las mismas opciones del formulario.")
            return
        idx = nombres[sel]
        id_reg = _texto(base.at[idx, campo_id])
        campo = campos[0] if len(campos) == 1 else st.radio(
            "Campo", campos, horizontal=True, **recordar(f"{prefijo}_campo", campos[0]))
        if len(campos) == 1:
            st.markdown(f"**{campo}**")

        otro, requerido = _DEPENDE_DE.get(campo, (None, None))
        if otro in mostrado.columns and _texto(mostrado.at[idx, otro]) != requerido:
            st.caption(f"ℹ️ En el formulario este campo solo se diligencia cuando «{otro}» es {requerido}.")

        en_tabla = _texto(mostrado.at[idx, campo])
        valor = _checklist(campo, tipo, _texto(base.at[idx, campo]),
                           listas.get((id_reg, campo), en_tabla),
                           lambda n: f"{prefijo}_{estado['version']}_{id_reg}_{n}")
        if valor == en_tabla:
            listas.pop((id_reg, campo), None)
        else:
            listas[(id_reg, campo)] = valor


# ═════════════════════════════════════════════════════════════════════════════
# Tabla editable
# ═════════════════════════════════════════════════════════════════════════════

def _montar_tabla(estado: dict, fresco: pd.DataFrame, campo_id: str, filtro, pendientes: list) -> list:
    """Toma una foto de los datos para el editor y le reaplica los cambios sin
    guardar. Retorna los pendientes cuyo registro ya no existe en la tabla."""
    estado["version"] = estado.get("version", 0) + 1
    estado["base"] = fresco
    estado["filtro"] = filtro
    estado["rev"] = st.session_state.get("_rev_tablas", 0)
    estado["forzar"] = False
    estado["listas"] = {}       # los checklist sin guardar ya vienen en pendientes
    mostrado = fresco.map(_texto)
    fila_de = {_texto(v): i for i, v in fresco[campo_id].items()}
    perdidos = []
    for c in pendientes:
        idx = fila_de.get(_texto(c["id"]))
        if idx is None:
            perdidos.append(c)
        else:
            mostrado.at[idx, c["campo"]] = _texto(c["despues"])
    estado["mostrado"] = mostrado
    return perdidos


def tabla_editable(df_vista: pd.DataFrame, proxy, tipo: str, etiqueta: str,
                   proxies_hijos: list | None = None, filtro=None,
                   df_total: pd.DataFrame | None = None):
    """Muestra df_vista como tabla editable. Los cambios no se guardan hasta
    que el administrador los revisa y confirma.

    Streamlit reinicia el editor (y borra lo escrito) si cambian los datos que
    recibe. Por eso se le entrega una foto fija ("mostrado") que solo se renueva
    cuando hace falta; lo ya guardado se lleva en "base". Así, al guardar, el
    usuario sigue en la misma fila y columna, y si otra persona modifica la base
    no se pierden los cambios pendientes.

    df_total: la tabla sin filtrar; de ahí se toman las filas con cambios sin
    guardar que el filtro actual ocultaría."""
    clave = (tipo, etiqueta)
    pendientes_todos = borradores_edicion()
    pendientes = pendientes_todos.get(clave, [])
    estado = st.session_state.setdefault("_tablas_edicion", {}).setdefault(
        (st.session_state.get("username"), tipo, etiqueta), {})
    if pendientes and df_total is not None and not df_total.empty:
        con_cambios = {_texto(c["id"]) for c in pendientes}
        df_vista = df_total[df_total.index.isin(df_vista.index)
                            | df_total[proxy.campo_id].map(_texto).isin(con_cambios)]
    key_editor = lambda: f"editor_{tipo}_{etiqueta}_{estado.get('version', 0)}"

    montada = "base" in estado and key_editor() in st.session_state
    cambio_filtro = montada and estado["filtro"] != filtro
    if (not montada or estado["forzar"] or estado["rev"] != st.session_state.get("_rev_tablas", 0)
            or (cambio_filtro and not pendientes)):
        if df_vista is None or df_vista.empty or proxy is None:
            st.dataframe(df_vista, use_container_width=True, hide_index=True)
            return
        # Con pendientes se respeta el filtro anterior solo si la tabla sigue montada
        perdidos = _montar_tabla(estado, df_vista.astype(object).reset_index(drop=True),
                                 proxy.campo_id, filtro, pendientes)
        cambio_filtro = False
        if perdidos:
            notificar("warning", "Algunos cambios sin guardar se descartaron", [
                f"{c['ot_te']} / {c['campo']}: {_texto(c['despues'])} (el registro ya no está en la tabla)"
                for c in perdidos])

    campo_id = proxy.campo_id
    es_casos = campo_id == "ID_Caso"
    base, mostrado = estado["base"], estado["mostrado"]
    base_str = base.map(_texto)

    bloqueadas = [c for c in mostrado.columns
                  if c.startswith("ID_") or c in _COLUMNAS_BLOQUEADAS
                  or (c == "OT-TE" and not es_casos)]
    con_lista = [c for c in mostrado.columns if c not in bloqueadas and _campo_lista(c, tipo)]

    config = {}
    for col in mostrado.columns:
        if col in bloqueadas:
            continue
        if col in con_lista:
            config[col] = st.column_config.TextColumn(
                f"☑️ {col}", help="Se edita debajo de la tabla, con las opciones del formulario.")
            continue
        cat = _catalogo(col, tipo)
        existentes = [v for v in mostrado[col].unique().tolist() if v]
        # Un valor múltiple inesperado se deja como texto para no dañarlo
        if cat is None or any(" | " in v for v in existentes):
            continue
        opciones = [""] + list(dict.fromkeys(
            [o for o in cat if isinstance(o, str) and o and o != "Seleccione..."] + existentes))
        config[col] = st.column_config.SelectboxColumn(col, options=opciones, required=False)

    st.caption("✏️ Modo edición: haga doble clic en una casilla para cambiarla. "
               "Las columnas grises (IDs, analista, fecha de registro) no son editables."
               + (" Las columnas con ☑️ se editan debajo de la tabla, con su checklist." if con_lista else "")
               + ("" if es_casos else " El OT-TE se corrige desde la pestaña 📋 Casos."))
    editado = st.data_editor(
        mostrado, key=key_editor(), disabled=bloqueadas + con_lista,
        column_config=config, hide_index=True, use_container_width=True, num_rows="fixed",
    )
    if con_lista:
        _panel_checklist(con_lista, campo_id, tipo, etiqueta, estado)
    # Espacio reservado: siempre lleva algún texto, porque Streamlit descarta los
    # contenedores vacíos y al hacerlo cerraría los paneles de añadir y eliminar.
    revision = st.container()

    fresco = df_vista.astype(object).reset_index(drop=True)
    if not es_casos:
        formulario_agregar(proxy, tipo, etiqueta, proxies_hijos or [], fresco)
        formulario_eliminar_registro(proxy, tipo, etiqueta, proxies_hijos or [], fresco)

    # ── Detectar cambios ─────────────────────────────────────────────────────
    cambios, errores = [], []
    filas_tocadas = set()
    editables = [c for c in mostrado.columns if c not in bloqueadas]
    nuevo_df = editado[editables].map(lambda v: _texto(v).strip())
    if estado["listas"]:
        fila_por_id = {v: i for i, v in base_str[campo_id].items()}
        for (id_reg, col), valor in estado["listas"].items():
            nuevo_df.at[fila_por_id[id_reg], col] = valor
    distintos = nuevo_df.to_numpy() != base_str[editables].map(str.strip).to_numpy()
    for i, j in zip(*np.nonzero(distintos)):
        idx, col = mostrado.index[i], editables[j]
        antes = _nativo(base.at[idx, col])
        cambios.append({
            "id": _nativo(base.at[idx, campo_id]), "campo": col,
            "antes": "" if antes is None else antes,
            "despues": _coercionar(antes, nuevo_df.at[idx, col]),
            "ot_te": base_str.at[idx, "OT-TE"] if "OT-TE" in base_str.columns else "",
        })
        filas_tocadas.add(idx)

    if cambios:
        pendientes_todos[clave] = cambios
    else:
        pendientes_todos.pop(clave, None)

    with revision:
        # ── Avisos sobre la foto de datos ────────────────────────────────────
        if cambio_filtro and cambios:
            st.info("El filtro se aplicará a la tabla cuando guarde o descarte los cambios pendientes.")
        elif cambio_filtro or not fresco.map(_texto).equals(base_str):
            c1, c2 = st.columns([3, 1])
            c1.caption("🔄 Hay datos más recientes: otro usuario guardó algo, o una fila ya no cumple "
                       "el filtro. Sus cambios sin guardar se conservan al actualizar.")
            if c2.button("Actualizar tabla", key=f"act_{tipo}_{etiqueta}", use_container_width=True):
                estado["forzar"] = True
                st.rerun()
        if not cambios:
            st.caption(f"✅ No tiene cambios sin guardar en {etiqueta}.")
            return

        # ── Validaciones ─────────────────────────────────────────────────────
        for idx in sorted(filas_tocadas):
            fila = nuevo_df.loc[idx]
            for c_dep, c_mun in _PARES_DEP_MUN:
                if c_dep in fila and c_mun in fila:
                    dep, mun = fila[c_dep], fila[c_mun]
                    if dep and mun and dep in _MUNICIPIOS and mun not in _MUNICIPIOS[dep]:
                        errores.append(f"{campo_id} {base_str.at[idx, campo_id]}: el municipio '{mun}' "
                                       f"no pertenece a '{dep}'.")
        if es_casos:
            for c in cambios:
                if c["campo"] == "OT-TE":
                    if not str(c["despues"]):
                        errores.append(f"ID_Caso {c['id']}: el OT-TE no puede quedar vacío.")
                    elif (nuevo_df["OT-TE"] == str(c["despues"])).sum() > 1:
                        errores.append(f"ID_Caso {c['id']}: el OT-TE '{c['despues']}' ya está en uso.")

        # ── Revisión y confirmación ──────────────────────────────────────────
        intento = f"{tipo}_{etiqueta}_{estado['version']}_{estado.get('guardados', 0)}"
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
                                   key=f"conf_{intento}")
            b1, b2 = st.columns(2)
            guardar = b1.button("💾 Guardar cambios", type="primary", use_container_width=True,
                                disabled=bool(errores) or not confirmo, key=f"guardar_{intento}")
            descartar = b2.button("↩️ Descartar cambios", use_container_width=True,
                                  key=f"descartar_{intento}")

    if descartar:
        pendientes_todos.pop(clave, None)
        estado["forzar"] = True
        st.rerun()

    if guardar:
        res = aplicar_cambios(proxy, cambios, st.session_state.username, tipo,
                              proxies_hijos=proxies_hijos if es_casos else None)
        # Lo guardado pasa a ser el valor base; la tabla no se vuelve a crear
        fila_de = {_texto(v): i for i, v in base[campo_id].items()}
        for c in res["aplicados"]:
            base.at[fila_de[_texto(c["id"])], c["campo"]] = c["despues"]
        estado["guardados"] = estado.get("guardados", 0) + 1
        sin_guardar = [c for c in cambios if c not in res["aplicados"]]
        if sin_guardar:
            pendientes_todos[clave] = sin_guardar
            estado["forzar"] = True     # traer el valor actual de la base
        else:
            pendientes_todos.pop(clave, None)
        if any(c["campo"] in con_lista for c in res["aplicados"]):
            estado["forzar"] = True     # la tabla debe mostrar el checklist guardado
        if any(c["campo"] == "OT-TE" for c in res["aplicados"]):
            _refrescar_tablas()         # el OT-TE también cambió en las demás tablas
            estado["rev"] = st.session_state["_rev_tablas"]

        hechos = [f"{c['ot_te']} · {c['campo']}: {_texto(c['antes']) or 'vacío'} → "
                  f"{_texto(c['despues']) or 'vacío'}" for c in res["aplicados"]]
        n = res["ok"]
        if res["conflictos"] or res["errores"]:
            notificar("error", f"Se guardaron {n} de {len(cambios)} cambios",
                      [f"NO se guardó: {m}" for m in res["conflictos"] + res["errores"]] + hechos)
        else:
            notificar("success", "1 cambio guardado" if n == 1 else f"{n} cambios guardados", hechos)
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
        ot_sel = selector_estable("Caso a eliminar", ["Seleccione..."] + ots, key=f"elim_sel_{tipo}", conservar=False)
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
                        _avisar(ok, "Caso eliminado", msg)
                        _refrescar_tablas()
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
                    _avisar(ok, "Restaurado", msg)
                    _refrescar_tablas()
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
                                _avisar(ok, "Eliminado definitivamente", msg)
                                _refrescar_tablas()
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
_CAMPOS_LARGOS = {"Descripcion"}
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


def _widget_campo(campo: str, valores: dict, existentes: list, k, tipo: str):
    """Dibuja el control adecuado para un campo y devuelve su valor."""
    if _campo_lista(campo, tipo):
        st.markdown(f"**{campo}**")
        return _checklist(campo, tipo, "", "", k)
    cat = _catalogo(campo, tipo)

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
        valor = st.selectbox(campo, [_SIN_DATO] + opciones, key=k(campo))
        return "" if valor == _SIN_DATO else valor
    if _es_numerica(campo, existentes):
        return int(st.number_input(campo, min_value=0, step=1, key=k(campo)))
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
        casos = leer_tabla(_proxy_casos(tipo, db)).to_dict("records")
        ots = sorted({str(c.get("OT-TE")) for c in casos if c.get("OT-TE")})
        if not ots:
            st.info("No hay casos registrados.")
            return
        ot = selector_estable("OT-TE del caso *", ["Seleccione..."] + ots, key=k("ot"), conservar=False)
        if ot == "Seleccione...":
            st.caption("Seleccione la OT a la que le falta información.")
            return
        caso = next(c for c in casos if str(c.get("OT-TE")) == ot)
        id_caso = _nativo(caso.get("ID_Caso"))

        df_ex = df_existente if df_existente is not None else leer_tabla(proxy)
        if not df_ex.empty and "ID_Caso" in df_ex.columns:
            ya = int((df_ex["ID_Caso"].astype(str) == str(id_caso)).sum())
            st.caption(f"Esta OT ya tiene {ya} registro(s) en {nombre_tabla}.")

        # Instancias Comunes / Otras Orgs cuelgan de un Perfil Actual
        id_pa = None
        if "ID_Perfil_Actual" in proxy.cabeceras and campo_id != "ID_Perfil_Actual":
            ppa = next((p for p in proxies_hijos if p.campo_id == "ID_Perfil_Actual"), None)
            pas = [r for r in (leer_tabla(ppa).to_dict("records") if ppa else [])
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
            if campo in _CAMPOS_LARGOS or _campo_lista(campo, tipo):
                valores[campo] = _widget_campo(campo, valores, existentes, k, tipo)
            else:
                with cols[i % 2]:
                    valores[campo] = _widget_campo(campo, valores, existentes, k, tipo)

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
            _avisar(ok, "Registro añadido", msg)
            _refrescar_tablas()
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
        sel = selector_estable("Registro a eliminar", ["Seleccione..."] + list(opciones), key=k("sel"), conservar=False)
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
                    _avisar(ok, "Registro eliminado", msg)
                    _refrescar_tablas()
                    st.session_state[f"{clave}_v"] = version + 1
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
