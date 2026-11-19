"""Interfaz CLI ligera para el servicio de búsqueda del proyecto."""

import argparse
from pathlib import Path
import sys
from typing import Sequence

from scripts.filtrar_ofertas import mostrar_resultados
from scripts.servicios.busqueda import ResultadoBusqueda, ejecutar_busqueda


_SOURCE_HEREDADAS = {"json": "json", "apify-infojobs": "infojobs"}


def _parsear_seleccion(argumentos: argparse.Namespace) -> tuple[str, ...]:
    if argumentos.source is not None and argumentos.fuentes is not None:
        raise ValueError("No combines --source con --fuentes.")
    if argumentos.source is not None:
        return (_SOURCE_HEREDADAS[argumentos.source],)
    if argumentos.fuentes is None:
        return ("json",)
    seleccion = tuple(parte.strip() for parte in argumentos.fuentes.split(","))
    if any(not fuente_id for fuente_id in seleccion):
        raise ValueError("La lista de --fuentes contiene un identificador vacío.")
    return seleccion


def _mostrar_estado_ejecucion(fuente_id: str, metadatos: object) -> None:
    """Presenta el progreso de una fuente mientras el servicio la procesa."""
    nombres = {
        "infojobs": "InfoJobs", "tecnoempleo": "Tecnoempleo",
        "linkedin": "LinkedIn", "indeed": "Indeed",
        "spain_jobs": "Spain Jobs Scraper",
    }
    nombre = nombres.get(fuente_id)
    if nombre is None or not isinstance(metadatos, dict):
        return
    print(f"Fuente: Apify ({nombre})", flush=True)
    print(f"Run ID de Apify: {metadatos.get('run_id')}", flush=True)
    print(f"Estado de ejecución: {metadatos.get('status')}", flush=True)
    print("La extracción terminó; el procesamiento todavía está pendiente.", flush=True)


def _mostrar_resultado(resultado: ResultadoBusqueda) -> None:
    if resultado.error_historial:
        print(resultado.error_historial, file=sys.stderr)
    for fuente in resultado.resultados_fuentes:
        linea = (
            f"Fuente {fuente.fuente_id}: {fuente.estado}; ofertas={fuente.cantidad}; "
            f"duración={fuente.duracion_segundos:.3f} s"
        )
        destino = sys.stderr if fuente.estado == "error" else sys.stdout
        if fuente.error:
            print(f"{linea}; error: {fuente.error}", file=destino)
        else:
            print(linea, file=destino)
        if fuente.fuente_id in {
            "infojobs", "tecnoempleo", "linkedin", "indeed", "spain_jobs"
        } and fuente.estado == "exito":
            detalles = resultado.metadatos_ejecucion.get(fuente.fuente_id, {})
            cuenta = detalles.get("records_count", 0)
            print(f"Registros recuperados: {cuenta}")
            print(f"Ofertas normalizadas: {fuente.cantidad}")
            if cuenta == 0:
                print("La ejecución de Apify devolvió cero resultados.")

    if resultado.error:
        if resultado.exportacion_excel and resultado.exportacion_excel.get("estado") == "error":
            mensaje = f"Error al exportar Excel; las ofertas ya se guardaron en el almacenamiento JSON: {resultado.error.split(': ', 1)[-1]}"
        elif resultado.error.startswith("Todas las fuentes"):
            mensaje = resultado.error
        else:
            mensaje = f"Error al procesar ofertas: {resultado.error}"
        print(mensaje, file=sys.stderr)
    if resultado.ruta_almacenamiento is None:
        return

    print(f"Ofertas importadas: {len(resultado.ofertas_importadas)}")
    print(f"Nuevas ofertas: {len(resultado.nuevas_ofertas)}")
    print(f"Ofertas actualizadas: {len(resultado.ofertas_actualizadas)}")
    print(f"Duplicados confirmados: {resultado.duplicadas_confirmadas}")
    print(f"Posibles duplicados: {len(resultado.posibles_duplicados)} grupo(s)")
    print(f"Total almacenado: {resultado.total_almacenado}")
    print(f"Almacenamiento: {resultado.ruta_almacenamiento}")
    if resultado.clasificacion_nuevas:
        mostrar_resultados(resultado.clasificacion_nuevas)
    if resultado.exportacion_excel:
        if resultado.exportacion_excel.get("estado") == "exito":
            resumen = resultado.exportacion_excel
            print(f"Excel exportado: {resumen.get('ruta_salida')}")
            print(
                f"Filas Excel nuevas: {resumen.get('nuevas')}; "
                f"actualizadas: {resumen.get('actualizadas')}; "
                f"total: {resumen.get('total_exportadas')}"
            )


def main(
    argv: Sequence[str] | None = None,
    *,
    ruta_almacenamiento: str | Path | None = None,
) -> int:
    """Interpreta argumentos, delega la búsqueda y presenta el resultado."""
    parser = argparse.ArgumentParser(
        description="Importa, deduplica y filtra ofertas de empleo de varias fuentes."
    )
    parser.add_argument("--ofertas", type=Path, help="JSON de ofertas para la fuente json.")
    parser.add_argument("--configuracion", type=Path, help="Ruta del JSON de configuración.")
    parser.add_argument("--almacenamiento", type=Path, help="Ruta del historial persistente de ofertas.")
    parser.add_argument("--fuentes", help="IDs de fuentes separados por comas.")
    parser.add_argument("--source", choices=tuple(_SOURCE_HEREDADAS), help="Alias de una fuente.")
    parser.add_argument("--confirm-run", action="store_true", help="Confirma fuentes con coste.")
    parser.add_argument("--excel-original", type=Path, help="Libro base para la exportación.")
    parser.add_argument("--excel-salida", type=Path, help="Ruta del libro exportado.")
    argumentos = parser.parse_args(argv)

    try:
        fuentes = _parsear_seleccion(argumentos)
    except ValueError as error:
        print(f"Error de uso: {error}", file=sys.stderr)
        return 2

    resultado = ejecutar_busqueda(
        fuentes=fuentes,
        confirm_run=argumentos.confirm_run,
        ruta_configuracion=argumentos.configuracion,
        ruta_almacenamiento=ruta_almacenamiento or argumentos.almacenamiento,
        ruta_ofertas=argumentos.ofertas,
        ruta_excel_original=argumentos.excel_original,
        ruta_excel_salida=argumentos.excel_salida,
        notificar_ejecucion=_mostrar_estado_ejecucion,
    )
    if resultado.codigo_salida == 2:
        # Los errores de validación del servicio se presentan como errores de uso.
        if resultado.error:
            print(f"Error de uso: {resultado.error}", file=sys.stderr)
        return 2
    _mostrar_resultado(resultado)
    return resultado.codigo_salida


if __name__ == "__main__":
    raise SystemExit(main())
