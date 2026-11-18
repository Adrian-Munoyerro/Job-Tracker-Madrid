"""Adaptador de InfoJobs que reutiliza el ejecutor y normalizador existentes."""

from datetime import datetime, timezone
from typing import Any

from scripts.ejecutar_infojobs import RUN_INPUT
from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_infojobs
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.infojobs import InfoJobsDataError, normalizar_ofertas_infojobs
from scripts.perfil_busqueda import PerfilBusquedaError, cargar_perfil_busqueda


class AdaptadorInfoJobs:
    """Ejecuta InfoJobs solo tras confirmación y devuelve ofertas normalizadas."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente(
                "InfoJobs requiere confirmación explícita con --confirm-run."
            )

        try:
            perfil = cargar_perfil_busqueda()
        except PerfilBusquedaError as error:
            raise ErrorAdaptadorFuente(f"No se pudo cargar el perfil de búsqueda: {error}") from error

        # InfoJobs acepta una sola query documentada. Sin operadores OR
        # documentados, se usa el primer término sin lanzar ejecuciones extra.
        max_items = perfil["max_results_per_source"]
        run_input = RUN_INPUT.copy()
        run_input["query"] = perfil["keywords"][0]
        run_input["maxItems"] = max_items
        run_input["province"] = perfil["location"].casefold()
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_infojobs(
                run_input, max_items=max_items
            )
        except (ApifyConfigurationError, ApifyRunError) as error:
            raise ErrorAdaptadorFuente(str(error)) from error
        except Exception as error:
            raise ErrorAdaptadorFuente("No se pudo completar la ejecución de InfoJobs.") from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if (
            not isinstance(registros, list)
            or not isinstance(run_id, str)
            or not isinstance(status, str)
        ):
            raise ErrorAdaptadorFuente("La respuesta de ejecución de InfoJobs no es válida.")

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
                f"No se pudieron normalizar ofertas de InfoJobs: {error}"
            ) from error
