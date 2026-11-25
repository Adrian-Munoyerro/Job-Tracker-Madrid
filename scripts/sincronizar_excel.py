"""Sincroniza ofertas y datos personales JSON hacia la copia de trabajo Excel."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Any, Callable

from scripts.cargar_configuracion import cargar_configuracion
from scripts.configuracion_excel import cargar_configuracion_excel
from scripts.consultar_ofertas import consultar_ofertas
from scripts.decisiones_ofertas import (
    DecisionesOfertasError,
    buscar_decision,
    guardar_decision,
    leer_decisiones,
    marcar_sincronizacion_excel_global,
    marcar_sincronizacion_excel_pendiente,
)
from scripts.exportar_excel import exportar_ofertas_excel
from scripts.filtrar_ofertas import filtrar_ofertas


class SincronizacionExcelError(RuntimeError):
    """Error sanitizado de sincronización; los cambios JSON ya están guardados."""


_LOCK_SINCRONIZACION = threading.Lock()


@dataclass
class DependenciasSincronizacionExcel:
    consultar_ofertas: Callable[..., list[dict[str, Any]]] = consultar_ofertas
    cargar_configuracion: Callable[..., dict[str, Any]] = cargar_configuracion
    leer_decisiones: Callable[..., dict[str, Any]] = leer_decisiones
    filtrar_ofertas: Callable[..., dict[str, Any]] = filtrar_ofertas
    exportar: Callable[..., dict[str, Any]] = exportar_ofertas_excel
    cargar_rutas: Callable[..., dict[str, Path | None]] = cargar_configuracion_excel


def sincronizar_excel(*, dependencias: DependenciasSincronizacionExcel | None = None) -> dict[str, Any]:
    """Sincroniza en exclusiva el libro, evitando escrituras concurrentes del proceso."""
    if not _LOCK_SINCRONIZACION.acquire(blocking=False):
        raise SincronizacionExcelError(
            "Ya hay una sincronización Excel en curso. Los cambios JSON se conservan; reintenta al terminar."
        )
    try:
        return _sincronizar_excel_sin_bloqueo(dependencias=dependencias)
    finally:
        _LOCK_SINCRONIZACION.release()


def _sincronizar_excel_sin_bloqueo(
    *, dependencias: DependenciasSincronizacionExcel | None = None
) -> dict[str, Any]:
    """Reexporta el estado persistido completo sin modificar los almacenes JSON."""
    deps = dependencias or DependenciasSincronizacionExcel()
    try:
        rutas = deps.cargar_rutas()
        original, salida = rutas.get("original"), rutas.get("salida")
        if original is None or salida is None:
            raise SincronizacionExcelError(
                "Excel todavía no está configurado. Los cambios JSON se conservan; "
                "indica ambas rutas en Fuentes y vuelve a sincronizar."
            )
        ofertas = deps.consultar_ofertas()
        configuracion = deps.cargar_configuracion()
        decisiones = deps.leer_decisiones()
        clasificacion = deps.filtrar_ofertas(ofertas, configuracion)
        for categoria in ("relevantes", "pendientes_revision", "descartadas"):
            for registro in clasificacion[categoria]:
                oferta = dict(registro["oferta"])
                registro["oferta"] = oferta
                personal = buscar_decision(oferta, decisiones)
                oferta["_datos_personales"] = {
                    "estado_candidatura": personal.get("estado_candidatura", ""),
                    "estado_candidatura_intencion": personal.get(
                        "estado_candidatura_intencion", "preserve"
                    ),
                    "decision": personal.get("decision", "sin_revisar"),
                    "notas": personal.get("notes", ""),
                    "notas_intencion": personal.get("notas_intencion", "preserve"),
                    "decision_definida": personal.get("decision_definida", False),
                }
        return deps.exportar(original, salida, clasificacion)
    except SincronizacionExcelError:
        raise
    except Exception as error:
        raise SincronizacionExcelError(
            "No se pudo sincronizar Excel. Los cambios JSON se conservaron. "
            "Comprueba las rutas y que el libro de salida no esté abierto; después, reintenta."
        ) from error


def guardar_y_sincronizar_decision(
    oferta: dict[str, Any],
    decision: str,
    notes: str,
    estado_candidatura: str,
    *,
    ruta_decisiones: str | Path | None = None,
    estado_candidatura_intencion: str | None = None,
    notas_intencion: str | None = None,
    guardar: Callable[..., dict[str, Any]] = guardar_decision,
    marcar_pendiente: Callable[..., None] = marcar_sincronizacion_excel_pendiente,
    marcar_global: Callable[..., None] = marcar_sincronizacion_excel_global,
    sincronizar: Callable[..., dict[str, Any]] = sincronizar_excel,
) -> dict[str, Any]:
    """Confirma primero JSON y después sincroniza; falla Excel sin revertir JSON."""
    guardado = guardar(
        oferta, decision, notes, ruta_decisiones,
        estado_candidatura=estado_candidatura,
        estado_candidatura_intencion=estado_candidatura_intencion,
        notas_intencion=notas_intencion,
    )
    try:
        resultado_excel = sincronizar()
    except SincronizacionExcelError:
        try:
            marcar_global(True, ruta_decisiones)
            marcar_pendiente(oferta, True, ruta_decisiones)
        except DecisionesOfertasError:
            pass
        return {
            "decision": guardado,
            "excel_sincronizado": False,
            "error": "Los cambios JSON se guardaron, pero Excel quedó pendiente. Comprueba la ruta o cierra el libro y reintenta.",
        }
    try:
        marcar_global(False, ruta_decisiones)
    except DecisionesOfertasError:
        return {
            "decision": guardado,
            "excel_sincronizado": False,
            "error": "Excel se actualizó, pero no se pudo guardar el estado de sincronización.",
            "resultado_excel": resultado_excel,
        }
    return {
        "decision": guardado,
        "excel_sincronizado": True,
        "error": None,
        "resultado_excel": resultado_excel,
    }


def reintentar_sincronizacion_excel(
    oferta: dict[str, Any],
    *,
    ruta_decisiones: str | Path | None = None,
    marcar_pendiente: Callable[..., None] = marcar_sincronizacion_excel_pendiente,
    sincronizar: Callable[..., dict[str, Any]] = sincronizar_excel,
    marcar_global: Callable[..., None] = marcar_sincronizacion_excel_global,
) -> dict[str, Any]:
    """Reintenta exportar el estado persistido y actualiza su indicador pendiente."""
    try:
        resultado = sincronizar()
    except SincronizacionExcelError:
        try:
            marcar_global(True, ruta_decisiones)
            marcar_pendiente(oferta, True, ruta_decisiones)
        except DecisionesOfertasError:
            pass
        return {
            "excel_sincronizado": False,
            "error": "Excel sigue pendiente. Comprueba la ruta o cierra el libro y vuelve a intentarlo.",
            "resultado": None,
        }
    try:
        marcar_global(False, ruta_decisiones)
    except DecisionesOfertasError:
        return {
            "excel_sincronizado": False,
            "error": "Excel se actualizó, pero no se pudo guardar el estado de sincronización.",
            "resultado": resultado,
        }
    return {"excel_sincronizado": True, "error": None, "resultado": resultado}


def sincronizar_excel_despues_busqueda(
    *,
    cargar_rutas: Callable[..., dict[str, Path | None]] = cargar_configuracion_excel,
    sincronizar: Callable[..., dict[str, Any]] = sincronizar_excel,
    marcar_global: Callable[..., None] = marcar_sincronizacion_excel_global,
) -> dict[str, Any]:
    """Mantiene la copia Excel al día tras una búsqueda de NiceGUI si está configurada."""
    try:
        rutas = cargar_rutas()
        if rutas.get("original") is None and rutas.get("salida") is None:
            return {"estado": "sin_configurar", "resultado": None, "error": None}
        resultado = sincronizar()
    except Exception:
        try:
            marcar_global(True)
        except DecisionesOfertasError:
            pass
        return {
            "estado": "pendiente",
            "resultado": None,
            "error": "La búsqueda se guardó en JSON, pero Excel no se actualizó. Revisa la configuración y reintenta desde una oferta.",
        }
    try:
        marcar_global(False)
    except DecisionesOfertasError:
        return {
            "estado": "pendiente",
            "resultado": resultado,
            "error": "Excel se actualizó, pero no se pudo registrar el estado de sincronización.",
        }
    return {"estado": "sincronizado", "resultado": resultado, "error": None}
