"""Caso de uso de búsqueda, compartido por CLI y futuras interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence
from uuid import uuid4

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.exportar_excel import ExportacionExcelError, exportar_ofertas_excel
from scripts.filtrar_ofertas import filtrar_ofertas
from scripts.fuentes.contratos import ContextoFuente, ResultadoFuente
from scripts.fuentes.diagnosticos import DiagnosticoTecnicoFuente
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import ErrorRegistroFuentes, RegistroFuentes, REGISTRO_FUENTES
from scripts.historial_ejecuciones import HistorialEjecucionesError, registrar_ejecucion
from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas


NotificadorEjecucion = Callable[[str, Mapping[str, Any]], None]
NotificadorErrorFuente = Callable[[str, DiagnosticoTecnicoFuente], None]


@dataclass
class DependenciasBusqueda:
    """Puntos de integración sustituibles para probar el servicio sin efectos externos."""

    cargar_configuracion: Callable[..., dict[str, Any]] | None = None
    orquestar_fuentes: Callable[..., Any] | None = None
    persistir_ofertas: Callable[..., dict[str, Any]] | None = None
    filtrar_ofertas: Callable[..., dict[str, Any]] | None = None
    exportar_ofertas_excel: Callable[..., dict[str, Any]] | None = None
    registrar_ejecucion: Callable[..., dict[str, Any]] | None = None
    registro_fuentes: RegistroFuentes | None = None

    def __post_init__(self) -> None:
        # Resolver al crear cada instancia también facilita sustituir estos
        # puntos en pruebas y evita capturar dependencias antiguas al importar.
        self.cargar_configuracion = self.cargar_configuracion or cargar_configuracion
        self.orquestar_fuentes = self.orquestar_fuentes or orquestar_fuentes
        self.persistir_ofertas = self.persistir_ofertas or persistir_ofertas
        self.filtrar_ofertas = self.filtrar_ofertas or filtrar_ofertas
        self.exportar_ofertas_excel = self.exportar_ofertas_excel or exportar_ofertas_excel
        self.registrar_ejecucion = self.registrar_ejecucion or registrar_ejecucion
        self.registro_fuentes = self.registro_fuentes or REGISTRO_FUENTES


@dataclass
class ResultadoBusqueda:
    """Resumen estructurado de una búsqueda y de las fases completadas."""

    estado: str = "error"  # exito, parcial o error
    codigo_salida: int = 1
    resultados_fuentes: list[ResultadoFuente] = field(default_factory=list)
    ofertas_importadas: list[dict[str, Any]] = field(default_factory=list)
    nuevas_ofertas: list[dict[str, Any]] = field(default_factory=list)
    ofertas_actualizadas: list[dict[str, Any]] = field(default_factory=list)
    duplicadas_confirmadas: int = 0
    posibles_duplicados: list[Any] = field(default_factory=list)
    clasificacion_nuevas: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    errores_parciales: list[str] = field(default_factory=list)
    error: str | None = None
    ruta_almacenamiento: Path | None = None
    total_almacenado: int | None = None
    exportacion_excel: dict[str, Any] | None = None
    metadatos_ejecucion: dict[str, dict[str, Any]] = field(default_factory=dict)
    execution_id: str | None = None
    error_historial: str | None = None


def _ruta_ofertas_predeterminada() -> Path:
    return Path(importar_ofertas.__file__).resolve().parent.parent / "entrada" / "ofertas_demo.json"


def _resultado_error(mensaje: str, codigo: int = 1) -> ResultadoBusqueda:
    return ResultadoBusqueda(estado="error", codigo_salida=codigo, error=mensaje)


def ejecutar_busqueda(
    *,
    fuentes: Sequence[str] = ("json",),
    confirm_run: bool = False,
    ruta_configuracion: str | Path | None = None,
    ruta_almacenamiento: str | Path | None = None,
    ruta_ofertas: str | Path | None = None,
    ruta_excel_original: str | Path | None = None,
    ruta_excel_salida: str | Path | None = None,
    ruta_historial: str | Path | None = None,
    max_results_per_source: int | None = None,
    notificar_ejecucion: NotificadorEjecucion | None = None,
    notificar_error: NotificadorErrorFuente | None = None,
    dependencias: DependenciasBusqueda | None = None,
) -> ResultadoBusqueda:
    """Ejecuta fuentes seleccionadas y el pipeline común sin consola ni salida de proceso.

    La persistencia se realiza una sola vez con todas las ofertas válidas. Las
    nuevas se clasifican para presentar al usuario; nuevas y actualizadas se
    vuelven a clasificar únicamente si se solicita exportación Excel.
    """
    deps = dependencias or DependenciasBusqueda()
    if max_results_per_source is not None and (
        type(max_results_per_source) is not int or not 1 <= max_results_per_source <= 10
    ):
        return _resultado_error("max_results_per_source debe ser un entero entre 1 y 10.", 2)
    exportar = ruta_excel_original is not None or ruta_excel_salida is not None
    if (ruta_excel_original is None) != (ruta_excel_salida is None):
        return _resultado_error(
            "--excel-original y --excel-salida deben proporcionarse juntos.", 2
        )

    try:
        definiciones = deps.registro_fuentes.validar_seleccion(fuentes)
    except (ErrorRegistroFuentes, TypeError) as error:
        return _resultado_error(str(error), 2)

    ids = {definicion.fuente_id for definicion in definiciones}
    if ruta_ofertas is not None and "json" not in ids:
        return _resultado_error("La ruta de ofertas solo se admite al seleccionar la fuente json.", 2)
    no_confirmadas = [
        fuente.nombre
        for fuente in definiciones
        if (fuente.requiere_confirmacion or fuente.puede_tener_coste) and not confirm_run
    ]
    if no_confirmadas:
        return _resultado_error(
            f"Las fuentes {', '.join(no_confirmadas)} requieren confirmación explícita con --confirm-run.",
            2,
        )

    inicio_utc = datetime.now(timezone.utc)
    inicio_monotonic = perf_counter()
    execution_id = str(uuid4())

    def finalizar(resultado: ResultadoBusqueda) -> ResultadoBusqueda:
        """Registra exactamente una vez el resumen, sin cambiar el resultado de negocio."""
        terminado_utc = datetime.now(timezone.utc)
        resultados_fuente = {item.fuente_id: item for item in resultado.resultados_fuentes}
        resumen_fuentes = []
        for definicion in definiciones:
            fuente = resultados_fuente.get(definicion.fuente_id)
            resumen_fuentes.append({
                "source_id": definicion.fuente_id,
                "name": definicion.nombre,
                "status": "error" if fuente and fuente.estado == "error" else "exito" if fuente else "no_iniciada",
                "offer_count": fuente.cantidad if fuente else 0,
                "duration_seconds": fuente.duracion_segundos if fuente else 0.0,
                "error": fuente.error if fuente else ("La fuente no llegó a iniciarse." if resultado.error else None),
            })
        exportacion = None
        if exportar:
            if resultado.exportacion_excel is not None:
                excel_estado = resultado.exportacion_excel.get("estado")
                exportacion = {
                    "status": "exito" if excel_estado == "exito" else "error",
                    "error": resultado.exportacion_excel.get("error"),
                }
                for origen, destino in (("nuevas", "new_rows"), ("actualizadas", "updated_rows"), ("total_exportadas", "total_rows")):
                    cuenta = resultado.exportacion_excel.get(origen)
                    if type(cuenta) is int and cuenta >= 0:
                        exportacion[destino] = cuenta
            else:
                exportacion = {"status": "no_ejecutada"}
        registro = {
            "execution_id": execution_id,
            "started_at": inicio_utc.isoformat(),
            "finished_at": terminado_utc.isoformat(),
            "duration_seconds": max(0.0, perf_counter() - inicio_monotonic),
            "selected_sources": [fuente.fuente_id for fuente in definiciones],
            "status": {"exito": "success", "parcial": "partial", "error": "failed"}.get(resultado.estado, "failed"),
            "offers_obtained": len(resultado.ofertas_importadas),
            "new_offers": len(resultado.nuevas_ofertas),
            "updated_offers": len(resultado.ofertas_actualizadas),
            "confirmed_duplicates": resultado.duplicadas_confirmadas,
            "possible_duplicate_groups": len(resultado.posibles_duplicados),
            "source_results": resumen_fuentes,
            "excel_export": exportacion,
        }
        resultado.execution_id = execution_id
        try:
            deps.registrar_ejecucion(registro, ruta_historial)
        except Exception:
            # Un fallo del historial nunca oculta ni revierte el resultado de búsqueda.
            resultado.error_historial = "No se pudo registrar esta ejecución en el historial persistente."
        return resultado

    metadatos_ejecucion: dict[str, dict[str, Any]] = {}

    def notificar(fuente_id: str, metadatos: Mapping[str, Any]) -> None:
        # Guardar el Run ID antes de la normalización permite que la interfaz
        # lo presente aunque una fase posterior del adaptador falle.
        metadatos_ejecucion[fuente_id] = dict(metadatos)
        if notificar_ejecucion is not None:
            notificar_ejecucion(fuente_id, metadatos)

    try:
        configuracion = deps.cargar_configuracion(ruta_configuracion)
    except (ConfiguracionError, FileNotFoundError, OSError, ValueError) as error:
        resultado = _resultado_error(str(error))
        resultado.metadatos_ejecucion = metadatos_ejecucion
        return finalizar(resultado)
    except Exception:
        resultado = _resultado_error("Error interno al cargar la configuración.")
        resultado.metadatos_ejecucion = metadatos_ejecucion
        return finalizar(resultado)

    contexto = ContextoFuente(
        ruta_ofertas=Path(ruta_ofertas) if ruta_ofertas is not None else _ruta_ofertas_predeterminada(),
        confirm_run=confirm_run,
        notificar_ejecucion=notificar,
        notificar_error=notificar_error,
        max_results_per_source=max_results_per_source,
    )
    try:
        orquestacion = deps.orquestar_fuentes(fuentes, contexto, deps.registro_fuentes)
    except (ErrorRegistroFuentes, ValueError) as error:
        resultado = _resultado_error(str(error), 2)
        resultado.metadatos_ejecucion = metadatos_ejecucion
        return finalizar(resultado)
    except Exception:
        resultado = _resultado_error("Error interno al coordinar las fuentes.")
        resultado.metadatos_ejecucion = metadatos_ejecucion
        return finalizar(resultado)

    resultado = ResultadoBusqueda(
        resultados_fuentes=orquestacion.fuentes,
        ofertas_importadas=orquestacion.ofertas,
        errores_parciales=[
            f"{fuente.fuente_id}: {fuente.error}"
            for fuente in orquestacion.fuentes
            if fuente.estado == "error"
        ],
        metadatos_ejecucion=metadatos_ejecucion,
    )
    if not orquestacion.fuentes_exitosas:
        resultado.error = "Todas las fuentes seleccionadas fallaron; no se persistieron ofertas."
        return finalizar(resultado)

    try:
        estado = deps.persistir_ofertas(orquestacion.ofertas, ruta_almacenamiento)
        resultado.nuevas_ofertas = estado["nuevas_ofertas"]
        resultado.ofertas_actualizadas = estado["ofertas_actualizadas"]
        resultado.posibles_duplicados = estado["posibles_duplicados"]
        resultado.total_almacenado = estado["total_almacenado"]
        resultado.ruta_almacenamiento = Path(estado["ruta_almacenamiento"])
        resultado.duplicadas_confirmadas = max(
            0,
            len(orquestacion.ofertas)
            - len(resultado.nuevas_ofertas)
            - len(resultado.ofertas_actualizadas),
        )
        resultados_nuevos = deps.filtrar_ofertas(resultado.nuevas_ofertas, configuracion)
        resultado.clasificacion_nuevas = resultados_nuevos

        if exportar:
            ofertas_con_historial = (
                estado["nuevas_ofertas_con_metadatos"]
                + estado["ofertas_actualizadas_con_metadatos"]
            )
            resultados_excel = deps.filtrar_ofertas(ofertas_con_historial, configuracion)
            resumen = deps.exportar_ofertas_excel(
                ruta_excel_original, ruta_excel_salida, resultados_excel
            )
            resultado.exportacion_excel = {"estado": "exito", **resumen}
    except ExportacionExcelError as error:
        resultado.error = (
            "Falló la exportación Excel después de guardar las ofertas en el almacenamiento JSON: "
            f"{error}"
        )
        resultado.exportacion_excel = {"estado": "error", "error": str(error)}
        resultado.estado = "error"
        return finalizar(resultado)
    except (PersistenciaError, FileNotFoundError, OSError, ValueError, KeyError, TypeError) as error:
        resultado.error = str(error)
        resultado.estado = "error"
        return finalizar(resultado)
    except Exception:
        resultado.error = "Error interno al completar el procesamiento de la búsqueda."
        resultado.estado = "error"
        return finalizar(resultado)

    resultado.estado = "parcial" if resultado.errores_parciales else "exito"
    resultado.codigo_salida = 1 if resultado.errores_parciales else 0
    return finalizar(resultado)
