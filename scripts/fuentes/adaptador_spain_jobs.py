"""Adaptador de búsqueda para Spain Jobs Scraper (cuatro portales en un run)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.fuentes.apify import (
    ApifyConfigurationError,
    ApifyRunError,
    ejecutar_actor_spain_jobs,
)
from scripts.fuentes.configuracion_spain_jobs import (
    ConfiguracionSpainJobsError,
    cargar_configuracion_spain_jobs,
)
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.spain_jobs import SpainJobsDataError, normalizar_ofertas_spain_jobs


def construir_entrada_spain_jobs(configuracion: dict[str, Any]) -> dict[str, Any]:
    """Construye el único input documentado; ``maxItems`` es global a los portales."""
    campos = (
        "keywords", "location", "sources", "publishedWithinDays", "maxItems",
        "remote", "includeDescriptions", "onlyNew",
    )
    return {campo: configuracion[campo] for campo in campos}


class AdaptadorSpainJobs:
    """Exige confirmación, ejecuta una vez el Actor y devuelve ofertas comunes."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente(
                "Spain Jobs Scraper requiere confirmación explícita con --confirm-run."
            )
        try:
            configuracion = cargar_configuracion_spain_jobs()
        except ConfiguracionSpainJobsError as error:
            raise ErrorAdaptadorFuente(
                f"No se pudo cargar la configuración Spain Jobs: {error}"
            ) from error

        run_input = construir_entrada_spain_jobs(configuracion)
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_spain_jobs(
                run_input, max_items=configuracion["maxItems"]
            )
        except (ApifyConfigurationError, ApifyRunError) as error:
            raise ErrorAdaptadorFuente(str(error)) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo completar la ejecución de Spain Jobs Scraper."
            ) from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if (
            not isinstance(registros, list)
            or not isinstance(run_id, str)
            or not run_id.strip()
            or status != "SUCCEEDED"
        ):
            raise ErrorAdaptadorFuente(
                "La respuesta de ejecución Spain Jobs no es válida."
            )
        if contexto.notificar_ejecucion is not None:
            contexto.notificar_ejecucion(
                "spain_jobs",
                {"run_id": run_id, "status": status, "records_count": len(registros)},
            )
        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            return normalizar_ofertas_spain_jobs(
                registros, {"run_id": run_id, "captured_at": captured_at}
            )
        except SpainJobsDataError as error:
            raise ErrorAdaptadorFuente(
                f"No se pudieron normalizar ofertas Spain Jobs: {error}"
            ) from error
