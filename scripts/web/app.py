"""Interfaz NiceGUI conectada al servicio de búsqueda y a consultas de lectura."""

from __future__ import annotations

import asyncio
from functools import partial
import sys
import threading
from typing import Any, Callable, Mapping, Sequence

from nicegui import run, ui

from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.consultar_ofertas import ConsultaOfertasError, consultar_ofertas
from scripts.decisiones_ofertas import (
    DecisionesOfertasError,
    buscar_decision,
    guardar_decision,
    leer_decisiones,
)
from scripts.filtrar_ofertas import filtrar_ofertas
from scripts.fuentes.registro import REGISTRO_FUENTES, DefinicionFuente
from scripts.fuentes.diagnosticos import DiagnosticoTecnicoFuente, formatear_diagnostico_fuente
from scripts.historial_ejecuciones import HistorialEjecucionesError, consultar_ejecuciones
from scripts.servicios.busqueda import ResultadoBusqueda, ejecutar_busqueda
from scripts.web.demo_data import obtener_datos_demo
from scripts.web.explorador_ofertas import (
    CLASIFICACIONES,
    DECISIONES,
    construir_filas_explorador,
    filtrar_y_ordenar_ofertas,
    opciones_filtro,
    validar_enlace_externo,
)


APP_TITLE = "Job-Tracker-Madrid · Local Job Intelligence"
APP_HOST = "127.0.0.1"
APP_PORT = 8080
NAVIGATION = (
    {"label": "Dashboard", "path": "/", "marker": "01", "key": "dashboard"},
    {"label": "Ofertas", "path": "/ofertas", "marker": "02", "key": "ofertas"},
    {"label": "Fuentes", "path": "/fuentes", "marker": "03", "key": "fuentes"},
    {"label": "Historial", "path": "/historial", "marker": "04", "key": "historial"},
)

_BUSQUEDA_LOCK = threading.Lock()

_CSS = """
<style>
:root { color-scheme:dark; --navy:#0B1220; --panel:#101C30; --line:rgba(156,180,214,.13); --muted:#8ea0bb; --text:#e9f0fa; }
html,body,#app,.q-page { min-height:100%; background:var(--navy)!important; color:var(--text)!important; }
body { font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif; }
.app-frame { width:100%; min-height:100vh; display:flex; background:var(--navy); }
.sidebar { width:238px; min-width:238px; min-height:100vh; padding:26px 17px; background:#101C30; border-right:1px solid var(--line); display:flex; flex-direction:column; }
.brand { display:flex; align-items:center; gap:12px; padding:2px 8px 30px; }
.brand-mark { width:39px; height:39px; display:grid; place-items:center; border-radius:13px; background:linear-gradient(145deg,#3489f7,#36d7df); color:#06111f; font-weight:900; }
.brand-name { font-size:14px; font-weight:750; }.brand-sub { font-size:10px; color:#8295b1; margin-top:4px; letter-spacing:.11em; }
.nav-caption { color:#637590; font-size:10px; font-weight:700; letter-spacing:.15em; padding:0 11px 10px; }
.nav-list { display:flex; flex-direction:column; gap:5px; }.nav-link { color:#9aabc3!important; border-radius:10px; padding:10px 11px; font-size:13px; text-decoration:none!important; }
.nav-link.active { background:rgba(70,126,224,.15); color:#eaf2ff!important; box-shadow:inset 2px 0 #58a3ff; }
.sidebar-foot { margin-top:auto; border-top:1px solid var(--line); padding:16px 9px 0; color:#7587a1; font-size:11px; }
.main-area { min-width:0; flex:1; padding:31px clamp(18px,4vw,58px) 42px; }.content-width { max-width:1450px; margin:0 auto; width:100%; }
.topline { display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:28px; }.eyebrow { color:#8093af; font-size:11px; letter-spacing:.14em; }
.mode-pill { display:inline-flex; gap:8px; padding:7px 11px; border:1px solid rgba(56,217,230,.25); border-radius:99px; background:rgba(56,217,230,.08); color:#74e5ec; font-size:11px; }
.page-heading { margin:0; font-size:clamp(25px,3vw,34px); line-height:1.15; letter-spacing:-.04em; font-weight:730; }.page-subtitle { color:var(--muted); font-size:13px; margin-top:9px; }
.notice { border:1px solid rgba(91,140,255,.2); background:rgba(40,80,145,.12); color:#a9bad2; border-radius:12px; padding:12px 15px; font-size:12px; line-height:1.5; margin-bottom:18px; }
.kpi-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:13px; margin-bottom:20px; }.kpi-card,.panel,.source-card { background:linear-gradient(145deg,rgba(18,31,52,.96),rgba(15,27,46,.96)); border:1px solid var(--line); border-radius:15px; }
.kpi-card { padding:17px 18px; min-height:112px; }.kpi-label { color:#9aabc2; font-size:11px; }.kpi-value { font-size:29px; font-weight:740; margin-top:12px; }.kpi-detail { color:#7487a2; font-size:10px; margin-top:6px; }
.dashboard-grid { display:grid; grid-template-columns:minmax(0,1.65fr) minmax(280px,.85fr); gap:16px; align-items:start; }.panel { padding:19px; min-width:0; }.panel-head { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; margin-bottom:15px; }
.section-title { font-size:14px; font-weight:680; color:#e3ebf7; }.section-subtitle { color:#8092ac; font-size:11px; margin-top:5px; }.table-wrap { overflow-x:auto; max-width:100%; }
.q-table__container { background:transparent!important; box-shadow:none!important; border:1px solid var(--line); border-radius:11px; max-width:100%; }
.q-table { background:transparent!important; color:#dce6f4!important; min-width:900px; }.q-table thead tr { color:#8093ae; font-size:10px; text-transform:uppercase; letter-spacing:.08em; }
.q-table tbody td { border-color:rgba(156,180,214,.08)!important; font-size:11px; white-space:normal!important; overflow-wrap:anywhere; max-width:260px; }
.source-list { display:flex; flex-direction:column; gap:10px; }.source-row,.activity-row { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:11px; border:1px solid rgba(156,180,214,.09); border-radius:11px; }
.source-name,.activity-name { font-size:12px; font-weight:640; color:#e2eaf6; }.source-kind,.activity-meta { color:#7588a3; font-size:10px; margin-top:4px; }.state-label { font-size:9px; border:1px solid rgba(56,217,230,.2); color:#79d8dc; padding:5px 8px; border-radius:99px; white-space:nowrap; }
.activity-list { display:flex; flex-direction:column; gap:8px; }.activity-count { color:#9cb4d5; font-size:10px; white-space:nowrap; }.score { color:#79e0d9; background:rgba(56,217,230,.09); border-radius:7px; padding:4px 7px; font-size:10px; font-weight:700; }
.source-card { padding:16px; }.empty-state { border:1px dashed rgba(156,180,214,.2); border-radius:12px; color:#8798b0; padding:22px; text-align:center; font-size:12px; }
.footer-note { color:#667994; font-size:10px; margin-top:20px; }.construction-card { max-width:700px; padding:25px; margin-top:22px; background:#101c30; border:1px solid var(--line); border-radius:14px; }
@media(max-width:950px){.kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.dashboard-grid{grid-template-columns:1fr}}
@media(max-width:650px){.app-frame{display:block}.sidebar{width:100%;min-width:0;min-height:0;padding:14px 15px 10px;border-right:0;border-bottom:1px solid var(--line)}.brand{padding:0 3px 13px}.sidebar-foot,.nav-caption{display:none}.nav-list{flex-direction:row;overflow-x:auto;gap:4px}.nav-link{flex:0 0 auto;padding:8px 9px;font-size:11px}.main-area{padding:22px 14px 30px}.topline{margin-bottom:22px}.panel{padding:14px}.kpi-card{padding:13px}.kpi-value{font-size:25px}}
</style>
"""


def obtener_fuentes_disponibles() -> list[DefinicionFuente]:
    """Devuelve únicamente las fuentes implementadas en el registro real."""
    return [REGISTRO_FUENTES.obtener(fuente_id) for fuente_id in REGISTRO_FUENTES.ids]


def _formatear_duracion(duracion: object) -> str:
    """Presenta segundos cuando están disponibles o un texto de respaldo."""
    if isinstance(duracion, (int, float)) and not isinstance(duracion, bool):
        return f"{duracion:.1f} s"
    return "Duración no disponible"


def _registrar_diagnostico_terminal(
    fuente_id: str,
    diagnostico: DiagnosticoTecnicoFuente,
) -> None:
    """Print only allowlisted diagnostic fields and flush stderr immediately."""
    print(formatear_diagnostico_fuente(fuente_id, diagnostico), file=sys.stderr, flush=True)


def _notificar_resultado_busqueda(resultado: ResultadoBusqueda) -> None:
    """Notifica el estado final sin mezclar resultados fallidos y exitosos."""
    error_historial = getattr(resultado, "error_historial", None)

    if resultado.estado == "error":
        ui.notify(resultado.error or "La búsqueda ha fallado.", type="negative")
        if error_historial:
            ui.notify(error_historial, type="warning")
        return

    if error_historial:
        if resultado.error:
            ui.notify(resultado.error, type="negative")
        ui.notify(error_historial, type="warning")
        return

    if resultado.estado == "parcial":
        ui.notify(
            "Búsqueda parcial: algunas fuentes fallaron; se conservaron los resultados válidos.",
            type="warning",
        )
        ui.navigate.to("/")
        return

    if resultado.estado == "exito" and not resultado.error:
        ui.notify(
            "Búsqueda terminada. El dashboard consultará el almacenamiento actualizado.",
            type="positive",
        )
        ui.navigate.to("/")
        return

    ui.notify(
        resultado.error or "La búsqueda terminó con un estado no reconocido.",
        type="negative",
    )


def construir_modelo_dashboard(
    ofertas: list[dict[str, Any]] | None = None,
    *,
    demo: bool = False,
) -> dict[str, Any]:
    """Prepara datos reales consultando el almacén o datos demo bajo petición."""
    if demo:
        contenido = obtener_datos_demo()
        contenido["sources"] = [
            {"name": fuente.nombre, "kind": "Puede generar costes" if fuente.puede_tener_coste else "Sin coste de ejecución", "description": fuente.descripcion, "state": "Implementada"}
            for fuente in obtener_fuentes_disponibles()
        ]
        return contenido

    lista_ofertas = ofertas if ofertas is not None else consultar_ofertas()
    decisiones_personales = leer_decisiones()
    configuracion = cargar_configuracion() if lista_ofertas else None
    clasificacion = (
        filtrar_ofertas(lista_ofertas, configuracion)
        if configuracion is not None and lista_ofertas
        else {"relevantes": [], "pendientes_revision": [], "descartadas": []}
    )
    filas: list[dict[str, Any]] = []
    for categoria in ("relevantes", "pendientes_revision", "descartadas"):
        for registro in clasificacion[categoria]:
            oferta = registro["oferta"]
            filas.append({
                "id": str(oferta.get("source_id") or oferta.get("url") or len(filas)),
                "title": oferta.get("title") or "(sin título)",
                "company": oferta.get("company") or "(sin empresa)",
                "location": oferta.get("location") or "(sin ubicación)",
                "modality": oferta.get("modality") or "No indicada",
                "source": oferta.get("source") or "No indicada",
                "score": registro["puntuacion"],
                "category": categoria,
                "_seen": str(oferta.get("last_seen_at") or ""),
            })
    filas.sort(key=lambda fila: fila["_seen"], reverse=True)
    for fila in filas:
        fila.pop("_seen", None)
    fuentes = [
        {
            "name": fuente.nombre,
            "kind": "Puede generar costes" if fuente.puede_tener_coste else "Sin coste de ejecución",
            "description": fuente.descripcion,
            "state": "Implementada",
        }
        for fuente in obtener_fuentes_disponibles()
    ]
    ejecuciones = construir_modelo_historial()["executions"][:5]
    ejecuciones_dashboard = [
        {
            "source": ", ".join(item["selected_sources"]),
            "state": item["status"],
            "count": item["offers_obtained"],
            "duration": item["duration_seconds"],
            "when": item["started_at"],
            "sources": [
                {
                    "name": fuente["name"],
                    "state": fuente["status"],
                    "count": fuente["offer_count"],
                    "duration": fuente["duration_seconds"],
                    "error": fuente["error"],
                }
                for fuente in item["source_results"]
            ],
        }
        for item in ejecuciones
    ]
    metrics = [
        {"label": "Ofertas detectadas", "value": str(len(lista_ofertas)), "detail": "en almacenamiento", "tone": "blue"},
        {"label": "Ofertas relevantes", "value": str(len(clasificacion["relevantes"])), "detail": "según filtros actuales", "tone": "cyan"},
        {"label": "Pendientes de revisión", "value": str(len(clasificacion["pendientes_revision"])), "detail": "según filtros actuales", "tone": "amber"},
        {"label": "Interesantes para ti", "value": str(sum(buscar_decision(oferta, decisiones_personales)["decision"] == "interesante" for oferta in lista_ofertas)), "detail": "decisión personal", "tone": "violet"},
    ]
    return {
        "is_demo": False,
        "notice": "Datos leídos del almacenamiento local. La clasificación usa la configuración actual.",
        "metrics": metrics,
        "offers": filas[:10],
        "sources": fuentes,
        "runs": ejecuciones_dashboard,
        "pending_count": len(clasificacion["pendientes_revision"]),
    }


async def ejecutar_busqueda_desde_ui(
    fuentes: Sequence[str],
    *,
    confirm_run: bool,
    runner: Callable[..., ResultadoBusqueda] | None = None,
    io_bound: Callable[..., Any] | None = None,
    on_progress: Callable[[str, Mapping[str, Any]], None] | None = None,
    on_error: Callable[[str, DiagnosticoTecnicoFuente], None] | None = None,
) -> dict[str, Any]:
    """Lanza el servicio en un hilo de I/O y evita búsquedas concurrentes."""
    ids = tuple(fuentes)
    if not ids:
        return {"estado": "error", "mensaje": "Selecciona al menos una fuente."}
    try:
        definiciones = REGISTRO_FUENTES.validar_seleccion(ids)
    except (TypeError, ValueError) as error:
        return {"estado": "error", "mensaje": str(error)}
    requiere_confirmacion = any(
        fuente.requiere_confirmacion or fuente.puede_tener_coste
        for fuente in definiciones
    )
    if requiere_confirmacion and not confirm_run:
        return {
            "estado": "cancelada",
            "mensaje": "La fuente externa requiere confirmación explícita.",
        }
    if not _BUSQUEDA_LOCK.acquire(blocking=False):
        return {"estado": "ocupada", "mensaje": "Ya hay una búsqueda en curso."}

    funcion = runner or ejecutar_busqueda
    ejecutar_io = io_bound or run.io_bound
    try:
        resultado = await ejecutar_io(
            partial(
                funcion,
                fuentes=ids,
                confirm_run=confirm_run,
                notificar_ejecucion=on_progress,
                notificar_error=on_error,
            )
        )
        resumen = {
            "estado": resultado.estado,
            "mensaje": resultado.error,
            "error_historial": getattr(resultado, "error_historial", None),
            "resultado": resultado,
        }
        return resumen
    except Exception:
        return {"estado": "error", "mensaje": "Error inesperado al ejecutar la búsqueda."}
    finally:
        _BUSQUEDA_LOCK.release()


def _sidebar(active_key: str) -> None:
    with ui.element("aside").classes("sidebar"):
        with ui.row().classes("brand"):
            ui.label("JT").classes("brand-mark")
            with ui.column().classes("gap-0"):
                ui.label("Job-Tracker-Madrid").classes("brand-name")
                ui.label("LOCAL JOB INTELLIGENCE").classes("brand-sub")
        ui.label("WORKSPACE").classes("nav-caption")
        with ui.column().classes("nav-list"):
            for item in NAVIGATION:
                classes = "nav-link active" if item["key"] == active_key else "nav-link"
                ui.link(f"{item['marker']}   {item['label']}", item["path"]).classes(classes)
        with ui.column().classes("sidebar-foot"):
            ui.label("Entorno local · solo fuentes seleccionadas")


def _page_frame(
    active_key: str,
    heading: str,
    subtitle: str,
    content_builder: Callable[[], None],
    *,
    demo: bool = False,
) -> None:
    ui.add_head_html(_CSS)
    with ui.element("div").classes("app-frame"):
        _sidebar(active_key)
        with ui.element("main").classes("main-area"):
            with ui.column().classes("content-width"):
                with ui.row().classes("topline"):
                    ui.label("JOB SEARCH WORKSPACE").classes("eyebrow")
                    with ui.row().classes("mode-pill"):
                        ui.label("MODO DEMOSTRACIÓN" if demo else "DATOS LOCALES")
                with ui.row().classes("items-end justify-between w-full flex-wrap gap-4"):
                    with ui.column().classes("gap-0"):
                        ui.label(heading).classes("page-heading")
                        ui.label(subtitle).classes("page-subtitle")
                    if active_key == "dashboard" and not demo:
                        ui.button("Vista demo", on_click=lambda: ui.navigate.to("/demo")).props("outline color=blue-4 no-caps")
                    if active_key == "dashboard":
                        ui.button("Configurar fuentes", on_click=lambda: ui.navigate.to("/fuentes")).props("color=blue-5 no-caps")
                content_builder()


def _columnas_ofertas() -> list[dict[str, Any]]:
    return [
        {"name": "title", "label": "Puesto", "field": "title", "align": "left", "sortable": True},
        {"name": "company", "label": "Empresa", "field": "company", "align": "left", "sortable": True},
        {"name": "location", "label": "Ubicación", "field": "location", "align": "left"},
        {"name": "modality", "label": "Modalidad", "field": "modality", "align": "left"},
        {"name": "source", "label": "Fuente", "field": "source", "align": "left"},
        {"name": "score", "label": "Puntuación", "field": "score", "align": "right", "sortable": True},
    ]


def _mostrar_tabla(ofertas: list[dict[str, Any]]) -> None:
    if not ofertas:
        ui.label("Todavía no hay ofertas en el almacenamiento persistente.").classes("empty-state w-full")
        return
    with ui.element("div").classes("table-wrap w-full"):
        ui.table(columns=_columnas_ofertas(), rows=ofertas, row_key="id", pagination=10).props("dense wrap-cells").classes("w-full")


def _render_dashboard(*, demo: bool = False) -> None:
    if demo:
        modelo = construir_modelo_dashboard(demo=True)
    else:
        try:
            modelo = construir_modelo_dashboard()
        except (ConsultaOfertasError, ConfiguracionError, DecisionesOfertasError, ValueError):
            modelo = {
                "is_demo": False,
                "notice": "No se pudo consultar el almacenamiento o aplicar la configuración actual.",
                "metrics": [], "offers": [], "sources": [], "runs": [],
            }
    if not demo:
        ui.label(modelo["notice"]).classes("notice")
    else:
        ui.label(modelo["notice"]).classes("notice")
    with ui.element("div").classes("kpi-grid"):
        for metric in modelo["metrics"]:
            with ui.element("div").classes("kpi-card"):
                ui.label(metric["label"]).classes("kpi-label")
                ui.label(metric["value"]).classes("kpi-value")
                ui.label(metric["detail"]).classes("kpi-detail")
    with ui.element("div").classes("dashboard-grid"):
        with ui.element("section").classes("panel"):
            with ui.row().classes("panel-head"):
                with ui.column().classes("gap-0"):
                    ui.label("Ofertas recientes").classes("section-title")
                    ui.label("Puntuación calculada con los filtros actuales" if not demo else "Muestra ficticia, solo demostrativa").classes("section-subtitle")
                ui.link("Ver ofertas →", "/ofertas").classes("quiet-link")
            _mostrar_tabla(modelo["offers"])
        with ui.column().classes("gap-4 w-full"):
            with ui.element("section").classes("panel"):
                with ui.row().classes("panel-head"):
                    ui.label("Fuentes implementadas").classes("section-title")
                    ui.link("Configurar →", "/fuentes").classes("quiet-link")
                with ui.column().classes("source-list"):
                    for source in modelo["sources"]:
                        with ui.row().classes("source-row w-full"):
                            with ui.column().classes("gap-0"):
                                ui.label(source["name"]).classes("source-name")
                                ui.label(source.get("description") or source["kind"]).classes("source-kind")
                            ui.label(source["state"]).classes("state-label")
            with ui.element("section").classes("panel"):
                ui.label("Últimas ejecuciones").classes("section-title")
                ejecuciones = modelo["runs"]
                if not ejecuciones:
                    ui.label("No hay ejecuciones registradas.").classes("empty-state mt-3")
                else:
                    with ui.column().classes("activity-list mt-3"):
                        for ejecucion in ejecuciones:
                            with ui.row().classes("activity-row w-full"):
                                with ui.column().classes("gap-0"):
                                    ui.label(ejecucion["source"]).classes("activity-name")
                                    duracion = _formatear_duracion(ejecucion.get("duration"))
                                    ui.label(f"{ejecucion.get('when', 'Esta sesión')} · {ejecucion['state']} · {duracion}").classes("activity-meta")
                                if ejecucion.get("error"):
                                    ui.label(ejecucion["error"]).classes("text-orange-3 text-caption")
                                for fuente_resultado in ejecucion.get("sources", []):
                                    estado_fuente = (
                                        f"{fuente_resultado['name']}: {fuente_resultado['state']} · "
                                        f"{fuente_resultado['count']} ofertas · "
                                        f"{_formatear_duracion(fuente_resultado.get('duration'))}"
                                    )
                                    if fuente_resultado.get("error"):
                                        estado_fuente += f" · {fuente_resultado['error']}"
                                    ui.label(estado_fuente).classes("activity-meta")
                                ui.label(f"{ejecucion['count']} ofertas").classes("activity-count")
    ui.label("Las cifras proceden del almacenamiento local; no se simulan búsquedas.").classes("footer-note")


def _render_fuentes() -> None:
    fuentes = obtener_fuentes_disponibles()
    checkboxes: dict[str, Any] = {}
    estados: dict[str, Any] = {}
    for fuente in fuentes:
        with ui.element("section").classes("source-card w-full mb-3"):
            with ui.row().classes("items-center justify-between w-full flex-wrap"):
                with ui.column().classes("gap-0"):
                    ui.label(fuente.nombre).classes("source-name")
                    coste = "Puede generar costes externos" if fuente.puede_tener_coste else "No genera costes externos"
                    ui.label(f"ID: {fuente.fuente_id} · {coste}").classes("source-kind")
                checkboxes[fuente.fuente_id] = ui.checkbox("Seleccionar", value=False)
            ui.label(fuente.descripcion or "Adaptador implementado y disponible en el registro.").classes("section-subtitle")
            estados[fuente.fuente_id] = ui.label("No seleccionada").classes("state-label mt-2")

    progress = ui.spinner(size="lg", color="cyan")
    progress.set_visibility(False)
    estado_general = ui.label("").classes("notice mt-4")
    resultados_fuentes = ui.column().classes("w-full gap-2")
    boton = ui.button("Iniciar búsqueda", color="blue-5").props("no-caps")
    with ui.dialog() as dialog, ui.card().classes("bg-slate-900 text-white"):
        ui.label("Confirmación de servicio externo").classes("text-lg font-semibold")
        ui.label(
            "Las fuentes facturables seleccionadas usan servicios externos y pueden generar costes. "
            "La búsqueda solo comenzará si confirmas ahora."
        ).classes("text-sm text-slate-300")
        with ui.row().classes("justify-end w-full"):
            ui.button("Cancelar", on_click=lambda: dialog.submit(False)).props("flat no-caps")
            ui.button("Confirmar y ejecutar", on_click=lambda: dialog.submit(True)).props("color=blue-5 no-caps")

    async def iniciar() -> None:
        seleccion = [fuente_id for fuente_id, checkbox in checkboxes.items() if checkbox.value]
        if not seleccion:
            ui.notify("Selecciona al menos una fuente.", type="warning")
            return
        definiciones = [REGISTRO_FUENTES.obtener(fuente_id) for fuente_id in seleccion]
        requiere_confirmacion = any(
            fuente.requiere_confirmacion or fuente.puede_tener_coste
            for fuente in definiciones
        )
        confirmada = False
        if requiere_confirmacion:
            confirmada = bool(await dialog)
            if not confirmada:
                ui.notify("Búsqueda cancelada; no se llamó a ninguna fuente.", type="info")
                return

        boton.disable()
        progress.set_visibility(True)
        estado_general.set_text(f"Ejecutando fuentes seleccionadas: {', '.join(seleccion)}")
        resultados_fuentes.clear()
        for fuente_id in seleccion:
            estados[fuente_id].set_text("Seleccionada · esperando resultado")
        loop = asyncio.get_running_loop()

        def notificar(fuente_id: str, metadatos: Mapping[str, Any]) -> None:
            run_id = metadatos.get("run_id")
            loop.call_soon_threadsafe(
                estados[fuente_id].set_text,
                f"Extracción terminada · Run {run_id} · procesamiento pendiente" if run_id else "Extracción terminada · procesamiento pendiente",
            )

        try:
            respuesta = await ejecutar_busqueda_desde_ui(
                seleccion,
                confirm_run=confirmada,
                on_progress=notificar,
                on_error=_registrar_diagnostico_terminal,
            )
            resultado = respuesta.get("resultado")
            if resultado is None:
                estado_general.set_text(respuesta.get("mensaje", "La búsqueda no se ejecutó."))
                ui.notify(respuesta.get("mensaje", "No se pudo iniciar la búsqueda."), type="negative")
                return
            estado_general.set_text(
                f"Búsqueda {resultado.estado}. Nuevas: {len(resultado.nuevas_ofertas)} · "
                f"Actualizadas: {len(resultado.ofertas_actualizadas)}"
            )
            with resultados_fuentes:
                for fuente in resultado.resultados_fuentes:
                    detalle = f"{fuente.estado} · {fuente.cantidad} ofertas · {fuente.duracion_segundos:.1f} s"
                    if fuente.error:
                        detalle += f" · {fuente.error}"
                    ui.label(f"{fuente.nombre}: {detalle}").classes("notice")
                    estados[fuente.fuente_id].set_text(fuente.estado)
            _notificar_resultado_busqueda(resultado)
        finally:
            progress.set_visibility(False)
            boton.enable()

    boton.on_click(iniciar)


def _render_ofertas() -> None:
    try:
        ofertas = consultar_ofertas()
        config = cargar_configuracion() if ofertas else {}
        decisiones = leer_decisiones()
        filas = construir_filas_explorador(ofertas, config, decisiones) if ofertas else []
    except (ConsultaOfertasError, ConfiguracionError, DecisionesOfertasError, ValueError) as error:
        ui.label(f"No se pudieron cargar las ofertas: {error}").classes("notice")
        return

    fuentes = opciones_filtro(filas, "source")
    modalidades = opciones_filtro(filas, "modality")
    with ui.element("section").classes("panel w-full mb-4"):
        with ui.row().classes("w-full items-end flex-wrap gap-3"):
            busqueda = ui.input("Buscar puesto, empresa, ubicación o requisitos").props("clearable").classes("grow min-w-[260px]")
            filtro_fuente = ui.select(
                options={"": "Todas las fuentes", **{valor: valor for valor in fuentes}},
                value="", label="Fuente",
            ).classes("min-w-[180px]")
            filtro_clasificacion = ui.select(
                options={"": "Todas las clasificaciones", **CLASIFICACIONES},
                value="", label="Clasificación automática",
            ).classes("min-w-[210px]")
            filtro_modalidad = ui.select(
                options={"": "Todas las modalidades", **{valor: valor for valor in modalidades}},
                value="", label="Modalidad",
            ).classes("min-w-[170px]")
            filtro_decision = ui.select(
                options={"": "Todas las decisiones", **DECISIONES},
                value="", label="Decisión personal",
            ).classes("min-w-[190px]")
            orden = ui.select(
                options={
                    "puntuacion": "Puntuación",
                    "fecha_deteccion": "Fecha de detección",
                    "empresa": "Empresa",
                },
                value="puntuacion", label="Ordenar por",
            ).classes("min-w-[180px]")
            limpiar = ui.button("Limpiar filtros").props("outline no-caps")

    conteo = ui.label("").classes("section-subtitle mb-2")
    tabla_contenedor = ui.column().classes("w-full")
    detalle_contenedor = ui.column().classes("w-full mt-4")
    filas_por_id = {fila["id"]: fila for fila in filas}

    def render_detalle(fila: dict[str, Any]) -> None:
        detalle_contenedor.clear()
        with detalle_contenedor:
            with ui.element("section").classes("panel w-full"):
                with ui.row().classes("w-full items-start justify-between flex-wrap gap-3"):
                    with ui.column().classes("gap-1"):
                        ui.label(fila["title"]).classes("section-title text-lg")
                        ui.label(f"{fila['company']} · {fila['location']}").classes("section-subtitle")
                    if fila.get("safe_url"):
                        ui.link("Abrir oferta original ↗", fila["safe_url"], new_tab=True).props(
                            "rel=noopener noreferrer"
                        ).classes("text-blue-3")
                    else:
                        ui.label("Enlace original no válido o no disponible").classes("section-subtitle")
                ui.separator().classes("my-3")
                with ui.row().classes("w-full flex-wrap gap-x-8 gap-y-3"):
                    for etiqueta, valor in (
                        ("Fuente", fila["source"]),
                        ("Modalidad", fila["modality"]),
                        ("Salario", fila["salary"]),
                        ("Experiencia", fila["experience"]),
                        ("Puntuación", str(fila["score"])),
                        ("Clasificación automática", fila["classification"]),
                        ("Primera detección", str(fila.get("first_seen_at") or "No indicada")),
                        ("Última detección", str(fila.get("last_seen_at") or "No indicada")),
                    ):
                        with ui.column().classes("gap-0"):
                            ui.label(etiqueta).classes("source-kind")
                            ui.label(valor).classes("text-sm")
                ui.label("Requisitos").classes("section-title mt-4")
                ui.label(fila.get("requirements") or "La fuente no proporcionó requisitos.").classes("text-sm whitespace-pre-wrap")
                ui.separator().classes("my-3")
                ui.label("Decisión personal · independiente de la clasificación automática").classes("section-title")
                with ui.row().classes("w-full items-end flex-wrap gap-3 mt-2"):
                    decision_input = ui.select(
                        options=DECISIONES,
                        value=fila["personal_decision"],
                        label="Decisión",
                    ).classes("min-w-[220px]")
                    notes_input = ui.textarea("Notas personales", value=fila["notes"]).props(
                        "autogrow"
                    ).classes("grow min-w-[260px]")
                    guardar = ui.button("Guardar decisión", color="blue-5").props("no-caps")

                def guardar_cambios() -> None:
                    try:
                        valor_guardado = guardar_decision(
                            fila["offer"], decision_input.value, notes_input.value
                        )
                    except DecisionesOfertasError as error:
                        ui.notify(str(error), type="negative")
                        return
                    fila["personal_decision"] = valor_guardado["decision"]
                    fila["personal_decision_label"] = DECISIONES[valor_guardado["decision"]]
                    fila["notes"] = valor_guardado["notes"]
                    ui.notify("Decisión personal guardada.", type="positive")
                    aplicar_filtros()
                    render_detalle(fila)

                guardar.on_click(guardar_cambios)

    def seleccionar_fila(evento: Any) -> None:
        if evento.selection:
            seleccionada = filas_por_id.get(evento.selection[0].get("id"))
            if seleccionada:
                render_detalle(seleccionada)

    def aplicar_filtros() -> None:
        resultado = filtrar_y_ordenar_ofertas(
            filas,
            texto=busqueda.value or "",
            fuente=filtro_fuente.value or "",
            clasificacion=filtro_clasificacion.value or "",
            modalidad=filtro_modalidad.value or "",
            decision=filtro_decision.value or "",
            orden=orden.value or "puntuacion",
        )
        conteo.set_text(f"{len(resultado)} ofertas · clasificación automática y decisión personal separadas")
        tabla_contenedor.clear()
        detalle_contenedor.clear()
        if not resultado:
            with tabla_contenedor:
                ui.label("No hay ofertas que coincidan con los filtros. Prueba a limpiarlos o cambiarlos.").classes("empty-state w-full")
            return
        proyeccion = [
            {campo: fila[campo] for campo in (
                "id", "title", "company", "location", "modality", "source", "salary",
                "experience", "score", "classification", "personal_decision_label", "safe_url",
            )}
            for fila in resultado
        ]
        filas_por_id.clear()
        filas_por_id.update({fila["id"]: fila for fila in resultado})
        with tabla_contenedor:
            with ui.element("div").classes("table-wrap w-full"):
                tabla = ui.table(
                    columns=[
                        {"name": "title", "label": "Puesto", "field": "title", "sortable": True},
                        {"name": "company", "label": "Empresa", "field": "company", "sortable": True},
                        {"name": "location", "label": "Ubicación", "field": "location"},
                        {"name": "modality", "label": "Modalidad", "field": "modality"},
                        {"name": "source", "label": "Fuente", "field": "source"},
                        {"name": "salary", "label": "Salario", "field": "salary"},
                        {"name": "experience", "label": "Experiencia", "field": "experience"},
                        {"name": "score", "label": "Puntuación", "field": "score", "sortable": True},
                        {"name": "classification", "label": "Clasificación", "field": "classification"},
                        {"name": "personal_decision_label", "label": "Decisión personal", "field": "personal_decision_label"},
                        {"name": "action", "label": "Acciones", "field": "safe_url"},
                    ],
                    rows=proyeccion,
                    row_key="id",
                    selection="single",
                    on_select=seleccionar_fila,
                    pagination=10,
                ).props("dense wrap-cells")
                tabla.add_slot("body-cell-action", """
                    <q-td :props="props">
                      <q-btn flat dense color="cyan-4" label="Ver" @click.stop="$parent.$emit('selection', {added:true, rows:[props.row], keys:[props.row.id]})" />
                      <q-btn v-if="props.value" flat dense color="blue-4" label="Abrir" :href="props.value" target="_blank" rel="noopener noreferrer" @click.stop />
                      <span v-else class="text-grey-6">—</span>
                    </q-td>
                """)

    for control in (busqueda, filtro_fuente, filtro_clasificacion, filtro_modalidad, filtro_decision, orden):
        control.on_value_change(lambda _: aplicar_filtros())

    def limpiar_filtros() -> None:
        busqueda.value = ""
        filtro_fuente.value = ""
        filtro_clasificacion.value = ""
        filtro_modalidad.value = ""
        filtro_decision.value = ""
        orden.value = "puntuacion"
        aplicar_filtros()

    limpiar.on_click(limpiar_filtros)
    aplicar_filtros()


def construir_modelo_historial(ejecuciones: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Prepara ejecuciones persistidas para la vista y permite probarla sin UI."""
    registros = ejecuciones if ejecuciones is not None else consultar_ejecuciones()
    return {"executions": [dict(item) for item in reversed(registros)]}


def _render_historial() -> None:
    try:
        ejecuciones = construir_modelo_historial()["executions"]
    except HistorialEjecucionesError as error:
        ui.label(f"No se pudo leer el historial de ejecuciones: {error}").classes("notice")
        return
    if not ejecuciones:
        ui.label("Todavía no hay ejecuciones registradas.").classes("empty-state w-full")
        return

    detalle = ui.column().classes("w-full mt-4")

    def mostrar_detalle(ejecucion: dict[str, Any]) -> None:
        detalle.clear()
        with detalle:
            with ui.element("section").classes("panel w-full"):
                ui.label("Detalle de ejecución").classes("section-title")
                ui.label(
                    f"ID {ejecucion['execution_id']} · {ejecucion['status']} · "
                    f"{ejecucion['duration_seconds']:.1f} s"
                ).classes("section-subtitle")
                ui.label(
                    f"Ofertas obtenidas: {ejecucion['offers_obtained']} · "
                    f"Nuevas: {ejecucion['new_offers']} · "
                    f"Actualizadas: {ejecucion['updated_offers']} · "
                    f"Duplicados confirmados: {ejecucion['confirmed_duplicates']} · "
                    f"Grupos posibles: {ejecucion['possible_duplicate_groups']}"
                ).classes("activity-meta mt-2")
                ui.label("Resultado por fuente").classes("section-title mt-4")
                for fuente in ejecucion["source_results"]:
                    ui.label(
                        f"{fuente['name']} ({fuente['source_id']}): {fuente['status']} · "
                        f"{fuente['offer_count']} ofertas · {fuente['duration_seconds']:.1f} s"
                    ).classes("activity-meta")
                    if fuente.get("error"):
                        ui.label(fuente["error"]).classes("text-orange-3 text-caption")
                if ejecucion.get("excel_export") is not None:
                    excel = ejecucion["excel_export"]
                    ui.label(f"Exportación Excel: {excel['status']}").classes("activity-meta mt-3")
                    if excel.get("error"):
                        ui.label(excel["error"]).classes("text-orange-3 text-caption")

    ui.label("Ejecuciones persistidas en este dispositivo").classes("section-title")
    with ui.column().classes("activity-list mt-3"):
        for ejecucion in ejecuciones:
            fuentes = ", ".join(ejecucion["selected_sources"])
            with ui.row().classes("activity-row w-full flex-wrap"):
                with ui.column().classes("gap-0 grow"):
                    ui.label(fuentes or "Sin fuentes").classes("activity-name")
                    ui.label(
                        f"{ejecucion['started_at']} · {ejecucion['status']} · "
                        f"{ejecucion['offers_obtained']} ofertas · {ejecucion['duration_seconds']:.1f} s"
                    ).classes("activity-meta")
                ui.button(
                    "Ver detalle",
                    on_click=lambda item=ejecucion: mostrar_detalle(item),
                ).props("flat color=cyan-4 no-caps")


def build_ui() -> None:
    """Registra las páginas sin iniciar el servidor."""
    @ui.page("/", title=APP_TITLE)
    def dashboard_page() -> None:
        _page_frame("dashboard", "Local Job Intelligence", "Ofertas persistidas y fuentes seleccionables.", _render_dashboard)

    @ui.page("/demo", title=f"Demostración · {APP_TITLE}")
    def demo_page() -> None:
        _page_frame("dashboard", "Local Job Intelligence", "Vista explícita de demostración con datos ficticios.", partial(_render_dashboard, demo=True), demo=True)

    @ui.page("/ofertas", title=f"Ofertas · {APP_TITLE}")
    def offers_page() -> None:
        _page_frame("ofertas", "Ofertas", "Clasificación de los registros persistidos con los filtros actuales.", _render_ofertas)

    @ui.page("/fuentes", title=f"Fuentes · {APP_TITLE}")
    def sources_page() -> None:
        _page_frame("fuentes", "Fuentes", "Selecciona individualmente los adaptadores implementados.", _render_fuentes)

    @ui.page("/historial", title=f"Historial · {APP_TITLE}")
    def history_page() -> None:
        _page_frame("historial", "Historial", "Ejecuciones completas conservadas entre reinicios.", _render_historial)


def dashboard_view_model(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compatibilidad de pruebas: valida un modelo explícitamente demo o real."""
    content = data if data is not None else construir_modelo_dashboard()
    if "metrics" not in content or "offers" not in content or "sources" not in content or "runs" not in content:
        raise ValueError("Faltan secciones requeridas en los datos del dashboard.")
    return content
