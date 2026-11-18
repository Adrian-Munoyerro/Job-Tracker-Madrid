"""Punto de entrada que coordina fuentes, persistencia, filtrado y Excel."""

import argparse
from pathlib import Path
import sys
from typing import Sequence

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.filtrar_ofertas import filtrar_ofertas, mostrar_resultados
from scripts.fuentes.contratos import ContextoFuente
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import ErrorRegistroFuentes, REGISTRO_FUENTES
from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas
from scripts.exportar_excel import ExportacionExcelError, exportar_ofertas_excel


_SOURCE_HEREDADAS = {
    "json": "json",
    "apify-infojobs": "infojobs",
}


def _ruta_ofertas_predeterminada() -> Path:
    """Usa el mismo archivo predeterminado que la CLI del importador."""
    return (
        Path(importar_ofertas.__file__).resolve().parent.parent
        / "entrada"
        / "ofertas_demo.json"
    )


def _parsear_seleccion(argumentos: argparse.Namespace) -> tuple[str, ...]:
    if argumentos.source is not None and argumentos.fuentes is not None:
        raise ErrorRegistroFuentes("No combines --source con --fuentes.")
    if argumentos.source is not None:
        return (_SOURCE_HEREDADAS[argumentos.source],)
    if argumentos.fuentes is None:
        return ("json",)

    seleccion = tuple(parte.strip() for parte in argumentos.fuentes.split(","))
    if any(not fuente_id for fuente_id in seleccion):
        raise ErrorRegistroFuentes("La lista de --fuentes contiene un identificador vacío.")
    return seleccion


def main(
    argv: Sequence[str] | None = None,
    *,
    ruta_almacenamiento: str | Path | None = None,
) -> int:
    """Ejecuta las fuentes seleccionadas y devuelve un código comprobable."""
    parser = argparse.ArgumentParser(
        description="Importa, deduplica y filtra ofertas de empleo de varias fuentes."
    )
    parser.add_argument(
        "--ofertas",
        type=Path,
        help="JSON de ofertas para la fuente json (por defecto: entrada/ofertas_demo.json).",
    )
    parser.add_argument(
        "--configuracion",
        type=Path,
        help="JSON de configuración del filtrado (por defecto: config.json o config.example.json).",
    )
    parser.add_argument(
        "--fuentes",
        help="IDs de fuentes separados por comas (por ejemplo: json,infojobs).",
    )
    parser.add_argument(
        "--source",
        choices=tuple(_SOURCE_HEREDADAS),
        help="Alias temporal de compatibilidad para una única fuente.",
    )
    parser.add_argument(
        "--confirm-run",
        action="store_true",
        help="confirma la ejecución de fuentes que pueden generar cargos, como InfoJobs.",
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

    if (argumentos.excel_original is None) != (argumentos.excel_salida is None):
        print(
            "Error de uso: --excel-original y --excel-salida deben proporcionarse juntos.",
            file=errores,
        )
        return 2

    try:
        seleccion = _parsear_seleccion(argumentos)
        definiciones = REGISTRO_FUENTES.validar_seleccion(seleccion)
    except ErrorRegistroFuentes as error:
        print(f"Error de uso: {error}", file=errores)
        return 2

    ids_seleccionados = tuple(fuente.fuente_id for fuente in definiciones)
    if argumentos.ofertas is not None and "json" not in ids_seleccionados:
        print(
            "Error de uso: --ofertas solo puede utilizarse cuando se selecciona la fuente json.",
            file=errores,
        )
        return 2

    fuentes_sin_confirmar = [
        fuente.nombre
        for fuente in definiciones
        if (fuente.requiere_confirmacion or fuente.puede_tener_coste)
        and not argumentos.confirm_run
    ]
    if fuentes_sin_confirmar:
        print(
            "Aviso: no se inició ninguna fuente. "
            f"{', '.join(fuentes_sin_confirmar)} requiere --confirm-run.",
            file=errores,
        )
        return 2

    ruta_ofertas = argumentos.ofertas or _ruta_ofertas_predeterminada()

    try:
        configuracion = cargar_configuracion(argumentos.configuracion)
        metadatos_ejecucion: dict[str, dict[str, object]] = {}

        def notificar_ejecucion(fuente_id: str, metadatos: object) -> None:
            if fuente_id != "infojobs" or not isinstance(metadatos, dict):
                return
            metadatos_ejecucion[fuente_id] = dict(metadatos)
            print("Fuente: Apify (InfoJobs)", file=salida, flush=True)
            print(f"Run ID de Apify: {metadatos.get('run_id')}", file=salida, flush=True)
            print(f"Estado de ejecución: {metadatos.get('status')}", file=salida, flush=True)
            print(
                "La extracción terminó; el procesamiento todavía está pendiente.",
                file=salida,
                flush=True,
            )

        resultado_fuentes = orquestar_fuentes(
            seleccion,
            ContextoFuente(
                ruta_ofertas=ruta_ofertas,
                confirm_run=argumentos.confirm_run,
                notificar_ejecucion=notificar_ejecucion,
            ),
        )

        for resultado_fuente in resultado_fuentes.fuentes:
            linea = (
                f"Fuente {resultado_fuente.fuente_id}: {resultado_fuente.estado}; "
                f"ofertas={resultado_fuente.cantidad}; "
                f"duración={resultado_fuente.duracion_segundos:.3f} s"
            )
            if resultado_fuente.estado == "error":
                print(f"{linea}; error: {resultado_fuente.error}", file=errores)
            else:
                print(linea, file=salida)
                if resultado_fuente.fuente_id == "infojobs":
                    detalles = metadatos_ejecucion.get("infojobs", {})
                    registros_recuperados = detalles.get("records_count", 0)
                    print(
                        f"Registros recuperados: {registros_recuperados}",
                        file=salida,
                    )
                    print(
                        f"Ofertas normalizadas: {resultado_fuente.cantidad}",
                        file=salida,
                    )
                    if registros_recuperados == 0:
                        print("La ejecución de Apify devolvió cero resultados.", file=salida)

        if not resultado_fuentes.fuentes_exitosas:
            print(
                "Todas las fuentes seleccionadas fallaron; no se persistieron ofertas.",
                file=errores,
            )
            return 1

        ofertas = resultado_fuentes.ofertas
        estado = persistir_ofertas(ofertas, ruta_almacenamiento)

        nuevas = estado["nuevas_ofertas"]
        actualizadas = estado["ofertas_actualizadas"]
        duplicadas_confirmadas = max(0, len(ofertas) - len(nuevas) - len(actualizadas))
        posibles = estado["posibles_duplicados"]
        print(f"Ofertas importadas: {len(ofertas)}", file=salida)
        print(f"Nuevas ofertas: {len(nuevas)}", file=salida)
        print(f"Ofertas actualizadas: {len(actualizadas)}", file=salida)
        print(f"Duplicados confirmados: {duplicadas_confirmadas}", file=salida)
        print(f"Posibles duplicados: {len(posibles)} grupo(s)", file=salida)
        print(f"Total almacenado: {estado['total_almacenado']}", file=salida)
        print(f"Almacenamiento: {estado['ruta_almacenamiento']}", file=salida)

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
    except (FileNotFoundError, OSError, ConfiguracionError, PersistenciaError, ValueError) as error:
        print(f"Error al procesar ofertas: {error}", file=errores)
        return 1

    return 1 if resultado_fuentes.tiene_errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
