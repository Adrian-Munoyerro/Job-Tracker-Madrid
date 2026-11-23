"""Ejecución secuencial y aislada de fuentes seleccionadas."""

from __future__ import annotations

from time import perf_counter
from typing import Iterable

from scripts.fuentes.contratos import (
    ContextoFuente,
    ErrorAdaptadorFuente,
    Oferta,
    ResultadoFuente,
    ResultadoOrquestacion,
)
from scripts.fuentes.diagnosticos import DiagnosticoTecnicoFuente, diagnosticar_excepcion
from scripts.fuentes.registro import ErrorRegistroFuentes, RegistroFuentes, REGISTRO_FUENTES


def orquestar_fuentes(
    seleccion: Iterable[str],
    contexto: ContextoFuente,
    registro: RegistroFuentes = REGISTRO_FUENTES,
) -> ResultadoOrquestacion:
    """Ejecuta solo lo seleccionado y conserva resultados válidos ante fallos parciales.

    La selección completa y las confirmaciones se validan antes de crear cualquier
    adaptador. Las excepciones no controladas se sustituyen por un mensaje genérico
    para no exponer respuestas, tokens u otros datos internos.
    """
    definiciones = registro.validar_seleccion(seleccion)
    sin_confirmar = [
        fuente.nombre
        for fuente in definiciones
        if (fuente.requiere_confirmacion or fuente.puede_tener_coste)
        and not contexto.confirm_run
    ]
    if sin_confirmar:
        nombres = ", ".join(sin_confirmar)
        raise ErrorRegistroFuentes(
            f"Las fuentes {nombres} requieren confirmación explícita con --confirm-run."
        )

    resultados: list[ResultadoFuente] = []
    ofertas_agregadas: list[Oferta] = []

    def notificar_fallo(fuente_id: str, diagnostico: DiagnosticoTecnicoFuente) -> None:
        if contexto.notificar_error is None:
            return
        try:
            contexto.notificar_error(fuente_id, diagnostico)
        except Exception:
            # Un fallo del canal de observabilidad no debe abortar la búsqueda.
            pass

    for definicion in definiciones:
        inicio = perf_counter()
        try:
            adaptador = definicion.crear_adaptador()
            ofertas = adaptador.ejecutar(contexto)
            if not isinstance(ofertas, list) or any(
                not isinstance(oferta, dict) for oferta in ofertas
            ):
                raise ErrorAdaptadorFuente(
                    "El adaptador devolvió una lista de ofertas con formato no válido."
                )
        except ErrorAdaptadorFuente as error:
            diagnostico = error.diagnostico or diagnosticar_excepcion(error, "adapter")
            notificar_fallo(definicion.fuente_id, diagnostico)
            resultados.append(
                ResultadoFuente(
                    fuente_id=definicion.fuente_id,
                    nombre=definicion.nombre,
                    estado="error",
                    duracion_segundos=max(0.0, perf_counter() - inicio),
                    error=str(error),
                )
            )
        except Exception as error:
            notificar_fallo(
                definicion.fuente_id,
                diagnosticar_excepcion(error, "adapter_execution"),
            )
            resultados.append(
                ResultadoFuente(
                    fuente_id=definicion.fuente_id,
                    nombre=definicion.nombre,
                    estado="error",
                    duracion_segundos=max(0.0, perf_counter() - inicio),
                    error="Error interno al ejecutar el adaptador.",
                )
            )
        else:
            ofertas_agregadas.extend(ofertas)
            resultados.append(
                ResultadoFuente(
                    fuente_id=definicion.fuente_id,
                    nombre=definicion.nombre,
                    estado="exito",
                    ofertas=ofertas,
                    duracion_segundos=max(0.0, perf_counter() - inicio),
                )
            )

    return ResultadoOrquestacion(ofertas=ofertas_agregadas, fuentes=resultados)
