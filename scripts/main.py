"""Punto de entrada que coordina importación, deduplicación y filtrado."""

import argparse
from pathlib import Path
import sys
from typing import Sequence, TextIO

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.deduplicar_ofertas import DeduplicacionError, deduplicar_ofertas
from scripts.filtrar_ofertas import filtrar_ofertas, mostrar_resultados
from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas


def _ruta_ofertas_predeterminada() -> Path:
    """Usa el mismo archivo predeterminado que la CLI del importador."""
    return (
        Path(importar_ofertas.__file__).resolve().parent.parent
        / "entrada"
        / "ofertas_demo.json"
    )


def _mostrar_deduplicacion(
    duplicadas_confirmadas: list[dict[str, object]],
    posibles_duplicados: list[dict[str, object]],
    ofertas_conservadas: list[dict[str, object]],
    salida: TextIO,
) -> None:
    """Muestra conteos y trazabilidad devuelta por el módulo deduplicador."""
    print(f"Duplicados confirmados: {len(duplicadas_confirmadas)}", file=salida)
    for duplicado in duplicadas_confirmadas:
        print(
            "  - Índice {indice}: confirmado por {criterio}; conservado índice "
            "{conservado}; clave {clave}".format(
                indice=duplicado["indice_original"],
                criterio=duplicado["criterio"],
                conservado=duplicado["indice_conservado"],
                clave=duplicado["clave"],
            ),
            file=salida,
        )

    print(f"Posibles duplicados: {len(posibles_duplicados)} grupo(s)", file=salida)
    for grupo in posibles_duplicados:
        indices = ", ".join(str(indice) for indice in grupo["indices_originales"])
        print(f"  - Índices originales: {indices}", file=salida)

    print(f"Ofertas conservadas: {len(ofertas_conservadas)}", file=salida)


def main(argv: Sequence[str] | None = None) -> int:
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
    argumentos = parser.parse_args(argv)

    salida = sys.stdout
    errores = sys.stderr
    ruta_ofertas = argumentos.ofertas or _ruta_ofertas_predeterminada()

    try:
        ofertas = cargar_ofertas(ruta_ofertas)
        configuracion = cargar_configuracion(argumentos.configuracion)
        conservadas, confirmadas, posibles = deduplicar_ofertas(ofertas)

        importar_ofertas.mostrar_ofertas(ofertas)
        _mostrar_deduplicacion(confirmadas, posibles, conservadas, salida)

        resultados = filtrar_ofertas(conservadas, configuracion)
        mostrar_resultados(resultados)
    except (FileNotFoundError, OSError, ErrorDatosOfertas, ConfiguracionError,
            DeduplicacionError, ValueError) as error:
        print(f"Error al procesar ofertas: {error}", file=errores)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
