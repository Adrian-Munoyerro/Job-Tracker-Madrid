"""Caso de uso de búsqueda, compartido por CLI y futuras interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.exportar_excel import ExportacionExcelError, exportar_ofertas_excel
from scripts.filtrar_ofertas import filtrar_ofertas
from scripts.fuentes.contratos import ContextoFuente, ResultadoFuente
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import ErrorRegistroFuentes, RegistroFuentes, REGISTRO_FUENTES
from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas


NotificadorEjecucion = Callable[[str, Mapping[str, Any]], None]


@dataclass
class DependenciasBusqueda:
    """Puntos de integración sustituibles para probar el servicio sin efectos externos."""

    cargar_configuracion: Callable[..., dict[str, Any]] | None = None
    orquestar_fuentes: Callable[..., Any] | None = None
    persistir_ofertas: Callable[..., dict[str, Any]] | None = None
    filtrar_ofertas: Callable[..., dict[str, Any]] | None = None
    exportar_ofertas_excel: Callable[..., dict[str, Any]] | None = None
    registro_fuentes: RegistroFuentes | None = None

    def __post_init__(self) -> None:
        # Resolver al crear cada instancia también facilita sustituir estos
        # puntos en pruebas y evita capturar dependencias antiguas al importar.
        self.cargar_configuracion = self.cargar_configuracion or cargar_configuracion
        self.orquestar_fuentes = self.orquestar_fuentes or orquestar_fuentes
        self.persistir_ofertas = self.persistir_ofertas or persistir_ofertas
        self.filtrar_ofertas = self.filtrar_ofertas or filtrar_ofertas
        self.exportar_ofertas_excel = self.exportar_ofertas_excel or exportar_ofertas_excel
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
    notificar_ejecucion: NotificadorEjecucion | None = None,
    dependencias: DependenciasBusqueda | None = None,
) -> ResultadoBusqueda:
    """Ejecuta fuentes seleccionadas y el pipeline común sin consola ni salida de proceso.

    La persistencia se realiza una sola vez con todas las ofertas válidas. Las
    nuevas se clasifican para presentar al usuario; nuevas y actualizadas se
    vuelven a clasificar únicamente si se solicita exportación Excel.
    """
    deps = dependencias or DependenciasBusqueda()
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
        return resultado

    contexto = ContextoFuente(
        ruta_ofertas=Path(ruta_ofertas) if ruta_ofertas is not None else _ruta_ofertas_predeterminada(),
        confirm_run=confirm_run,
        notificar_ejecucion=notificar,
    )
    try:
        orquestacion = deps.orquestar_fuentes(fuentes, contexto, deps.registro_fuentes)
    except (ErrorRegistroFuentes, ValueError) as error:
        resultado = _resultado_error(str(error), 2)
        resultado.metadatos_ejecucion = metadatos_ejecucion
        return resultado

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
        return resultado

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
        return resultado
    except (PersistenciaError, FileNotFoundError, OSError, ValueError, KeyError, TypeError) as error:
        resultado.error = str(error)
        resultado.estado = "error"
        return resultado

    resultado.estado = "parcial" if resultado.errores_parciales else "exito"
    resultado.codigo_salida = 1 if resultado.errores_parciales else 0
    return resultado
