"""Adaptador de InfoJobs que reutiliza el ejecutor y normalizador existentes."""

from datetime import datetime, timezone
from typing import Any

from scripts.ejecutar_infojobs import RUN_INPUT
from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_infojobs
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
from scripts.fuentes.infojobs import InfoJobsDataError, normalizar_ofertas_infojobs
from scripts.perfil_busqueda import (
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    perfil_con_limite_contexto,
)


class AdaptadorInfoJobs:
    """Ejecuta InfoJobs solo tras confirmación y devuelve ofertas normalizadas."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente(
                "InfoJobs requiere confirmación explícita con --confirm-run."
            )

        try:
            perfil = perfil_con_limite_contexto(cargar_perfil_busqueda(), contexto)
        except PerfilBusquedaError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar el perfil de búsqueda.",
                diagnostico=diagnosticar_excepcion(error, "profile_load"),
            ) from error

        # InfoJobs acepta una sola query documentada. Sin operadores OR
        # documentados, se usa el primer término sin lanzar ejecuciones extra.
        try:
            max_items = perfil["max_results_per_source"]
            run_input = RUN_INPUT.copy()
            run_input["query"] = perfil["keywords"][0]
            run_input["maxItems"] = max_items
            run_input["province"] = perfil["location"].casefold()
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo validar el input de InfoJobs.",
                diagnostico=diagnosticar_excepcion(error, "input_validation"),
            ) from error
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_infojobs(
                run_input, max_items=max_items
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
            fase = "input_validation" if isinstance(error, ValueError) else "actor_call"
            raise ErrorAdaptadorFuente(
                "No se pudo completar InfoJobs.",
                diagnostico=getattr(error, "diagnostico", None) or diagnosticar_excepcion(error, fase),
            ) from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if (
            not isinstance(registros, list)
            or not isinstance(run_id, str)
            or not isinstance(status, str)
        ):
            raise ErrorAdaptadorFuente(
                "La respuesta de ejecución de InfoJobs no es válida.",
                diagnostico=diagnosticar_excepcion(
                    ValueError(), "run_response", estado_actor=status, run_id=run_id
                ),
            )

        if contexto.notificar_ejecucion is not None:
            contexto.notificar_ejecucion(
                "infojobs",
                {
                    "run_id": run_id,
                    "status": status,
                    "records_count": len(registros),
                },
            )

        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            return normalizar_ofertas_infojobs(
                registros,
                {"run_id": run_id, "captured_at": captured_at},
            )
        except InfoJobsDataError as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron normalizar ofertas de InfoJobs.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron procesar los resultados de InfoJobs.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
