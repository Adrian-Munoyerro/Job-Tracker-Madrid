"""Interfaz NiceGUI conectada al servicio de búsqueda y a consultas de lectura."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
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
    leer_decisiones,
)
from scripts.configuracion_excel import (
    ConfiguracionExcelError,
    cargar_configuracion_excel,
    guardar_configuracion_excel,
)
from scripts.credenciales_apify import (
    CredencialesApifyError,
    eliminar_token_apify,
    guardar_token_apify,
    obtener_estado_credencial_apify,
)
from scripts.filtrar_ofertas import filtrar_ofertas
from scripts.fuentes.registro import REGISTRO_FUENTES, DefinicionFuente
from scripts.fuentes.diagnosticos import DiagnosticoTecnicoFuente, formatear_diagnostico_fuente
from scripts.historial_ejecuciones import HistorialEjecucionesError, consultar_ejecuciones
from scripts.perfil_busqueda import (
    LIMITES_UI,
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    guardar_limite_resultados,
)
from scripts.servicios.busqueda import ResultadoBusqueda, ejecutar_busqueda
from scripts.sincronizar_excel import (
    guardar_y_sincronizar_decision,
    reintentar_sincronizacion_excel,
    sincronizar_excel_despues_busqueda,
)
from scripts.web.demo_data import obtener_datos_demo
from scripts.web.explorador_ofertas import (
    CLASIFICACIONES,
    DECISIONES,
    ESTADOS_CANDIDATURA as OPCIONES_ESTADO_CANDIDATURA,
    construir_filas_explorador,
    filtrar_y_ordenar_ofertas,
    opciones_filtro,
    validar_enlace_externo,
)

INTENCIONES_PERSONALES_EXCEL = {
    "preserve": "Conservar Excel",
    "set": "Establecer desde JSON",
    "clear": "Borrar explícitamente",
}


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
.page-dashboard .topline { margin-bottom:20px; }
.page-dashboard .page-heading { font-size:clamp(31px,3.4vw,40px); letter-spacing:-.035em; }
.page-dashboard .page-subtitle { max-width:58rem; font-size:14px; line-height:1.55; }
.page-dashboard .dashboard-heading-row { margin:0 0 23px; padding-bottom:21px; border-bottom:1px solid var(--line); }
.page-dashboard .dashboard-kpi-grid { gap:15px; margin-bottom:20px; }
.page-dashboard .dashboard-kpi-card { --kpi-accent:#4f9bf8; display:flex; flex-direction:column; justify-content:center; min-height:130px; padding:19px 20px; background:#101b2c; border-left:2px solid var(--kpi-accent); }
.page-dashboard .dashboard-kpi-card:nth-child(even) { --kpi-accent:#48cbd8; }
.page-dashboard .kpi-label { color:#b5c4d8; font-size:12px; line-height:1.4; }
.page-dashboard .kpi-value { margin-top:8px; color:#f0f6ff; font-size:34px; line-height:1.1; font-variant-numeric:tabular-nums; }
.page-dashboard .kpi-detail { margin-top:7px; color:#9eafc5; font-size:11px; line-height:1.4; }
.page-dashboard .dashboard-grid { grid-template-columns:minmax(0,1.7fr) minmax(300px,.9fr); gap:18px; }
.page-dashboard .dashboard-panel { padding:20px; background:#0f1b2c; border-color:rgba(156,180,214,.16); }
.page-dashboard .dashboard-offers-panel { border-top:2px solid rgba(79,155,248,.55); }
.page-dashboard .dashboard-sources-panel,.page-dashboard .dashboard-runs-panel { border-top:2px solid rgba(72,203,216,.38); }
.page-dashboard .dashboard-panel .section-title { font-size:15px; }
.page-dashboard .dashboard-panel .section-subtitle { color:#a0b1c8; font-size:12px; line-height:1.45; }
.page-dashboard .quiet-link { color:#7bdde6!important; font-size:12px; font-weight:650; text-decoration:none!important; white-space:nowrap; }
.page-dashboard .quiet-link:hover { color:#c0f7fa!important; text-decoration:underline!important; text-underline-offset:3px; }
.page-dashboard .quiet-link:focus-visible { outline:2px solid #7bdde6; outline-offset:3px; border-radius:3px; }
.page-dashboard .dashboard-table-wrap { overflow-x:auto; border-radius:11px; }
.page-dashboard .dashboard-table .q-table { min-width:680px; width:100%; table-layout:fixed; }
.page-dashboard .dashboard-table .q-table thead th { padding:10px 9px; color:#a8bad1; font-size:10px; }
.page-dashboard .dashboard-table .q-table tbody td { padding:10px 9px; color:#e1eaf7; font-size:12px; line-height:1.4; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(1),.page-dashboard .dashboard-table .q-table tbody td:nth-child(1) { width:27%; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(2),.page-dashboard .dashboard-table .q-table tbody td:nth-child(2) { width:19%; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(3),.page-dashboard .dashboard-table .q-table tbody td:nth-child(3) { width:15%; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(4),.page-dashboard .dashboard-table .q-table tbody td:nth-child(4) { width:14%; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(5),.page-dashboard .dashboard-table .q-table tbody td:nth-child(5) { width:16%; }
.page-dashboard .dashboard-table .q-table thead th:nth-child(6),.page-dashboard .dashboard-table .q-table tbody td:nth-child(6) { width:9%; text-align:right; }
.page-dashboard .dashboard-table .q-table tbody tr:hover { background:rgba(91,148,225,.07); }
.page-dashboard .dashboard-empty { min-height:150px; display:grid; place-items:center; padding:26px; color:#b3c3d7; background:rgba(10,20,35,.34); }
.page-dashboard .dashboard-source-row,.page-dashboard .dashboard-run-row { padding:12px; border-color:rgba(156,180,214,.13); background:rgba(7,16,29,.22); }
.page-dashboard .dashboard-source-row .source-name,.page-dashboard .dashboard-run-row .activity-name { font-size:13px; }
.page-dashboard .dashboard-source-row .source-kind,.page-dashboard .dashboard-run-row .activity-meta { color:#a2b3c9; font-size:11px; line-height:1.45; }
.page-dashboard .dashboard-source-state,.page-dashboard .dashboard-run-badge { display:inline-flex; align-items:center; border:1px solid rgba(72,203,216,.27); border-radius:999px; padding:5px 9px; color:#8de3e8; background:rgba(56,217,230,.07); font-size:10px; font-weight:650; line-height:1.2; white-space:nowrap; }
.page-dashboard .dashboard-status-partial { border-color:rgba(226,190,116,.3); color:#e8ca8d; background:rgba(226,190,116,.07); }
.page-dashboard .dashboard-status-failed { border-color:rgba(244,150,127,.3); color:#f0ad9b; background:rgba(244,150,127,.07); }
.page-dashboard .dashboard-status-neutral { border-color:rgba(156,180,214,.2); color:#bdc9d8; background:rgba(156,180,214,.06); }
.page-dashboard .dashboard-run-head { align-items:center; flex-wrap:wrap; gap:8px; }
.page-dashboard .dashboard-run-count { color:#eaf3ff; font-size:13px; font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
.page-dashboard .dashboard-run-source-result { padding-left:10px; border-left:2px solid rgba(156,180,214,.18); }
.page-dashboard .dashboard-error { color:#f0ad9b; font-size:11px; line-height:1.45; }
@media(max-width:950px){.page-dashboard .dashboard-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:650px){.page-dashboard .dashboard-heading-row{margin-bottom:18px;padding-bottom:17px}.page-dashboard .dashboard-panel{padding:15px}.page-dashboard .dashboard-kpi-card{min-height:124px;padding:14px}.page-dashboard .kpi-value{font-size:27px}.page-dashboard .dashboard-run-row{align-items:flex-start;flex-wrap:wrap}}
.page-ofertas .topline { margin-bottom:16px; }
.page-ofertas .page-heading { font-size:clamp(30px,3.2vw,38px); }
.page-ofertas .page-subtitle { max-width:60rem; font-size:14px; line-height:1.55; }
.page-ofertas .offers-heading-row { margin-bottom:22px; padding-bottom:20px; border-bottom:1px solid var(--line); }
.page-ofertas .offers-filters-panel { padding:19px; margin-bottom:15px; border-color:rgba(156,180,214,.17); background:#0f1b2c; }
.page-ofertas .offers-filter-heading { margin-bottom:15px; }
.page-ofertas .offers-filter-title { color:#e8f0fc; font-size:15px; font-weight:680; }
.page-ofertas .offers-filter-description { color:#a2b3c9; font-size:12px; line-height:1.45; margin-top:4px; }
.page-ofertas .offers-filter-group { display:grid; gap:8px; }
.page-ofertas .offers-filter-group + .offers-filter-group { margin-top:14px; padding-top:14px; border-top:1px solid var(--line); }
.page-ofertas .offers-filter-group-label { color:#b9c9dd; font-size:11px; font-weight:650; letter-spacing:.04em; }
.page-ofertas .offers-filter-primary { display:grid; grid-template-columns:minmax(260px,1.6fr) repeat(2,minmax(170px,1fr)); gap:11px; align-items:end; }
.page-ofertas .offers-filter-secondary { display:grid; grid-template-columns:repeat(3,minmax(155px,1fr)) minmax(130px,.7fr); gap:11px; align-items:end; }
.page-ofertas .offers-filter-control { min-width:0; width:100%; }
.page-ofertas .offers-filter-clear { min-height:40px; }
.page-ofertas .offers-results-bar { margin:0 0 9px; }
.page-ofertas .offers-results-count { color:#c1cfe1; font-size:12px; }
.page-ofertas .offers-active-filters { display:inline-flex; color:#87dce5; border:1px solid rgba(72,203,216,.22); border-radius:999px; padding:5px 9px; background:rgba(56,217,230,.05); font-size:10px; }
.page-ofertas .offers-table-container { min-width:0; }
.page-ofertas .offers-table-wrap { overflow:auto; max-width:100%; border-radius:11px; }
.page-ofertas .offers-table .q-table { min-width:1040px; width:100%; table-layout:fixed; }
.page-ofertas .offers-table .q-table thead th { padding:10px 9px; color:#a8bad1; font-size:10px; }
.page-ofertas .offers-table .q-table tbody td { padding:9px; color:#e1eaf7; font-size:11px; line-height:1.4; }
.page-ofertas .offers-table .q-table thead th:nth-child(1),.page-ofertas .offers-table .q-table tbody td:nth-child(1) { width:16%; }
.page-ofertas .offers-table .q-table thead th:nth-child(2),.page-ofertas .offers-table .q-table tbody td:nth-child(2) { width:12%; }
.page-ofertas .offers-table .q-table thead th:nth-child(3),.page-ofertas .offers-table .q-table tbody td:nth-child(3) { width:9%; }
.page-ofertas .offers-table .q-table thead th:nth-child(4),.page-ofertas .offers-table .q-table tbody td:nth-child(4) { width:8%; }
.page-ofertas .offers-table .q-table thead th:nth-child(5),.page-ofertas .offers-table .q-table tbody td:nth-child(5) { width:8%; }
.page-ofertas .offers-table .q-table thead th:nth-child(6),.page-ofertas .offers-table .q-table tbody td:nth-child(6) { width:8%; }
.page-ofertas .offers-table .q-table thead th:nth-child(7),.page-ofertas .offers-table .q-table tbody td:nth-child(7) { width:7%; }
.page-ofertas .offers-table .q-table thead th:nth-child(8),.page-ofertas .offers-table .q-table tbody td:nth-child(8) { width:5%; text-align:right; }
.page-ofertas .offers-table .q-table thead th:nth-child(9),.page-ofertas .offers-table .q-table tbody td:nth-child(9) { width:9%; }
.page-ofertas .offers-table .q-table thead th:nth-child(10),.page-ofertas .offers-table .q-table tbody td:nth-child(10) { width:10%; }
.page-ofertas .offers-table .q-table thead th:nth-child(11),.page-ofertas .offers-table .q-table tbody td:nth-child(11) { width:8%; }
.page-ofertas .offers-table .q-table tbody tr:hover { background:rgba(91,148,225,.07); }
.page-ofertas .offer-title-cell { color:#eff5ff; font-size:12px; font-weight:650; line-height:1.4; }
.page-ofertas .offer-company-cell { color:#bdcbe0; font-weight:560; }
.page-ofertas .offer-badge { display:inline-block; max-width:100%; border:1px solid rgba(156,180,214,.19); border-radius:999px; padding:4px 7px; color:#c6d4e7; background:rgba(156,180,214,.06); font-size:10px; line-height:1.25; white-space:normal; }
.page-ofertas .offer-badge--relevant { color:#8ce5e8; border-color:rgba(72,203,216,.24); background:rgba(56,217,230,.07); }
.page-ofertas .offer-badge--pending { color:#e8ca8d; border-color:rgba(226,190,116,.25); background:rgba(226,190,116,.06); }
.page-ofertas .offer-badge--discarded { color:#bac5d4; border-color:rgba(156,180,214,.17); background:rgba(156,180,214,.045); }
.page-ofertas .offer-badge--personal { color:#9fc7ff; border-color:rgba(79,155,248,.22); background:rgba(79,155,248,.07); }
.page-ofertas .offers-table .q-table tbody td:last-child { white-space:nowrap!important; background:#101b2c; }
.page-ofertas .offers-table .q-table thead th:last-child,.page-ofertas .offers-table .q-table tbody td:last-child { position:sticky; right:0; z-index:1; box-shadow:-8px 0 12px -12px rgba(0,0,0,.9); }
.page-ofertas .offers-table .q-table thead th:last-child { z-index:2; background:#101b2c; }
.page-ofertas .offers-table .q-table tbody tr.selected td { background:rgba(79,155,248,.09); }
.page-ofertas .offers-table .q-table tbody td:last-child .q-btn { min-height:28px; padding:3px 5px; font-size:10px; }
.page-ofertas .offers-empty { min-height:165px; display:grid; place-items:center; padding:28px; color:#b4c4d8; background:rgba(10,20,35,.32); text-align:center; line-height:1.55; }
.page-ofertas .offers-detail-container { min-width:0; }
.page-ofertas .offers-detail-card { padding:22px; background:#0f1b2c; border-color:rgba(156,180,214,.17); }
.page-ofertas .offers-detail-heading { min-width:0; }
.page-ofertas .offers-detail-title { color:#f0f6ff; font-size:21px; font-weight:700; line-height:1.3; overflow-wrap:anywhere; }
.page-ofertas .offers-detail-subtitle { color:#a7b8cf; font-size:13px; margin-top:6px; }
.page-ofertas .offers-external-link { color:#83dce7!important; font-size:12px; font-weight:650; text-decoration:none!important; }
.page-ofertas .offers-external-link:hover { color:#c2f5f7!important; text-decoration:underline!important; text-underline-offset:3px; }
.page-ofertas .offers-external-link:focus-visible { outline:2px solid #7bdde6; outline-offset:3px; border-radius:3px; }
.page-ofertas .offers-meta-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
.page-ofertas .offers-meta-item { min-width:0; padding:11px 12px; border:1px solid rgba(156,180,214,.1); border-radius:10px; background:rgba(7,16,29,.2); }
.page-ofertas .offers-meta-label { color:#9eafc5; font-size:10px; line-height:1.4; }
.page-ofertas .offers-meta-value { color:#e1eaf7; font-size:12px; line-height:1.45; margin-top:4px; overflow-wrap:anywhere; }
.page-ofertas .offers-detail-block { margin-top:17px; padding:16px; border:1px solid rgba(156,180,214,.12); border-radius:12px; background:rgba(7,16,29,.2); }
.page-ofertas .offers-detail-block-title { color:#e6eefb; font-size:14px; font-weight:680; }
.page-ofertas .offers-detail-help { color:#a7b6ca; font-size:11px; line-height:1.5; margin-top:5px; }
.page-ofertas .offers-requirements { color:#d0dbea; font-size:12px; line-height:1.65; overflow-wrap:anywhere; }
.page-ofertas .offers-personal-grid { display:grid; grid-template-columns:minmax(0,.85fr) minmax(0,1.15fr); gap:14px; margin-top:14px; }
.page-ofertas .offers-personal-grid .offers-detail-block { margin-top:0; }
.page-ofertas .offers-control-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin-top:12px; align-items:start; }
.page-ofertas .offers-control-note { color:#aabbd0; font-size:10px; line-height:1.45; margin-top:6px; }
.page-ofertas .offers-note-control { min-height:100px; }
.page-ofertas .offers-detail-actions { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; margin-top:15px; }
.page-ofertas .offers-sync-status { color:#a9bacf; font-size:11px; line-height:1.45; }
.page-ofertas .offers-sync-pending { color:#e8ca8d; }
@media(max-width:950px){.page-ofertas .offers-filter-primary{grid-template-columns:repeat(2,minmax(0,1fr))}.page-ofertas .offers-filter-primary .offers-search-control{grid-column:1/-1}.page-ofertas .offers-filter-secondary{grid-template-columns:repeat(2,minmax(0,1fr))}.page-ofertas .offers-meta-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.page-ofertas .offers-personal-grid{grid-template-columns:1fr}}
@media(max-width:650px){.page-ofertas .offers-heading-row{margin-bottom:17px;padding-bottom:16px}.page-ofertas .offers-filters-panel,.page-ofertas .offers-detail-card{padding:14px}.page-ofertas .offers-filter-primary,.page-ofertas .offers-filter-secondary{grid-template-columns:minmax(0,1fr)}.page-ofertas .offers-filter-primary .offers-search-control{grid-column:auto}.page-ofertas .offers-filter-control,.page-ofertas .offers-filter-clear{min-height:42px}.page-ofertas .offers-meta-grid{grid-template-columns:minmax(0,1fr)}.page-ofertas .offers-control-grid{grid-template-columns:minmax(0,1fr)}.page-ofertas .offers-table .q-table{min-width:980px}.page-ofertas .offers-detail-title{font-size:18px}.page-ofertas .offers-detail-block{padding:13px}}
.page-fuentes .topline { margin-bottom:16px; }
.page-fuentes .page-heading { font-size:clamp(30px,3.2vw,38px); }
.page-fuentes .page-subtitle { max-width:58rem; font-size:14px; line-height:1.55; }
.page-fuentes .sources-heading-row { margin-bottom:22px; padding-bottom:20px; border-bottom:1px solid var(--line); }
.page-fuentes .sources-profile-panel { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; padding:15px 18px; margin-bottom:16px; border-color:rgba(72,203,216,.16); background:#0f1b2c; }
.page-fuentes .sources-profile-title { color:#e3edf9; font-size:12px; font-weight:650; }
.page-fuentes .sources-profile-detail { color:#a6b7cc; font-size:11px; line-height:1.45; margin-top:3px; }
.page-fuentes .sources-profile-limit { display:inline-flex; border:1px solid rgba(79,155,248,.25); border-radius:999px; padding:7px 11px; color:#b8d4fa; background:rgba(79,155,248,.07); font-size:11px; font-weight:650; }
.page-fuentes .sources-selection-summary { color:#b9c9dd; font-size:11px; }
.page-fuentes .sources-card-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:13px; }
.page-fuentes .sources-card { min-width:0; margin:0; padding:17px; background:#101b2c; border-color:rgba(156,180,214,.14); border-left:2px solid rgba(72,203,216,.48); }
.page-fuentes .sources-card-local { border-left-color:rgba(79,155,248,.62); }
.page-fuentes .sources-card-head { align-items:flex-start; }
.page-fuentes .sources-type-badge { display:inline-flex; align-items:center; border:1px solid rgba(72,203,216,.24); border-radius:999px; padding:5px 8px; color:#8de3e8; background:rgba(56,217,230,.06); font-size:9px; font-weight:700; letter-spacing:.06em; }
.page-fuentes .sources-type-local { border-color:rgba(79,155,248,.24); color:#a9ccfa; background:rgba(79,155,248,.07); }
.page-fuentes .sources-card-title { color:#eaf2fc; font-size:14px; line-height:1.35; font-weight:680; }
.page-fuentes .sources-card-id { color:#92a5bd; font-size:10px; margin-top:5px; }
.page-fuentes .sources-card-description { min-height:36px; color:#b0bfd2; font-size:11px; line-height:1.5; margin-top:12px; }
.page-fuentes .sources-card-meta { color:#94a8c1; font-size:10px; line-height:1.45; margin-top:9px; }
.page-fuentes .sources-selection-state { display:inline-flex; border:1px solid rgba(156,180,214,.17); border-radius:999px; padding:5px 8px; color:#a9b9ce; background:rgba(156,180,214,.045); font-size:10px; line-height:1.2; }
.page-fuentes .sources-selection-state-active { border-color:rgba(72,203,216,.25); color:#8de3e8; background:rgba(56,217,230,.06); }
.page-fuentes .sources-search-panel { margin-top:18px; padding:17px; background:#0f1b2c; border-color:rgba(156,180,214,.16); }
.page-fuentes .sources-search-head { align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; margin-bottom:12px; }
.page-fuentes .sources-search-title,.page-fuentes .sources-excel-title { color:#e6eefb; font-size:15px; font-weight:680; }
.page-fuentes .sources-search-help,.page-fuentes .sources-excel-help { color:#a6b6ca; font-size:11px; line-height:1.5; margin-top:4px; }
.page-fuentes .sources-progress-row { display:flex; align-items:center; gap:11px; min-height:32px; }
.page-fuentes .sources-progress-copy { color:#8bdce5; font-size:11px; }
.page-fuentes .sources-search-status { border-radius:10px; border:1px solid rgba(156,180,214,.15); background:rgba(156,180,214,.045); color:#c1cede; padding:11px 13px; font-size:11px; line-height:1.5; }
.page-fuentes .sources-status-success { border-color:rgba(72,203,216,.24); color:#9be4df; background:rgba(56,217,230,.055); }
.page-fuentes .sources-status-partial { border-color:rgba(226,190,116,.28); color:#ebd29f; background:rgba(226,190,116,.055); }
.page-fuentes .sources-status-error { border-color:rgba(244,150,127,.27); color:#f1b3a3; background:rgba(244,150,127,.055); }
.page-fuentes .sources-result-list { display:flex; flex-direction:column; gap:8px; margin-top:10px; }
.page-fuentes .sources-result-row { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px 14px; padding:11px 12px; border:1px solid rgba(156,180,214,.12); border-radius:10px; background:rgba(7,16,29,.22); }
.page-fuentes .sources-result-name { color:#e3edf9; font-size:12px; font-weight:650; }
.page-fuentes .sources-result-meta { color:#aabbd0; font-size:10px; line-height:1.45; }
.page-fuentes .sources-result-badge { border:1px solid rgba(72,203,216,.24); border-radius:999px; padding:4px 8px; color:#8de3e8; background:rgba(56,217,230,.055); font-size:10px; font-weight:650; }
.page-fuentes .sources-result-warning { color:#e8ca8d; border-color:rgba(226,190,116,.25); background:rgba(226,190,116,.055); }
.page-fuentes .sources-result-error { color:#f0ad9b; border-color:rgba(244,150,127,.26); background:rgba(244,150,127,.055); }
.page-fuentes .sources-dialog { min-width:min(500px,calc(100vw - 32px)); padding:22px; background:#101c30; border:1px solid var(--line); border-radius:16px; color:var(--text); }
.page-fuentes .sources-dialog-title { color:#f0f6ff; font-size:18px; font-weight:700; }
.page-fuentes .sources-dialog-copy { color:#b3c2d6; font-size:12px; line-height:1.55; }
.page-fuentes .sources-confirm-list { display:flex; flex-direction:column; gap:7px; width:100%; margin:12px 0; }
.page-fuentes .sources-confirm-row { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 11px; border:1px solid rgba(156,180,214,.13); border-radius:9px; background:rgba(7,16,29,.22); }
.page-fuentes .sources-cost-note { padding:11px 12px; border-left:2px solid rgba(226,190,116,.55); background:rgba(226,190,116,.045); color:#d8c79f; font-size:11px; line-height:1.5; }
.page-fuentes .sources-dialog-actions { margin-top:7px; }
.page-fuentes .sources-excel-panel { margin-top:17px; padding:19px; background:#0f1b2c; border-color:rgba(156,180,214,.16); }
.page-fuentes .sources-excel-head { display:flex; align-items:flex-start; justify-content:space-between; flex-wrap:wrap; gap:10px; }
.page-fuentes .sources-excel-state { display:inline-flex; border:1px solid rgba(156,180,214,.18); border-radius:999px; padding:5px 9px; color:#becada; background:rgba(156,180,214,.05); font-size:10px; }
.page-fuentes .sources-excel-state-configured { border-color:rgba(72,203,216,.24); color:#8de3e8; background:rgba(56,217,230,.055); }
.page-fuentes .sources-credential-state { display:inline-flex; border:1px solid rgba(156,180,214,.18); border-radius:999px; padding:5px 9px; color:#becada; background:rgba(156,180,214,.05); font-size:10px; }
.page-fuentes .sources-credential-state-configured { border-color:rgba(72,203,216,.24); color:#8de3e8; background:rgba(56,217,230,.055); }
.page-fuentes .sources-excel-fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:13px; margin-top:15px; }
.page-fuentes .sources-excel-field { min-width:0; }
.page-fuentes .sources-excel-field-help { color:#9fb0c6; font-size:10px; line-height:1.45; margin-top:6px; }
.page-fuentes .sources-excel-actions { margin-top:14px; }
@media(max-width:950px){.page-fuentes .sources-card-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:650px){.page-fuentes .sources-heading-row{margin-bottom:17px;padding-bottom:16px}.page-fuentes .sources-profile-panel,.page-fuentes .sources-search-panel,.page-fuentes .sources-excel-panel{padding:14px}.page-fuentes .sources-card-grid,.page-fuentes .sources-excel-fields{grid-template-columns:minmax(0,1fr)}.page-fuentes .sources-card-description{min-height:0}.page-fuentes .sources-result-row{align-items:flex-start}}
.page-historial .history-heading-row { margin-bottom:22px; padding-bottom:20px; border-bottom:1px solid var(--line); }
.page-historial .history-layout { display:grid; grid-template-columns:minmax(320px,.9fr) minmax(0,1.25fr); gap:16px; align-items:start; }
.page-historial .history-panel { min-width:0; padding:18px; background:#0f1b2c; border-color:rgba(156,180,214,.15); }
.page-historial .history-section-head { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:9px; margin-bottom:13px; }
.page-historial .history-section-title { color:#e5eefb; font-size:14px; font-weight:680; }
.page-historial .history-count { color:#9db0c8; font-size:10px; }
.page-historial .history-list { display:flex; flex-direction:column; gap:9px; }
.page-historial .history-run { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; padding:13px; border:1px solid rgba(156,180,214,.13); border-radius:11px; background:rgba(7,16,29,.28); }
.page-historial .history-run-main { min-width:0; display:grid; gap:7px; }
.page-historial .history-run-date { color:#edf4ff; font-size:12px; font-weight:680; font-variant-numeric:tabular-nums; }
.page-historial .history-run-meta { color:#a9bad0; font-size:10px; line-height:1.5; overflow-wrap:anywhere; }
.page-historial .history-badge { display:inline-flex; align-items:center; border:1px solid rgba(156,180,214,.2); border-radius:999px; padding:5px 9px; color:#c3cfde; background:rgba(156,180,214,.05); font-size:10px; font-weight:650; line-height:1.2; white-space:nowrap; }
.page-historial .history-status-success { color:#8de3df; border-color:rgba(72,203,216,.25); background:rgba(56,217,230,.055); }
.page-historial .history-status-partial { color:#e8ca8d; border-color:rgba(226,190,116,.28); background:rgba(226,190,116,.055); }
.page-historial .history-status-failed { color:#f0ad9b; border-color:rgba(244,150,127,.28); background:rgba(244,150,127,.055); }
.page-historial .history-detail { min-width:0; }
.page-historial .history-summary-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:9px; margin-top:13px; }
.page-historial .history-summary-item { min-width:0; padding:11px; border:1px solid rgba(156,180,214,.12); border-radius:9px; background:rgba(7,16,29,.2); }
.page-historial .history-summary-label { color:#9fb0c6; font-size:9px; }
.page-historial .history-summary-value { color:#e4eefb; font-size:15px; font-weight:700; margin-top:4px; overflow-wrap:anywhere; }
.page-historial .history-source-list { display:grid; gap:9px; margin-top:10px; }
.page-historial .history-source { padding:12px; border:1px solid rgba(156,180,214,.12); border-radius:10px; background:rgba(7,16,29,.2); }
.page-historial .history-source-head { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; }
.page-historial .history-source-name { color:#e3edf9; font-size:11px; font-weight:650; overflow-wrap:anywhere; }
.page-historial .history-source-meta { color:#aabbd0; font-size:10px; line-height:1.5; margin-top:7px; }
.page-historial .history-error { color:#f0ad9b; font-size:10px; line-height:1.5; margin-top:8px; overflow-wrap:anywhere; }
.page-historial .history-empty-detail { display:grid; min-height:210px; place-items:center; padding:22px; color:#9fb0c6; text-align:center; line-height:1.55; }
@media(max-width:950px){.page-historial .history-layout{grid-template-columns:minmax(0,1fr)}.page-historial .history-summary-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:650px){.page-historial .history-heading-row{margin-bottom:17px;padding-bottom:16px}.page-historial .history-panel{padding:14px}.page-historial .history-run{align-items:flex-start;flex-direction:column}.page-historial .history-summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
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


def _clase_estado_dashboard(estado: object) -> str:
    """Mapea estados conocidos a estilos visuales estables."""
    normalizado = estado.casefold().strip() if isinstance(estado, str) else ""
    if normalizado in {"success", "exito", "éxito", "succeeded"}:
        return "dashboard-status-success"
    if normalizado in {"partial", "parcial"}:
        return "dashboard-status-partial"
    if normalizado in {"failed", "fallido", "error"}:
        return "dashboard-status-failed"
    return "dashboard-status-neutral"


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
    max_results_per_source: int | None = None,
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
                max_results_per_source=max_results_per_source,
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
        with ui.element("main").classes(f"main-area page-{active_key}"):
            with ui.column().classes("content-width"):
                with ui.row().classes("topline"):
                    ui.label("JOB SEARCH WORKSPACE").classes("eyebrow")
                    with ui.row().classes("mode-pill"):
                        ui.label("MODO DEMOSTRACIÓN" if demo else "DATOS LOCALES")
                clases_cabecera = "items-end justify-between w-full flex-wrap gap-4"
                if active_key == "dashboard":
                    clases_cabecera += " dashboard-heading-row"
                elif active_key == "ofertas":
                    clases_cabecera += " offers-heading-row"
                elif active_key == "fuentes":
                    clases_cabecera += " sources-heading-row"
                elif active_key == "historial":
                    clases_cabecera += " history-heading-row"
                with ui.row().classes(clases_cabecera):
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
        ui.label("Todavía no hay ofertas en el almacenamiento persistente.").classes(
            "empty-state w-full dashboard-empty"
        )
        return
    with ui.element("div").classes("table-wrap w-full dashboard-table-wrap"):
        ui.table(columns=_columnas_ofertas(), rows=ofertas, row_key="id", pagination=10).props(
            "dense wrap-cells"
        ).classes("w-full dashboard-table")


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
    with ui.element("div").classes("kpi-grid dashboard-kpi-grid"):
        for metric in modelo["metrics"]:
            with ui.element("div").classes("kpi-card dashboard-kpi-card"):
                ui.label(metric["label"]).classes("kpi-label")
                ui.label(metric["value"]).classes("kpi-value")
                ui.label(metric["detail"]).classes("kpi-detail")
    with ui.element("div").classes("dashboard-grid"):
        with ui.element("section").classes("panel dashboard-panel dashboard-offers-panel"):
            with ui.row().classes("panel-head"):
                with ui.column().classes("gap-0"):
                    ui.label("Ofertas recientes").classes("section-title")
                    ui.label("Puntuación calculada con los filtros actuales" if not demo else "Muestra ficticia, solo demostrativa").classes("section-subtitle")
                ui.link("Ver ofertas →", "/ofertas").classes("quiet-link")
            _mostrar_tabla(modelo["offers"])
        with ui.column().classes("gap-4 w-full"):
            with ui.element("section").classes("panel dashboard-panel dashboard-sources-panel"):
                with ui.row().classes("panel-head"):
                    ui.label("Fuentes implementadas").classes("section-title")
                    ui.link("Configurar →", "/fuentes").classes("quiet-link")
                with ui.column().classes("source-list"):
                    for source in modelo["sources"]:
                        with ui.row().classes("source-row dashboard-source-row w-full"):
                            with ui.column().classes("gap-0"):
                                ui.label(source["name"]).classes("source-name")
                                ui.label(source.get("description") or source["kind"]).classes("source-kind")
                            ui.label(source["state"]).classes(
                                f"dashboard-source-state {_clase_estado_dashboard(source.get('state'))}"
                            )
            with ui.element("section").classes("panel dashboard-panel dashboard-runs-panel"):
                ui.label("Últimas ejecuciones").classes("section-title")
                ejecuciones = modelo["runs"]
                if not ejecuciones:
                    ui.label("No hay ejecuciones registradas.").classes("empty-state mt-3")
                else:
                    with ui.column().classes("activity-list mt-3"):
                        for ejecucion in ejecuciones:
                            with ui.row().classes("activity-row dashboard-run-row w-full"):
                                with ui.column().classes("gap-0"):
                                    ui.label(ejecucion["source"]).classes("activity-name")
                                with ui.row().classes("dashboard-run-head"):
                                    ui.label(ejecucion["state"]).classes(
                                        f"dashboard-run-badge {_clase_estado_dashboard(ejecucion.get('state'))}"
                                    )
                                    ui.label(f"{ejecucion['count']} ofertas").classes("dashboard-run-count")
                                duracion = _formatear_duracion(ejecucion.get("duration"))
                                ui.label(
                                    f"{ejecucion.get('when', 'Esta sesión')} · {duracion}"
                                ).classes("activity-meta w-full")
                                if ejecucion.get("error"):
                                    ui.label(ejecucion["error"]).classes("dashboard-error")
                                for fuente_resultado in ejecucion.get("sources", []):
                                    estado_fuente = (
                                        f"{fuente_resultado['name']}: {fuente_resultado['state']} · "
                                        f"{fuente_resultado['count']} ofertas · "
                                        f"{_formatear_duracion(fuente_resultado.get('duration'))}"
                                    )
                                    if fuente_resultado.get("error"):
                                        estado_fuente += f" · {fuente_resultado['error']}"
                                    ui.label(estado_fuente).classes(
                                        "activity-meta dashboard-run-source-result w-full"
                                    )
    ui.label("Las cifras proceden del almacenamiento local; no se simulan búsquedas.").classes("footer-note")


def _render_fuentes() -> None:
    fuentes = obtener_fuentes_disponibles()
    error_perfil = False
    try:
        max_guardado = cargar_perfil_busqueda()["max_results_per_source"]
        max_resultados = max_guardado if max_guardado in LIMITES_UI else 5
        if max_guardado != max_resultados:
            # Los perfiles antiguos de 1–4 siguen siendo válidos; la UI los
            # migra al menor valor que ofrece el selector y lo persiste.
            guardar_limite_resultados(max_resultados)
    except PerfilBusquedaError:
        max_resultados = None
        error_perfil = True

    checkboxes: dict[str, Any] = {}
    estados: dict[str, Any] = {}

    with ui.element("section").classes("panel w-full sources-excel-panel"):
        with ui.row().classes("sources-excel-head w-full items-start justify-between flex-wrap gap-3"):
            with ui.column().classes("gap-0"):
                ui.label("Credencial de Apify").classes("sources-excel-title")
                ui.label(
                    "Se guarda en el almacén seguro del sistema y nunca vuelve a mostrarse."
                ).classes("sources-excel-help")
            try:
                estado_credencial = obtener_estado_credencial_apify()
                if estado_credencial.origen == "environment":
                    texto_credencial = "Credencial disponible · variable de entorno"
                elif estado_credencial.origen == "keyring":
                    texto_credencial = "Credencial disponible · almacén del sistema"
                elif estado_credencial.origen == "dotenv":
                    texto_credencial = "Credencial heredada disponible · .env"
                else:
                    texto_credencial = "Sin credencial configurada"
                if not estado_credencial.almacen_seguro_disponible:
                    texto_credencial += " · almacén seguro no disponible"
            except CredencialesApifyError:
                estado_credencial = None
                texto_credencial = "No se pudo consultar el estado del almacén seguro."
            etiqueta_credencial = ui.label(texto_credencial).classes(
                "sources-credential-state sources-credential-state-configured"
                if estado_credencial is not None and estado_credencial.configurada
                else "sources-credential-state"
            )
        token_input = ui.input("Token de Apify").props(
            "type=password autocomplete=new-password spellcheck=false"
        ).classes("w-full mt-3")
        ui.label(
            "La variable APIFY_TOKEN tiene prioridad, seguida del almacén del sistema y del .env heredado. "
            "Guardar aquí reemplaza solo la entrada del almacén; eliminarla no borra variables externas ni .env."
        ).classes("sources-excel-field-help mt-2")

        async def refrescar_estado_credencial() -> None:
            try:
                nuevo_estado = await run.io_bound(obtener_estado_credencial_apify)
                if nuevo_estado.origen == "environment":
                    texto = "Credencial disponible · variable de entorno"
                elif nuevo_estado.origen == "keyring":
                    texto = "Credencial disponible · almacén del sistema"
                elif nuevo_estado.origen == "dotenv":
                    texto = "Credencial heredada disponible · .env"
                else:
                    texto = "Sin credencial configurada"
                if not nuevo_estado.almacen_seguro_disponible:
                    texto += " · almacén seguro no disponible"
                etiqueta_credencial.set_text(texto)
                etiqueta_credencial.classes(
                    add="sources-credential-state-configured" if nuevo_estado.configurada else "",
                    remove="" if nuevo_estado.configurada else "sources-credential-state-configured",
                )
            except CredencialesApifyError:
                etiqueta_credencial.set_text(
                    "No se pudo consultar el estado del almacén seguro."
                )
                etiqueta_credencial.classes(
                    remove="sources-credential-state-configured"
                )

        async def guardar_credencial() -> None:
            token = token_input.value or ""
            token_input.set_value("")
            try:
                await run.io_bound(guardar_token_apify, token)
                await refrescar_estado_credencial()
                ui.notify("Credencial guardada en el almacén seguro del sistema.", type="positive")
            except CredencialesApifyError as error:
                ui.notify(str(error), type="negative")

        async def borrar_credencial() -> None:
            try:
                await run.io_bound(eliminar_token_apify)
                await refrescar_estado_credencial()
                ui.notify(
                    "Entrada eliminada del almacén seguro. Variables de entorno y .env no se modificaron.",
                    type="positive",
                )
            except CredencialesApifyError as error:
                ui.notify(str(error), type="negative")

        with ui.row().classes("sources-excel-actions flex-wrap gap-2"):
            ui.button("Guardar / sustituir token", on_click=guardar_credencial).props(
                "outline no-caps"
            )
            ui.button("Eliminar del almacén", on_click=borrar_credencial).props(
                "flat no-caps"
            )

    with ui.element("section").classes("panel w-full sources-profile-panel"):
        with ui.column().classes("gap-0"):
            ui.label("Perfil común de búsqueda").classes("sources-profile-title")
            ui.label(
                "El límite se aplica a resultados recuperados por cada conector externo; no se muestran aquí tus términos ni ubicación."
            ).classes("sources-profile-detail")
        selector_limite = ui.select(
            options=["5 ofertas", "10 ofertas"],
            value=f"{max_resultados} ofertas" if max_resultados is not None else None,
            label="Límite de ofertas por fuente",
        ).classes("sources-profile-limit")
        if error_perfil:
            ui.label(
                "No se pudo cargar o guardar el perfil. Corrige la configuración antes de ejecutar una búsqueda."
            ).classes("sources-search-status sources-status-error")
            selector_limite.disable()

    limite_actual = {"value": max_resultados}

    async def guardar_cambio_limite(evento: Any) -> None:
        valor = getattr(evento, "value", selector_limite.value)
        try:
            nuevo_limite = int(str(valor).split()[0])
            if nuevo_limite not in LIMITES_UI:
                raise ValueError
            await run.io_bound(guardar_limite_resultados, nuevo_limite)
        except (ValueError, PerfilBusquedaError):
            selector_limite.set_value(
                f"{limite_actual['value']} ofertas" if limite_actual["value"] is not None else None
            )
            ui.notify("No se pudo guardar el límite de búsqueda.", type="negative")
            return
        limite_actual["value"] = nuevo_limite
        ui.notify(f"Límite guardado: {nuevo_limite} ofertas por fuente.", type="positive")

    selector_limite.on_value_change(guardar_cambio_limite)

    with ui.element("div").classes("sources-card-grid"):
        for fuente in fuentes:
            clase_tipo = "sources-card-external" if fuente.es_externa else "sources-card-local"
            etiqueta_tipo = "ACTOR EXTERNO" if fuente.es_externa else "JSON LOCAL"
            clase_badge = "sources-type-badge" if fuente.es_externa else "sources-type-badge sources-type-local"
            detalle_coste = (
                "Conector externo · requiere confirmación antes de ejecutarse · puede generar costes."
                if fuente.puede_tener_coste
                else "Entrada local · no ejecuta un Actor externo ni genera costes de Apify."
            )
            with ui.element("section").classes(
                f"source-card sources-card {clase_tipo}"
            ):
                with ui.row().classes("sources-card-head items-start justify-between w-full flex-wrap gap-3"):
                    with ui.column().classes("gap-0 min-w-0"):
                        ui.label(etiqueta_tipo).classes(clase_badge)
                        ui.label(fuente.nombre).classes("sources-card-title mt-2")
                        ui.label(f"ID: {fuente.fuente_id}").classes("sources-card-id")
                    checkboxes[fuente.fuente_id] = ui.checkbox(
                        "Seleccionar fuente", value=False
                    )
                ui.label(
                    fuente.descripcion or "Adaptador implementado y disponible en el registro."
                ).classes("sources-card-description")
                ui.label(detalle_coste).classes("sources-card-meta")
                estados[fuente.fuente_id] = ui.label("No seleccionada").classes(
                    "sources-selection-state mt-3"
                )

    seleccion_resumen = ui.label("Ninguna fuente seleccionada").classes(
        "sources-selection-summary mt-3"
    )

    def actualizar_resumen_seleccion() -> None:
        seleccionadas = [fuente for fuente in fuentes if checkboxes[fuente.fuente_id].value]
        if not seleccionadas:
            seleccion_resumen.set_text("Ninguna fuente seleccionada")
            return
        externas = sum(fuente.es_externa for fuente in seleccionadas)
        locales = len(seleccionadas) - externas
        clases = []
        if externas:
            clases.append(f"{externas} externas")
        if locales:
            clases.append(f"{locales} local")
        nombres = ", ".join(fuente.nombre for fuente in seleccionadas)
        seleccion_resumen.set_text(f"{len(seleccionadas)} seleccionadas · {' · '.join(clases)} · {nombres}")

    for fuente in fuentes:
        checkbox = checkboxes[fuente.fuente_id]
        estado = estados[fuente.fuente_id]

        def cambio_seleccion(_evento: Any, *, control=checkbox, etiqueta=estado) -> None:
            activa = bool(control.value)
            etiqueta.set_text("Seleccionada" if activa else "No seleccionada")
            etiqueta.classes(
                add="sources-selection-state-active" if activa else "",
                remove="" if activa else "sources-selection-state-active",
            )
            actualizar_resumen_seleccion()

        checkbox.on_value_change(cambio_seleccion)

    progress = ui.spinner(size="lg", color="cyan")
    progress.set_visibility(False)
    with ui.element("section").classes("panel w-full sources-search-panel"):
        with ui.row().classes("sources-search-head w-full"):
            with ui.column().classes("gap-0"):
                ui.label("Ejecución de búsqueda").classes("sources-search-title")
                ui.label("Solo se ejecutarán las fuentes seleccionadas.").classes("sources-search-help")
            boton = ui.button("Iniciar búsqueda", color="blue-5").props("no-caps")
        with ui.row().classes("sources-progress-row"):
            progress
            texto_progreso = ui.label("Preparado").classes("sources-progress-copy")
        estado_general = ui.label("Selecciona una o más fuentes para preparar la búsqueda.").classes(
            "sources-search-status sources-status-neutral mt-3"
        )
        resultados_fuentes = ui.column().classes("sources-result-list w-full")

    with ui.dialog() as dialog, ui.card().classes("sources-dialog"):
        ui.label("Confirma las fuentes seleccionadas").classes("sources-dialog-title")
        ui.label(
            "Revisa qué conectores se iniciarán. La búsqueda no comenzará si cancelas este diálogo."
        ).classes("sources-dialog-copy mt-2")
        confirmacion_fuentes = ui.column().classes("sources-confirm-list")
        limite_confirmacion = ui.label("").classes("sources-dialog-copy")
        ui.label(
            "Los conectores externos pueden generar costes de proveedor. El importe depende del Actor y del consumo; no se muestra una estimación no confirmada."
        ).classes("sources-cost-note mt-2")
        with ui.row().classes("sources-dialog-actions justify-end w-full"):
            ui.button("Cancelar", on_click=lambda: dialog.submit(False)).props("flat no-caps")
            ui.button("Confirmar y ejecutar", on_click=lambda: dialog.submit(True)).props("color=blue-5 no-caps")

    def actualizar_estado(texto: str, tipo: str) -> None:
        estado_general.set_text(texto)
        estado_general.classes(
            add=f"sources-status-{tipo}",
            remove="sources-status-neutral sources-status-success sources-status-partial sources-status-error",
        )

    async def iniciar() -> None:
        if limite_actual["value"] is None:
            actualizar_estado("No se pudo cargar el límite de búsqueda; no se inició ninguna fuente.", "error")
            return
        seleccion = [fuente_id for fuente_id, checkbox in checkboxes.items() if checkbox.value]
        if not seleccion:
            actualizar_estado("Selecciona al menos una fuente antes de iniciar.", "error")
            ui.notify("Selecciona al menos una fuente.", type="warning")
            return
        definiciones = [REGISTRO_FUENTES.obtener(fuente_id) for fuente_id in seleccion]
        requiere_confirmacion = any(
            fuente.requiere_confirmacion or fuente.puede_tener_coste
            for fuente in definiciones
        )
        confirmada = False
        if requiere_confirmacion:
            confirmacion_fuentes.clear()
            with confirmacion_fuentes:
                for fuente in definiciones:
                    tipo = "Conector externo" if fuente.es_externa else "Fuente local"
                    tipo_clase = "sources-type-badge" if fuente.es_externa else "sources-type-badge sources-type-local"
                    with ui.row().classes("sources-confirm-row w-full"):
                        ui.label(fuente.nombre).classes("sources-result-name")
                        ui.label(tipo).classes(tipo_clase)
            cantidad_externas = sum(fuente.es_externa for fuente in definiciones)
            nombres_externos = ", ".join(fuente.nombre for fuente in definiciones if fuente.es_externa)
            limite = limite_actual["value"]
            total_teorico = cantidad_externas * limite if limite is not None else None
            if cantidad_externas:
                limite_confirmacion.set_text(
                    f"Conectores externos: {nombres_externos}. Límite: {limite} ofertas por fuente; "
                    f"máximo teórico conjunto: {total_teorico} ofertas. "
                    "JSON local no cuenta como Actor externo."
                )
            else:
                limite_confirmacion.set_text("La fuente seleccionada es local; no se ejecutará ningún Actor de Apify.")
            confirmada = bool(await dialog)
            if not confirmada:
                actualizar_estado("Búsqueda cancelada; no se ejecutó ninguna fuente.", "neutral")
                texto_progreso.set_text("Cancelada")
                ui.notify("Búsqueda cancelada; no se llamó a ninguna fuente.", type="info")
                return

        boton.disable()
        progress.set_visibility(True)
        actualizar_estado(f"Ejecutando fuentes seleccionadas: {', '.join(seleccion)}", "neutral")
        texto_progreso.set_text("Ejecución en curso")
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
                max_results_per_source=limite_actual["value"],
                on_progress=notificar,
                on_error=_registrar_diagnostico_terminal,
            )
            resultado = respuesta.get("resultado")
            if resultado is None:
                mensaje_error = respuesta.get("mensaje", "La búsqueda no se ejecutó.")
                actualizar_estado(mensaje_error, "error")
                texto_progreso.set_text("Finalizada con error")
                ui.notify(respuesta.get("mensaje", "No se pudo iniciar la búsqueda."), type="negative")
                return
            sufijo_excel = ""
            if resultado.ruta_almacenamiento is not None:
                estado_excel = await run.io_bound(
                    partial(sincronizar_excel_despues_busqueda)
                )
                if estado_excel["estado"] == "sincronizado":
                    sufijo_excel = "Excel actualizado desde JSON."
                    ui.notify("Excel actualizado desde las ofertas persistidas.", type="positive")
                elif estado_excel["estado"] == "pendiente":
                    sufijo_excel = estado_excel["error"]
                    ui.notify(estado_excel["error"], type="warning")
                else:
                    sufijo_excel = "Excel no está configurado."
                    ui.notify(
                        "Ofertas guardadas en JSON. Configura Excel en Fuentes para mantener la copia al día.",
                        type="info",
                    )
            estado_final = {
                "exito": "success", "parcial": "partial", "error": "error",
            }.get(resultado.estado, "neutral")
            actualizar_estado(
                f"Búsqueda {resultado.estado}. Nuevas: {len(resultado.nuevas_ofertas)} · "
                f"Actualizadas: {len(resultado.ofertas_actualizadas)}. {sufijo_excel}",
                estado_final,
            )
            texto_progreso.set_text("Ejecución terminada")
            with resultados_fuentes:
                for fuente in resultado.resultados_fuentes:
                    detalle = f"{fuente.estado} · {fuente.cantidad} ofertas · {fuente.duracion_segundos:.1f} s"
                    clase_resultado = {
                        "exito": "sources-result-badge",
                        "success": "sources-result-badge",
                        "parcial": "sources-result-badge sources-result-warning",
                        "error": "sources-result-badge sources-result-error",
                        "failed": "sources-result-badge sources-result-error",
                    }.get(fuente.estado.casefold(), "sources-result-badge")
                    with ui.element("div").classes("sources-result-row w-full"):
                        with ui.column().classes("gap-0"):
                            ui.label(fuente.nombre).classes("sources-result-name")
                            ui.label(detalle).classes("sources-result-meta")
                            if fuente.error:
                                ui.label(fuente.error).classes("sources-result-meta sources-result-error")
                        ui.label(fuente.estado).classes(clase_resultado)
                    estados[fuente.fuente_id].set_text(fuente.estado)
            _notificar_resultado_busqueda(resultado)
        finally:
            progress.set_visibility(False)
            boton.enable()

    boton.on_click(iniciar)

    with ui.element("section").classes("panel w-full sources-excel-panel"):
        try:
            rutas = cargar_configuracion_excel()
            valor_original = str(rutas["original"] or "")
            valor_salida = str(rutas["salida"] or "")
            excel_configurado = bool(valor_original and valor_salida)
        except ConfiguracionExcelError as error:
            valor_original = valor_salida = ""
            excel_configurado = False
            ui.label(str(error)).classes("sources-search-status sources-status-error mb-3")
        with ui.row().classes("sources-excel-head w-full"):
            with ui.column().classes("gap-0"):
                ui.label("Sincronización con Excel").classes("sources-excel-title")
                ui.label(
                    "El archivo original se usa como base de solo lectura; la aplicación actualiza el archivo de trabajo."
                ).classes("sources-excel-help")
            estado_excel = ui.label("Configurado" if excel_configurado else "Sin configurar").classes(
                "sources-excel-state sources-excel-state-configured"
                if excel_configurado else "sources-excel-state"
            )
        with ui.element("div").classes("sources-excel-fields"):
            with ui.column().classes("sources-excel-field gap-0"):
                salida_input = ui.input(
                    "Archivo de trabajo (salida)", value=valor_salida
                ).classes("w-full")
                ui.label(
                    "Copia que se actualizará y sobre la que se crearán backups antes de reemplazar."
                ).classes("sources-excel-field-help")
            with ui.column().classes("sources-excel-field gap-0"):
                original_input = ui.input(
                    "Archivo original (solo lectura)", value=valor_original
                ).classes("w-full")
                ui.label(
                    "Libro base; no se modifica durante las sincronizaciones."
                ).classes("sources-excel-field-help")
        ui.label("Las rutas relativas se resuelven desde la raíz del proyecto y se guardan en configuración local.").classes(
            "sources-excel-help mt-3"
        )

        def guardar_rutas_excel() -> None:
            try:
                rutas_guardadas = guardar_configuracion_excel(
                    original_input.value or "", salida_input.value or ""
                )
                excel_configurado = bool(rutas_guardadas["original"] and rutas_guardadas["salida"])
                estado_excel.set_text("Configurado" if excel_configurado else "Sin configurar")
                estado_excel.classes(
                    add="sources-excel-state-configured" if excel_configurado else "",
                    remove="" if excel_configurado else "sources-excel-state-configured",
                )
                ui.notify("Configuración local de Excel guardada.", type="positive")
            except ConfiguracionExcelError as error:
                ui.notify(str(error), type="negative")

        ui.button("Guardar configuración Excel", on_click=guardar_rutas_excel).props(
            "outline no-caps"
        ).classes("sources-excel-actions")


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
    with ui.element("section").classes("panel w-full offers-filters-panel"):
        with ui.row().classes("offers-filter-heading w-full items-center justify-between flex-wrap gap-2"):
            with ui.column().classes("gap-0"):
                ui.label("Buscar y filtrar ofertas").classes("offers-filter-title")
                ui.label("Combina texto, fuente y criterios personales para acotar los resultados.").classes(
                    "offers-filter-description"
                )
        with ui.element("div").classes("offers-filter-group"):
            ui.label("Búsqueda y clasificación automática").classes("offers-filter-group-label")
            with ui.element("div").classes("offers-filter-primary"):
                busqueda = ui.input("Buscar puesto, empresa, ubicación o requisitos").props("clearable").classes(
                    "offers-filter-control offers-search-control"
                )
                filtro_fuente = ui.select(
                    options={"": "Todas las fuentes", **{valor: valor for valor in fuentes}},
                    value="", label="Fuente",
                ).classes("offers-filter-control")
                filtro_clasificacion = ui.select(
                    options={"": "Todas las clasificaciones", **CLASIFICACIONES},
                    value="", label="Clasificación automática",
                ).classes("offers-filter-control")
        with ui.element("div").classes("offers-filter-group"):
            ui.label("Preferencias y orden").classes("offers-filter-group-label")
            with ui.element("div").classes("offers-filter-secondary"):
                filtro_modalidad = ui.select(
                    options={"": "Todas las modalidades", **{valor: valor for valor in modalidades}},
                    value="", label="Modalidad",
                ).classes("offers-filter-control")
                filtro_decision = ui.select(
                    options={"": "Todas las decisiones", **DECISIONES},
                    value="", label="Decisión personal",
                ).classes("offers-filter-control")
                orden = ui.select(
                    options={
                        "puntuacion": "Puntuación",
                        "fecha_deteccion": "Fecha de detección",
                        "empresa": "Empresa",
                    },
                    value="puntuacion", label="Ordenar por",
                ).classes("offers-filter-control")
                limpiar = ui.button("Limpiar filtros").props("outline no-caps").classes(
                    "offers-filter-clear"
                )

    with ui.row().classes("offers-results-bar w-full items-center justify-between flex-wrap gap-2"):
        conteo = ui.label("").classes("offers-results-count")
        filtros_activos = ui.label("Todos los filtros desactivados").classes("offers-active-filters")
    tabla_contenedor = ui.column().classes("w-full offers-table-container")
    detalle_contenedor = ui.column().classes("w-full mt-4 offers-detail-container")
    filas_por_id = {fila["id"]: fila for fila in filas}

    def render_detalle(fila: dict[str, Any]) -> None:
        detalle_contenedor.clear()
        with detalle_contenedor:
            with ui.element("section").classes("panel w-full offers-detail-card"):
                with ui.row().classes("w-full items-start justify-between flex-wrap gap-3"):
                    with ui.column().classes("gap-1 offers-detail-heading"):
                        ui.label(fila["title"]).classes("offers-detail-title")
                        ui.label(f"{fila['company']} · {fila['location']}").classes("offers-detail-subtitle")
                    if fila.get("safe_url"):
                        ui.link("Abrir oferta original ↗", fila["safe_url"], new_tab=True).props(
                            "rel=noopener noreferrer"
                        ).classes("offers-external-link")
                    else:
                        ui.label("Enlace original no válido o no disponible").classes("section-subtitle")
                with ui.element("div").classes("offers-meta-grid mt-4"):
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
                        with ui.column().classes("gap-0 offers-meta-item"):
                            ui.label(etiqueta).classes("offers-meta-label")
                            ui.label(valor).classes("offers-meta-value")
                with ui.element("section").classes("offers-detail-block"):
                    ui.label("Requisitos de la oferta").classes("offers-detail-block-title")
                    ui.label(
                        fila.get("requirements") or "La fuente no proporcionó requisitos."
                    ).classes("offers-requirements whitespace-pre-wrap mt-2")
                with ui.element("section").classes("offers-detail-block offers-application-section"):
                    ui.label("Estado de candidatura").classes("offers-detail-block-title")
                    ui.label(
                        "Seguimiento personal del proceso; no implica que la candidatura se haya enviado."
                    ).classes("offers-detail-help")
                    with ui.element("div").classes("offers-control-grid"):
                        estado_input = ui.select(
                            options=OPCIONES_ESTADO_CANDIDATURA,
                            value=fila.get("application_status", ""),
                            label="Estado de candidatura",
                        ).classes("offers-filter-control")
                        with ui.column().classes("gap-0"):
                            estado_intencion = ui.select(
                                options=INTENCIONES_PERSONALES_EXCEL,
                                value=fila.get(
                                    "application_status_intent",
                                    "set" if fila.get("application_status") else "preserve",
                                ),
                                label="Intención para Excel",
                            ).classes("offers-filter-control")
                            ui.label(
                                "Conservar deja la celda igual; establecer copia el estado desde JSON; borrar la vacía explícitamente."
                            ).classes("offers-control-note")
                with ui.element("div").classes("offers-personal-grid"):
                    with ui.element("section").classes("offers-detail-block"):
                        ui.label("Decisión personal").classes("offers-detail-block-title")
                        ui.label(
                            "Tu valoración de la oportunidad, independiente de la clasificación automática."
                        ).classes("offers-detail-help")
                        decision_input = ui.select(
                            options=DECISIONES,
                            value=fila["personal_decision"],
                            label="Decisión",
                        ).classes("offers-filter-control mt-3")
                    with ui.element("section").classes("offers-detail-block"):
                        ui.label("Notas personales").classes("offers-detail-block-title")
                        notes_input = ui.textarea(
                            "Notas personales", value=fila["notes"]
                        ).props("autogrow").classes("offers-filter-control offers-note-control mt-3")
                        with ui.column().classes("gap-0 mt-3"):
                            notas_intencion = ui.select(
                                options=INTENCIONES_PERSONALES_EXCEL,
                                value=fila.get("notes_intent", "set" if fila.get("notes") else "preserve"),
                                label="Intención para Excel",
                            ).classes("offers-filter-control")
                            ui.label(
                                "Conservar no cambia la nota en Excel; establecer sincroniza el texto; borrar elimina la celda solo si se indica expresamente."
                            ).classes("offers-control-note")
                with ui.row().classes("offers-detail-actions w-full"):
                    guardar = ui.button("Guardar cambios", color="blue-5").props("no-caps")
                    reintentar = ui.button("Reintentar sincronización Excel").props("outline no-caps")
                sync_status = ui.label(
                    "Sincronización Excel pendiente de reintento." if fila.get("excel_sync_pending") else ""
                ).classes(
                    "offers-sync-status offers-sync-pending mt-2"
                    if fila.get("excel_sync_pending") else "offers-sync-status mt-2"
                )

                async def guardar_cambios() -> None:
                    guardar.disable()
                    try:
                        resultado_guardado = await run.io_bound(
                            partial(
                                guardar_y_sincronizar_decision,
                                fila["offer"], decision_input.value, notes_input.value,
                                estado_input.value or "",
                                estado_candidatura_intencion=estado_intencion.value,
                                notas_intencion=notas_intencion.value,
                            )
                        )
                    except DecisionesOfertasError as error:
                        ui.notify(str(error), type="negative")
                        return
                    finally:
                        guardar.enable()
                    valor_guardado = resultado_guardado["decision"]
                    fila["personal_decision"] = valor_guardado["decision"]
                    fila["personal_decision_label"] = DECISIONES[valor_guardado["decision"]]
                    fila["application_status"] = valor_guardado["estado_candidatura"]
                    fila["application_status_intent"] = valor_guardado[
                        "estado_candidatura_intencion"
                    ]
                    fila["application_status_label"] = OPCIONES_ESTADO_CANDIDATURA[
                        valor_guardado["estado_candidatura"]
                    ]
                    fila["notes"] = valor_guardado["notes"]
                    fila["notes_intent"] = valor_guardado["notas_intencion"]
                    sincronizado = resultado_guardado["excel_sincronizado"]
                    fila["excel_sync_pending"] = not sincronizado
                    excel_resultado = resultado_guardado.get("resultado_excel") or {}
                    preservados = excel_resultado.get("campos_personales_preservados", 0)
                    mensaje_sync = (
                        f"Excel actualizado; se conservaron {preservados} estados o notas "
                        "porque sus valores JSON estaban vacíos."
                        if sincronizado and preservados
                        else "Excel sincronizado correctamente."
                        if sincronizado
                        else resultado_guardado["error"]
                    )
                    sync_status.set_text(
                        mensaje_sync if sincronizado else resultado_guardado["error"]
                    )
                    ui.notify(
                        f"Cambios guardados en JSON. {mensaje_sync}" if sincronizado else resultado_guardado["error"],
                        type="positive" if sincronizado else "warning",
                    )
                    aplicar_filtros()
                    render_detalle(fila)

                guardar.on_click(guardar_cambios)

                async def reintentar_sincronizacion() -> None:
                    reintentar.disable()
                    try:
                        resultado_reintento = await run.io_bound(
                            partial(reintentar_sincronizacion_excel, fila["offer"])
                        )
                    finally:
                        reintentar.enable()
                    sincronizado = resultado_reintento["excel_sincronizado"]
                    fila["excel_sync_pending"] = not sincronizado
                    preservados = (resultado_reintento.get("resultado") or {}).get(
                        "campos_personales_preservados", 0
                    )
                    mensaje = (
                        f"Excel actualizado; se conservaron {preservados} estados o notas "
                        "porque sus valores JSON estaban vacíos."
                        if sincronizado and preservados
                        else "Excel sincronizado correctamente."
                        if sincronizado
                        else resultado_reintento["error"]
                    )
                    sync_status.set_text(
                        mensaje
                    )
                    ui.notify(
                        mensaje,
                        type="positive" if sincronizado else "warning",
                    )

                reintentar.on_click(reintentar_sincronizacion)

    def seleccionar_fila(evento: Any) -> None:
        if evento.selection:
            seleccionada = filas_por_id.get(evento.selection[0].get("id"))
            if seleccionada:
                render_detalle(seleccionada)

    def aplicar_filtros() -> None:
        filtros_seleccionados = sum(
            bool(valor and valor.strip())
            for valor in (
                busqueda.value or "",
                filtro_fuente.value or "",
                filtro_clasificacion.value or "",
                filtro_modalidad.value or "",
                filtro_decision.value or "",
            )
        )
        filtros_activos.set_text(
            f"{filtros_seleccionados} filtros activos"
            if filtros_seleccionados else "Todos los filtros desactivados"
        )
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
                mensaje_vacio = (
                    "Todavía no hay ofertas almacenadas. Ejecuta una búsqueda desde Fuentes para empezar."
                    if not filas
                    else "No hay ofertas que coincidan con los filtros. Prueba a limpiarlos o cambiarlos."
                )
                ui.label(mensaje_vacio).classes("empty-state w-full offers-empty")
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
            with ui.element("div").classes("table-wrap w-full offers-table-wrap"):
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
                ).props("dense wrap-cells").classes("w-full offers-table")
                tabla.add_slot("body-cell-title", """
                    <q-td :props="props"><span class="offer-title-cell">{{ props.value }}</span></q-td>
                """)
                tabla.add_slot("body-cell-company", """
                    <q-td :props="props"><span class="offer-company-cell">{{ props.value }}</span></q-td>
                """)
                tabla.add_slot("body-cell-modality", """
                    <q-td :props="props"><span class="offer-badge">{{ props.value }}</span></q-td>
                """)
                tabla.add_slot("body-cell-score", """
                    <q-td :props="props"><span class="offer-badge offer-badge--relevant">{{ props.value }}</span></q-td>
                """)
                tabla.add_slot("body-cell-classification", """
                    <q-td :props="props">
                      <span class="offer-badge" :class="props.value === 'Relevante' ? 'offer-badge--relevant' : props.value === 'Pendiente de revisión' ? 'offer-badge--pending' : 'offer-badge--discarded'">{{ props.value }}</span>
                    </q-td>
                """)
                tabla.add_slot("body-cell-personal_decision_label", """
                    <q-td :props="props">
                      <span class="offer-badge" :class="props.value === 'Interesante' || props.value === 'En seguimiento' ? 'offer-badge--personal' : ''">{{ props.value }}</span>
                    </q-td>
                """)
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


def _formatear_fecha_historial(valor: object) -> str:
    """Presenta fechas ISO de forma compacta, sin asignar zona a fechas ingenuas."""
    if not isinstance(valor, str) or not valor.strip():
        return "Fecha no disponible"
    try:
        fecha = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return valor
    if fecha.tzinfo is not None:
        fecha = fecha.astimezone(timezone.utc)
        return f"{fecha:%d/%m/%Y · %H:%M} UTC"
    return f"{fecha:%d/%m/%Y · %H:%M} (sin zona horaria)"


def _estado_historial(estado: object) -> tuple[str, str]:
    """Devuelve etiqueta y clase visual sin clasificar estados desconocidos."""
    valor = estado.strip().casefold() if isinstance(estado, str) else ""
    conocidos = {
        "success": ("Correcta", "history-status-success"),
        "exito": ("Correcta", "history-status-success"),
        "succeeded": ("Correcta", "history-status-success"),
        "partial": ("Parcial", "history-status-partial"),
        "parcial": ("Parcial", "history-status-partial"),
        "failed": ("Fallida", "history-status-failed"),
        "fallido": ("Fallida", "history-status-failed"),
        "error": ("Error", "history-status-failed"),
        "no_iniciada": ("No iniciada", ""),
    }
    return conocidos.get(valor, (str(estado) if estado else "Estado no disponible", ""))


def _render_historial() -> None:
    try:
        ejecuciones = construir_modelo_historial()["executions"]
    except HistorialEjecucionesError as error:
        ui.label(f"No se pudo leer el historial de ejecuciones: {error}").classes("notice")
        return
    if not ejecuciones:
        with ui.element("section").classes("panel history-panel w-full"):
            ui.label("Todavía no hay ejecuciones registradas.").classes("empty-state w-full")
            ui.label(
                "Cuando completes una búsqueda, su resumen y el resultado de cada fuente aparecerán aquí."
            ).classes("activity-meta text-center mt-2")
        return

    detalle = ui.column().classes("panel history-panel history-detail")
    ui.label("Selecciona una ejecución para consultar sus resultados.").classes(
        "history-empty-detail"
    )

    def valor_contador(ejecucion: Mapping[str, Any], campo: str) -> str:
        valor = ejecucion.get(campo)
        return str(valor) if isinstance(valor, (int, float)) and not isinstance(valor, bool) else "No disponible"

    def mostrar_detalle(ejecucion: dict[str, Any]) -> None:
        detalle.clear()
        with detalle:
            with ui.row().classes("history-section-head w-full"):
                with ui.column().classes("gap-0"):
                    ui.label("Resumen de ejecución").classes("history-section-title")
                    ui.label(
                        f"Inicio: {_formatear_fecha_historial(ejecucion.get('started_at'))}"
                    ).classes("history-run-meta")
                etiqueta_estado, clase_estado = _estado_historial(ejecucion.get("status"))
                ui.label(etiqueta_estado).classes(f"history-badge {clase_estado}")
            ui.label(
                f"ID: {ejecucion.get('execution_id') or 'No disponible'} · "
                f"Finalización: {_formatear_fecha_historial(ejecucion.get('finished_at'))}"
            ).classes("history-run-meta")
            with ui.element("div").classes("history-summary-grid"):
                for etiqueta, campo, formato in (
                    ("Ofertas obtenidas", "offers_obtained", "count"),
                    ("Nuevas", "new_offers", "count"),
                    ("Actualizadas", "updated_offers", "count"),
                    ("Duplicados confirmados", "confirmed_duplicates", "count"),
                    ("Grupos posibles", "possible_duplicate_groups", "count"),
                    ("Duración", "duration_seconds", "duration"),
                ):
                    valor = ejecucion.get(campo)
                    if formato == "duration":
                        texto = _formatear_duracion(valor)
                    else:
                        texto = valor_contador(ejecucion, campo)
                    with ui.element("div").classes("history-summary-item"):
                        ui.label(etiqueta).classes("history-summary-label")
                        ui.label(texto).classes("history-summary-value")

            ui.label("Resultado por fuente").classes("history-section-title mt-4")
            fuentes = ejecucion.get("source_results")
            if not isinstance(fuentes, list) or not fuentes:
                ui.label("No hay resultados de fuente disponibles.").classes("history-run-meta mt-2")
            else:
                with ui.column().classes("history-source-list w-full"):
                    for fuente in fuentes:
                        if not isinstance(fuente, Mapping):
                            continue
                        estado_fuente, clase_fuente = _estado_historial(fuente.get("status"))
                        with ui.element("article").classes("history-source"):
                            with ui.row().classes("history-source-head w-full"):
                                ui.label(
                                    str(fuente.get("name") or fuente.get("source_id") or "Fuente no disponible")
                                ).classes("history-source-name")
                                ui.label(estado_fuente).classes(f"history-badge {clase_fuente}")
                            meta = []
                            cantidad = fuente.get("offer_count")
                            if isinstance(cantidad, int) and not isinstance(cantidad, bool):
                                meta.append(f"{cantidad} ofertas")
                            meta.append(_formatear_duracion(fuente.get("duration_seconds")))
                            ui.label(" · ".join(meta)).classes("history-source-meta")
                            error_fuente = fuente.get("error")
                            if error_fuente:
                                ui.label(str(error_fuente)).classes("history-error")

            excel = ejecucion.get("excel_export")
            if isinstance(excel, Mapping):
                estado_excel = excel.get("status") or "Estado no disponible"
                ui.label(f"Exportación Excel · {estado_excel}").classes("history-section-title mt-4")
                if excel.get("error"):
                    ui.label(str(excel["error"])).classes("history-error")

    with ui.element("div").classes("history-layout w-full"):
        with ui.element("section").classes("panel history-panel"):
            with ui.row().classes("history-section-head w-full"):
                ui.label("Ejecuciones recientes").classes("history-section-title")
                ui.label(f"{len(ejecuciones)} registradas").classes("history-count")
            with ui.column().classes("history-list w-full"):
                for ejecucion in ejecuciones:
                    fuentes = ejecucion.get("selected_sources")
                    texto_fuentes = ", ".join(str(fuente) for fuente in fuentes) if isinstance(fuentes, list) else "Fuentes no disponibles"
                    etiqueta_estado, clase_estado = _estado_historial(ejecucion.get("status"))
                    with ui.row().classes("history-run w-full"):
                        with ui.column().classes("history-run-main grow"):
                            ui.label(_formatear_fecha_historial(ejecucion.get("started_at"))).classes("history-run-date")
                            ui.label(texto_fuentes or "Sin fuentes").classes("history-run-meta")
                            ui.label(
                                f"{valor_contador(ejecucion, 'offers_obtained')} ofertas · "
                                f"{_formatear_duracion(ejecucion.get('duration_seconds'))}"
                            ).classes("history-run-meta")
                        with ui.column().classes("items-end gap-2"):
                            ui.label(etiqueta_estado).classes(f"history-badge {clase_estado}")
                            ui.button("Ver detalle", on_click=lambda item=ejecucion: mostrar_detalle(item)).props(
                                "flat color=cyan-4 no-caps"
                            )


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
