"""Adaptador independiente para ejecutar y normalizar LinkedIn mediante Apify."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_linkedin
from scripts.fuentes.configuracion_linkedin import (
    ConfiguracionLinkedInError,
    cargar_configuracion_linkedin,
)
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.linkedin import LinkedInDataError, normalizar_ofertas_linkedin
from scripts.perfil_busqueda import PerfilBusquedaError, cargar_perfil_busqueda


def construir_entrada_linkedin(
    perfil: dict[str, Any], configuracion_actor: dict[str, Any]
) -> dict[str, Any]:
    """Traduce el perfil al esquema documentado del Actor en una sola ejecución."""
    entrada: dict[str, Any] = {
        "location": perfil["location"],
        "datePosted": configuracion_actor["datePosted"],
        "limit": perfil["max_results_per_source"],
        # titleInclude es un array soportado por el Actor; una frase coincidente
        # basta. No se fabrican operadores de búsqueda booleanos.
        "titleInclude": list(perfil["keywords"]),
    }
    for campo in ("easyApply", "under10Applicants", "titleExclude"):
        if campo in configuracion_actor:
            entrada[campo] = configuracion_actor[campo]
    return entrada


class AdaptadorLinkedIn:
    """Exige confirmación, obtiene un dataset y devuelve ofertas comunes."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente("LinkedIn requiere confirmación explícita con --confirm-run.")
        try:
            perfil = cargar_perfil_busqueda()
            configuracion = cargar_configuracion_linkedin()
        except (PerfilBusquedaError, ConfiguracionLinkedInError) as error:
            raise ErrorAdaptadorFuente(f"No se pudo cargar la configuración de LinkedIn: {error}") from error
        entrada = construir_entrada_linkedin(perfil, configuracion)
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_linkedin(
                entrada, max_items=perfil["max_results_per_source"]
            )
        except (ApifyConfigurationError, ApifyRunError) as error:
            raise ErrorAdaptadorFuente(str(error)) from error
        except Exception as error:
            raise ErrorAdaptadorFuente("No se pudo completar la ejecución de LinkedIn.") from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if not isinstance(registros, list) or not isinstance(run_id, str) or status != "SUCCEEDED":
            estados_validos = {"READY", "RUNNING", "SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTING", "ABORTED"}
            estado = status if isinstance(status, str) and status in estados_validos else "desconocido"
            raise ErrorAdaptadorFuente(
                "La respuesta de ejecución de LinkedIn no es válida. "
                f"Diagnóstico técnico Apify: fase=run_response; tipo=InvalidRunResponse; estado={estado}"
            )
        if contexto.notificar_ejecucion is not None:
            contexto.notificar_ejecucion(
                "linkedin", {"run_id": run_id, "status": status, "records_count": len(registros)}
            )
        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            return normalizar_ofertas_linkedin(
                registros, {"run_id": run_id, "captured_at": captured_at}
            )
        except LinkedInDataError as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron normalizar ofertas de LinkedIn. "
                f"Diagnóstico técnico Apify: fase=record_normalization; tipo={type(error).__name__}"
            ) from error
