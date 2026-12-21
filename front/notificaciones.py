import html
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from configuration.settings import TAB_NOMBRES
from data.mongo.admin_repo import listar_actividad_usuario
from data.mongo.casos_repo import _get_client

_BOGOTA = ZoneInfo("America/Bogota")

_SEG_EXITO = 6        # el cartel de éxito se desvanece solo
_SEG_ERROR = 120      # el de error permanece hasta cerrarlo
_COL_VISTAS = "notificaciones_vistas"   # {_id: usuario, hasta: fecha de la última vista}
_SEG_CACHE = 60       # refresco de la campana si el usuario no hace nada
_MAX_LINEAS = 6
_GRAVEDAD = {"success": 0, "warning": 1, "error": 2}

_ACCIONES = {
    "registrar": ("📝", "Registró"), "editar": ("✏️", "Editó"), "agregar": ("➕", "Añadió"),
    "eliminar": ("🗑️", "Eliminó"), "eliminar registro": ("🗑️", "Eliminó"),
    "restaurar": ("♻️", "Restauró"), "restaurar registro": ("♻️", "Restauró"),
    "purgar": ("🔥", "Eliminó definitivamente"),
}
# El orden importa: "perfiles_actuales" antes que "perfiles"
_TABLAS = [
    ("casos", "la OT"), ("hechos", "un hecho de riesgo"), ("perfiles_actuales", "un perfil actual"),
    ("perfiles", "un perfil antiguo"), ("antecedentes", "un antecedente"),
    ("desplazamientos", "un desplazamiento"), ("verificaciones", "una verificación"),
    ("instancias_comunes", "una instancia Comunes"), ("otras_orgs", "una organización"),
]

_CSS = """<style>
.hidra-cartel{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:1000001;
 width:min(460px,90vw);max-height:80vh;overflow:auto;padding:26px 28px 22px;border-radius:16px;
 text-align:center;color:#F4F4F6;background:#171229;border:2px solid #3ddc84;
 box-shadow:0 24px 80px rgba(0,0,0,.75);font-family:'DM Sans',sans-serif}
.hidra-cartel.warning{border-color:#ffb020}.hidra-cartel.error{border-color:#ff5c5c}
.hidra-cartel.success{animation:hidra-cartel 6s ease forwards}
.hidra-cartel:not([open]){display:none}
.hidra-cartel>summary{list-style:none;cursor:pointer;position:absolute;top:8px;right:12px;
 font-size:14px;color:#B9B9C6;padding:4px 6px}
.hidra-cartel>summary::-webkit-details-marker{display:none}
.hidra-cartel .icono{font-size:42px;line-height:1.2}
.hidra-cartel .titulo{font-size:21px;font-weight:600;margin:6px 0 10px}
.hidra-cartel .linea{font-size:14px;color:#D9D9E3;margin:4px 0;overflow-wrap:anywhere}
@keyframes hidra-cartel{0%{opacity:0;transform:translate(-50%,-38%)}
 6%{opacity:1;transform:translate(-50%,-50%)}88%{opacity:1;visibility:visible}
 100%{opacity:0;visibility:hidden}}
.element-container:has(.hidra-capa)+.element-container{position:fixed;top:14px;right:26px;
 width:44px!important;height:44px;z-index:1000000}
.element-container:has(.hidra-capa)+.element-container *{width:44px!important}
.element-container:has(.hidra-capa)+.element-container button{height:44px!important;min-height:44px!important;
 padding:0!important;margin:0!important;border-radius:50%!important;background:#262730!important;
 border:1px solid #44445a!important;box-shadow:none!important}
.element-container:has(.hidra-capa)+.element-container button:hover,
.element-container:has(.hidra-capa)+.element-container button:focus-visible{border-color:#ff4b4b!important}
.element-container:has(.hidra-capa)+.element-container button p{font-size:20px!important;line-height:1!important;
 margin:0!important;text-align:center}
.hidra-globo{position:fixed;top:9px;right:20px;z-index:1000001;pointer-events:none;min-width:20px;height:20px;
 padding:0 5px;border-radius:10px;background:#d92f2f;color:#fff;font:600 12px/20px 'DM Sans',sans-serif;
 text-align:center;box-sizing:border-box}
.hidra-campana{position:fixed;top:66px;right:26px;z-index:1000000;width:min(390px,88vw);max-height:70vh;
 overflow:auto;background:#1b1730;border:1px solid #44445a;border-radius:12px;
 box-shadow:0 18px 60px rgba(0,0,0,.6);color:#EDEDF2;font-family:'DM Sans',sans-serif}
.hidra-campana .cab{padding:14px 16px;border-bottom:1px solid #383850;font-size:16px;font-weight:600}
.hidra-campana .cab small{display:block;font-weight:400;font-size:12px;color:#B4B4C4;margin-top:4px}
.hidra-campana .dia{padding:10px 16px 4px;font-size:12px;color:#A9A9BC}
.hidra-campana .item{display:flex;gap:10px;padding:8px 16px;font-size:14px;line-height:1.4;
 overflow-wrap:anywhere}
.hidra-campana .item span:last-child{min-width:0}
.hidra-campana .item small{display:block;color:#A9A9BC;font-size:12px}
.hidra-pend{position:fixed;bottom:20px;right:26px;z-index:999999;
 max-width:min(230px,80vw);padding:10px 16px;border-radius:12px;background:#ffb020;color:#1c1400;
 font:600 14px 'DM Sans',sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5);pointer-events:none}
</style>"""


def _esc(v, largo: int = 90) -> str:
    """Texto seguro para HTML, en una sola línea (un salto rompería el bloque)."""
    t = " ".join(str("" if v is None else v).split())
    return html.escape(t if len(t) <= largo else t[:largo - 1] + "…")


# ── Cartel centrado ──────────────────────────────────────────────────────────

def notificar(nivel: str, titulo: str, lineas: list | None = None) -> None:
    """Muestra el cartel centrado. nivel: "success" | "warning" | "error"."""
    lineas = list(lineas or [])
    previo = st.session_state.get("_cartel")
    if previo and time.time() - previo["ts"] < 1.5:
        # Dos avisos de una misma acción: se juntan y manda el más grave
        lineas = previo["lineas"] + ([titulo] if titulo != previo["titulo"] else []) + lineas
        titulo = previo["titulo"]
        if _GRAVEDAD[previo["nivel"]] > _GRAVEDAD[nivel]:
            nivel = previo["nivel"]
    n = st.session_state.get("_cartel_n", 0) + 1
    st.session_state["_cartel_n"] = n
    st.session_state["_cartel"] = {"n": n, "nivel": nivel, "titulo": titulo,
                                   "lineas": lineas, "ts": time.time()}
    st.session_state.pop("_notif_cache", None)
    # Algo cambió en la base: marcar las tablas leídas como vencidas para releerlas
    st.session_state["_lecturas"] = {t: (0, df) for t, (_, df) in
                                     st.session_state.get("_lecturas", {}).items()}


def _html_cartel() -> str:
    c = st.session_state.get("_cartel")
    if not c:
        return ""
    if time.time() - c["ts"] > (_SEG_EXITO if c["nivel"] == "success" else _SEG_ERROR):
        st.session_state.pop("_cartel", None)
        return ""
    icono = {"success": "✅", "warning": "⚠️", "error": "❌"}[c["nivel"]]
    lineas = "".join(f'<div class="linea">{_esc(x, 220)}</div>' for x in c["lineas"][:_MAX_LINEAS])
    if len(c["lineas"]) > _MAX_LINEAS:
        lineas += (f'<div class="linea">y {len(c["lineas"]) - _MAX_LINEAS} más'
                   f'{" (ver 🔔)" if c["nivel"] == "success" else ""}</div>')
    # Alternar la etiqueta obliga al navegador a crear un cartel nuevo cada vez,
    # aunque el anterior siga en pantalla o se haya cerrado con la ✕.
    etq = "div" if c["n"] % 2 else "section"
    return (f'<{etq}><details open class="hidra-cartel {c["nivel"]}"><summary>✕ Cerrar</summary>'
            f'<div role="alert"><div class="icono">{icono}</div>'
            f'<div class="titulo">{_esc(c["titulo"], 160)}</div>{lineas}</div></details></{etq}>')


# ── Campana ──────────────────────────────────────────────────────────────────

def _describir(a: dict) -> str:
    accion = str(a.get("accion", ""))
    _, verbo = _ACCIONES.get(accion, ("•", accion.capitalize()))
    col, ot = str(a.get("coleccion") or ""), _esc(a.get("ot_te") or "sin OT-TE")
    tabla = next((t for pref, t in _TABLAS if col.startswith(pref)), "un registro")
    if accion == "editar":
        return (f"{verbo} <b>{_esc(a.get('campo'))}</b> en {ot}: "
                f"{_esc(a.get('antes') or 'vacío', 60)} → {_esc(a.get('despues') or 'vacío', 60)}")
    if tabla == "la OT":
        return f"{verbo} la OT <b>{ot}</b>"
    prep = "a" if accion == "agregar" else "de"
    return f"{verbo} {tabla} (#{_esc(a.get('id_registro'))}) {prep} <b>{ot}</b>"


def _actividad(usuario: str):
    cache = st.session_state.get("_notif_cache")
    if cache and cache[0] == usuario and time.time() - cache[1] < _SEG_CACHE:
        return cache[2]
    # Sin _conectar_db(): su mensaje de error empujaría toda la página hacia abajo
    try:
        db = _get_client()[st.secrets["mongodb"].get("db_name", "ismr")]
        casos = {t: f"casos_{TAB_NOMBRES[t]['casos'].lower()}" for t in TAB_NOMBRES}
        items = listar_actividad_usuario(db, usuario, casos)
        doc = db[_COL_VISTAS].find_one({"_id": usuario})
        if doc:     # pudo verlas desde otro equipo
            _vistas()[usuario] = max(_vistas().get(usuario, ""), str(doc.get("hasta", "")))
    except Exception:
        items = None
    # Si la base no responde, se reintenta en 10 s y no con cada casilla editada
    espera = 0 if items is not None else _SEG_CACHE - 10
    st.session_state["_notif_cache"] = (usuario, time.time() - espera, items)
    return items


def _vistas() -> dict:
    """{usuario: fecha de la notificación más reciente que ya vio}"""
    return st.session_state.setdefault("_notif_vistas", {})


def _marcar_vistas(usuario: str, items: list) -> None:
    ultima = str(items[0].get("fecha", "")) if items else ""
    if ultima <= _vistas().get(usuario, ""):
        return
    _vistas()[usuario] = ultima
    try:
        db = _get_client()[st.secrets["mongodb"].get("db_name", "ismr")]
        db[_COL_VISTAS].update_one({"_id": usuario}, {"$max": {"hasta": ultima}}, upsert=True)
    except Exception:
        pass        # al menos queda vista en esta sesión


def _alternar_campana() -> None:
    usuario = st.session_state.get("username")
    abierta = st.session_state.get("_campana_abierta") == usuario
    st.session_state["_campana_abierta"] = None if abierta else usuario


def _html_campana() -> str:
    usuario = st.session_state.get("username") or ""
    items = _actividad(usuario)
    hoy = datetime.now(tz=_BOGOTA).strftime("%Y-%m-%d")

    if not usuario or st.session_state.get("_campana_abierta") != usuario:
        # Cerrada: solo el número de las que no ha visto (la primera vez, las de hoy)
        hasta = _vistas().get(usuario, hoy)
        n = sum(str(a.get("fecha", "")) > hasta for a in items or [])
        return (f'<div class="hidra-globo" role="status" aria-label="{n} notificaciones sin ver">'
                f'{n if n < 100 else "99+"}</div>') if n else ""

    _marcar_vistas(usuario, items or [])
    if items is None:
        cuerpo = '<div class="item"><span>No se pudo cargar su historial en este momento.</span></div>'
    elif not items:
        cuerpo = '<div class="item"><span>Todavía no tiene acciones registradas.</span></div>'
    else:
        partes, dia_ant = [], None
        for a in items:
            dia, _, hora = str(a.get("fecha", "")).partition(" ")
            if dia != dia_ant:
                partes.append(f'<div class="dia">{"Hoy" if dia == hoy else _esc(dia)}</div>')
                dia_ant = dia
            icono = _ACCIONES.get(str(a.get("accion", "")), ("•", ""))[0]
            partes.append(f'<div class="item"><span>{icono}</span><span>{_describir(a)}'
                          f'<small>{_esc(hora[:5])}</small></span></div>')
        cuerpo = "".join(partes)
    return (f'<div class="hidra-campana"><div class="cab">Mis notificaciones<small>Aquí aparece lo que sí '
            f'quedó guardado en la base. Si un cambio reciente no está en esta lista, no se guardó. '
            f'Pulse la campana para cerrar.</small></div>{cuerpo}</div>')


# ── Cambios sin guardar ──────────────────────────────────────────────────────

def borradores_edicion() -> dict:
    """{(tipo, etiqueta): [cambios]} del usuario actual. Se conservan aunque se
    cambie de pantalla o la tabla se vuelva a dibujar."""
    todos = st.session_state.setdefault("_borradores_edicion", {})
    return todos.setdefault(st.session_state.get("username"), {})


def _html_pendientes() -> str:
    pend = {k: len(v) for k, v in borradores_edicion().items() if v}
    if not pend:
        return ""
    donde = ", ".join(f"{etq} ({tipo})" for tipo, etq in pend)
    n = sum(pend.values())
    return (f'<div class="hidra-pend" role="status">⚠️ {n} cambio{"s" if n != 1 else ""} SIN GUARDAR '
            f'en Ver Datos › {_esc(donde, 120)}</div>')


# ── Capa ─────────────────────────────────────────────────────────────────────

def _html_capa() -> str:
    return (f'{_CSS}<div class="hidra-capa">{_html_campana()}{_html_cartel()}{_html_pendientes()}</div>')


def iniciar_capa():
    """Llamar antes de dibujar la pantalla. Devuelve el espacio reservado."""
    # Número de actualización de la página: permite saber qué estaba en pantalla antes
    st.session_state["_corrida"] = st.session_state.get("_corrida", 0) + 1
    contenido = _html_capa()       # antes de st.empty(), que borra lo que hay en pantalla
    espacio = st.empty()
    espacio.markdown(contenido, unsafe_allow_html=True)
    # Va justo después de la capa: el CSS lo ubica en la esquina por esa posición
    st.button("🔔", key="_campana", on_click=_alternar_campana)
    return espacio, contenido


def cerrar_capa(capa) -> None:
    """Llamar después de dibujar la pantalla: recoge lo ocurrido durante ella."""
    espacio, contenido = capa
    nuevo = _html_capa()
    if nuevo != contenido:
        espacio.markdown(nuevo, unsafe_allow_html=True)
