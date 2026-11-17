"""Punto de entrada que coordina importación, deduplicación y filtrado."""

import argparse
from pathlib import Path
import sys
from typing import Sequence

from scripts import importar_ofertas
from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.filtrar_ofertas import filtrar_ofertas, mostrar_resultados
from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas
from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas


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
    argumentos = parser.parse_args(argv)

    salida = sys.stdout
    errores = sys.stderr
    ruta_ofertas = argumentos.ofertas or _ruta_ofertas_predeterminada()

    try:
        ofertas = cargar_ofertas(ruta_ofertas)
        configuracion = cargar_configuracion(argumentos.configuracion)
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
    except (FileNotFoundError, OSError, ErrorDatosOfertas, ConfiguracionError,
            PersistenciaError, ValueError) as error:
        print(f"Error al procesar ofertas: {error}", file=errores)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
