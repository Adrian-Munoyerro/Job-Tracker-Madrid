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
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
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
                "No se pudo cargar la configuración Spain Jobs.",
                diagnostico=diagnosticar_excepcion(error, "source_config"),
            ) from error

        try:
            run_input = construir_entrada_spain_jobs(configuracion)
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo validar el input de Spain Jobs.",
                diagnostico=diagnosticar_excepcion(error, "input_validation"),
            ) from error
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_spain_jobs(
                run_input, max_items=configuracion["maxItems"]
            )
        except ApifyRunError as error:
            raise ErrorAdaptadorFuente(
                str(error),
                diagnostico=error.diagnostico or diagnosticar_excepcion(error, "actor_call"),
            ) from error
        except ApifyConfigurationError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo configurar el cliente de Apify.",
                diagnostico=diagnosticar_excepcion(error, "client_creation"),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo completar Spain Jobs Scraper.",
                diagnostico=getattr(error, "diagnostico", None) or diagnosticar_excepcion(
                    error, "input_validation" if isinstance(error, ValueError) else "actor_call"
                ),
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
                "La respuesta de ejecución Spain Jobs no es válida.",
                diagnostico=diagnosticar_excepcion(
                    ValueError(), "run_response", estado_actor=status, run_id=run_id
                ),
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
                "No se pudieron normalizar ofertas Spain Jobs.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron procesar los resultados de Spain Jobs.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
