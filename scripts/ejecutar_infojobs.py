"""Ejecución controlada de una búsqueda pequeña en el Actor de InfoJobs."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from typing import Any

from scripts.fuentes.apify import (
    ApifyConfigurationError,
    ApifyRunError,
    ejecutar_actor_infojobs,
)
from scripts.fuentes.infojobs import InfoJobsDataError, normalizar_ofertas_infojobs


MAX_ITEMS = 5
RUN_INPUT: dict[str, Any] = {
    "query": "administrador de sistemas junior",
    "maxItems": 5,
    "sortBy": "recent",
    "sinceDate": "last-7-days",
    "province": "madrid",
    "categories": ["it-telecom"],
    "city": "",
    "radius": 0,
    "teleworking": [],
    "contractTypes": [],
    "workDays": [],
    "studies": [],
    "experienceMin": [],
    "salaryMin": 0,
    "salaryPeriod": "year",
}


def main(argumentos: list[str] | None = None) -> int:
    """Ejecuta la búsqueda solo tras confirmación explícita por CLI."""
    parser = argparse.ArgumentParser(
        description="Ejecuta una búsqueda limitada en el Actor de InfoJobs."
    )
    parser.add_argument(
        "--confirm-run",
        action="store_true",
        help="confirma que se inicie la ejecución del Actor, que puede generar cargos",
    )
    opciones = parser.parse_args(argumentos)
    if not opciones.confirm_run:
        print("Aviso: no se inició ninguna ejecución. Añade --confirm-run para confirmar.")
        return 2

    try:
        resultado = ejecutar_actor_infojobs(RUN_INPUT, max_items=MAX_ITEMS)
        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ofertas = normalizar_ofertas_infojobs(
            resultado["records"],
            {"run_id": resultado["run_id"], "captured_at": captured_at},
        )
    except (ApifyConfigurationError, ApifyRunError, InfoJobsDataError) as error:
        print(f"No se pudo completar la extracción de InfoJobs: {error}", file=sys.stderr)
        return 1

    registros = resultado["records"]
    print(f"Identificador de ejecución: {resultado['run_id']}")
    print(f"Estado: {resultado['status']}")
    print(f"Resultados recuperados: {len(registros)}")
    print(f"Ofertas normalizadas: {len(ofertas)}")
    if not registros:
        print("La ejecución devolvió cero resultados.")

    for indice, oferta in enumerate(ofertas, start=1):
        print(
            f"{indice}. {oferta['title']} | {oferta['company']} | "
            f"{oferta['location']} | {oferta['published']} | {oferta['url']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
