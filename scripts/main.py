"""Punto de entrada que coordina importación, deduplicación y filtrado."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Sequence

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.filtrar_ofertas import filtrar_ofertas, mostrar_resultados
from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas
from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas
from scripts.ejecutar_infojobs import MAX_ITEMS, RUN_INPUT
from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_infojobs
from scripts.fuentes.infojobs import InfoJobsDataError, normalizar_ofertas_infojobs
from scripts.exportar_excel import ExportacionExcelError, exportar_ofertas_excel


def _ruta_ofertas_predeterminada() -> Path:
    """Usa el mismo archivo predeterminado que la CLI del importador."""
    return (
        Path(importar_ofertas.__file__).resolve().parent.parent
        / "entrada"
        / "ofertas_demo.json"
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    ruta_almacenamiento: str | Path | None = None,
) -> int:
    """Ejecuta el flujo completo y devuelve un código de salida comprobable.

    ``argv`` puede proporcionarse desde una prueba; si se omite, se leen los
    argumentos normales de la línea de comandos.
    """
    parser = argparse.ArgumentParser(
        description="Importa, deduplica y filtra ofertas de empleo."
    )
    parser.add_argument(
        "--ofertas",
        type=Path,
        help="JSON de ofertas (por defecto: entrada/ofertas_demo.json del proyecto).",
    )
    parser.add_argument(
        "--configuracion",
        type=Path,
        help="JSON de configuración (por defecto: config.json o config.example.json).",
    )
    parser.add_argument(
        "--source", choices=("json", "apify-infojobs"), default="json",
        help="Fuente de ofertas (por defecto: json).",
    )
    parser.add_argument(
        "--confirm-run", action="store_true",
        help="confirma el inicio de una ejecución del Actor de InfoJobs.",
    )
    parser.add_argument(
        "--excel-original",
        type=Path,
        help="Libro Excel original que se copiará como base de la exportación.",
    )
    parser.add_argument(
        "--excel-salida",
        type=Path,
        help="Ruta del libro de salida; debe ser distinta del original.",
    )
    argumentos = parser.parse_args(argv)

    salida = sys.stdout
    errores = sys.stderr
    ruta_ofertas = argumentos.ofertas or _ruta_ofertas_predeterminada()

    if (argumentos.excel_original is None) != (argumentos.excel_salida is None):
        print(
            "Error de uso: --excel-original y --excel-salida deben proporcionarse juntos.",
            file=errores,
        )
        return 2

    if argumentos.source == "apify-infojobs" and not argumentos.confirm_run:
        print(
            "Aviso: no se inició ninguna ejecución de Apify. "
            "Añade --confirm-run para confirmar.",
            file=errores,
        )
        return 2

    try:
        datos_ejecucion = None
        if argumentos.source == "json":
            ofertas = cargar_ofertas(ruta_ofertas)
            configuracion = cargar_configuracion(argumentos.configuracion)
        else:
            configuracion = cargar_configuracion(argumentos.configuracion)
            datos_ejecucion = ejecutar_actor_infojobs(
                RUN_INPUT.copy(), max_items=MAX_ITEMS
            )
            print(f"Run ID de Apify: {datos_ejecucion['run_id']}", file=salida, flush=True)
            print(f"Estado de ejecución: {datos_ejecucion['status']}", file=salida, flush=True)
            print(
                "La extracción terminó; el procesamiento todavía está pendiente.",
                file=salida,
                flush=True,
            )
            captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            ofertas = normalizar_ofertas_infojobs(
                datos_ejecucion["records"],
                {"run_id": datos_ejecucion["run_id"], "captured_at": captured_at},
            )
        estado = persistir_ofertas(ofertas, ruta_almacenamiento)

        nuevas = estado["nuevas_ofertas"]
        actualizadas = estado["ofertas_actualizadas"]
        duplicadas_confirmadas = max(0, len(ofertas) - len(nuevas) - len(actualizadas))
        posibles = estado["posibles_duplicados"]
        if datos_ejecucion is not None:
            print("Fuente: Apify (InfoJobs)", file=salida)
            print(f"Registros recuperados: {len(datos_ejecucion['records'])}", file=salida)
            print(f"Ofertas normalizadas: {len(ofertas)}", file=salida)
        print(f"Ofertas importadas: {len(ofertas)}", file=salida)
        print(f"Nuevas ofertas: {len(nuevas)}", file=salida)
        print(f"Ofertas actualizadas: {len(actualizadas)}", file=salida)
        if datos_ejecucion is not None:
            print("Las actualizadas ya estaban almacenadas; se refrescó su detección.", file=salida)
        print(f"Duplicados confirmados: {duplicadas_confirmadas}", file=salida)
        print(f"Posibles duplicados: {len(posibles)} grupo(s)", file=salida)
        print(f"Total almacenado: {estado['total_almacenado']}", file=salida)
        print(f"Almacenamiento: {estado['ruta_almacenamiento']}", file=salida)
        if datos_ejecucion is not None and not datos_ejecucion["records"]:
            print("La ejecución de Apify devolvió cero resultados.", file=salida)

        resultados = filtrar_ofertas(nuevas, configuracion)
        mostrar_resultados(resultados)
        if argumentos.excel_original is not None and argumentos.excel_salida is not None:
            ofertas_para_excel = (
                estado["nuevas_ofertas_con_metadatos"]
                + estado["ofertas_actualizadas_con_metadatos"]
            )
            resultados_excel = filtrar_ofertas(ofertas_para_excel, configuracion)
            resumen_excel = exportar_ofertas_excel(
                argumentos.excel_original,
                argumentos.excel_salida,
                resultados_excel,
            )
            print(f"Excel exportado: {resumen_excel['ruta_salida']}", file=salida)
            print(
                f"Filas Excel nuevas: {resumen_excel['nuevas']}; "
                f"actualizadas: {resumen_excel['actualizadas']}; "
                f"total: {resumen_excel['total_exportadas']}",
                file=salida,
            )
    except ExportacionExcelError as error:
        print(
            "Error al exportar Excel; las ofertas ya se guardaron en el almacenamiento JSON: "
            f"{error}",
            file=errores,
        )
        return 1
    except (FileNotFoundError, OSError, ErrorDatosOfertas, ConfiguracionError,
            PersistenciaError, ApifyConfigurationError, ApifyRunError,
            InfoJobsDataError, ValueError) as error:
        print(f"Error al procesar ofertas: {error}", file=errores)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
