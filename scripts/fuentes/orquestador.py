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
            resultados.append(
                ResultadoFuente(
                    fuente_id=definicion.fuente_id,
                    nombre=definicion.nombre,
                    estado="error",
                    duracion_segundos=max(0.0, perf_counter() - inicio),
                    error=str(error),
                )
            )
        except Exception:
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
