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
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
from scripts.fuentes.linkedin import LinkedInDataError, normalizar_ofertas_linkedin
from scripts.perfil_busqueda import (
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    perfil_con_limite_contexto,
)


_FECHAS_ACTOR = {
    "r86400": "past24Hours",
    "r604800": "pastWeek",
    "r2592000": "pastMonth",
}


def construir_entrada_linkedin(
    perfil: dict[str, Any], configuracion_actor: dict[str, Any]
) -> dict[str, Any]:
    """Traduce el perfil al esquema documentado del Actor en una sola ejecución."""
    terminos = perfil.get("keywords")
    if not isinstance(terminos, list) or not terminos:
        raise ValueError("El perfil debe incluir al menos un término de búsqueda.")
    keywords = terminos[0]
    if not isinstance(keywords, str) or not keywords.strip():
        raise ValueError("El primer término de búsqueda debe ser un string no vacío.")
    fecha = configuracion_actor["datePosted"]
    if fecha not in _FECHAS_ACTOR:
        raise ValueError("datePosted no tiene una traducción compatible con el Actor de LinkedIn.")
    limite = perfil["max_results_per_source"]
    if type(limite) is not int or limite <= 0:
        raise ValueError("max_results_per_source debe ser un entero positivo.")
    entrada: dict[str, Any] = {
        "keywords": keywords,
        "location": perfil["location"],
        "datePosted": _FECHAS_ACTOR[fecha],
        "limitPerSource": limite,
        "autoConvertToAiSearch": configuracion_actor.get("autoConvertToAiSearch", True),
    }
    for campo in ("under10Applicants",):
        if campo in configuracion_actor:
            entrada[campo] = configuracion_actor[campo]
    return entrada


class AdaptadorLinkedIn:
    """Exige confirmación, obtiene un dataset y devuelve ofertas comunes."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente("LinkedIn requiere confirmación explícita con --confirm-run.")
        try:
            perfil = perfil_con_limite_contexto(cargar_perfil_busqueda(), contexto)
        except PerfilBusquedaError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar el perfil de búsqueda.",
                diagnostico=diagnosticar_excepcion(error, "profile_load"),
            ) from error
        try:
            configuracion = cargar_configuracion_linkedin()
        except ConfiguracionLinkedInError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar la configuración de LinkedIn.",
                diagnostico=diagnosticar_excepcion(error, "source_config"),
            ) from error
        try:
            entrada = construir_entrada_linkedin(perfil, configuracion)
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo validar el input de LinkedIn.",
                diagnostico=diagnosticar_excepcion(error, "input_validation"),
            ) from error
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_linkedin(
                entrada, max_items=perfil["max_results_per_source"]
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
                "No se pudo completar LinkedIn.",
                diagnostico=getattr(error, "diagnostico", None) or diagnosticar_excepcion(
                    error, "input_validation" if isinstance(error, ValueError) else "actor_call"
                ),
            ) from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if not isinstance(registros, list) or not isinstance(run_id, str) or status != "SUCCEEDED":
            estados_validos = {"READY", "RUNNING", "SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTING", "ABORTED"}
            estado = status if isinstance(status, str) and status in estados_validos else "desconocido"
            raise ErrorAdaptadorFuente(
                "La respuesta de ejecución de LinkedIn no es válida. "
                f"Diagnóstico técnico Apify: fase=run_response; tipo=InvalidRunResponse; estado={estado}",
                diagnostico=diagnosticar_excepcion(
                    ValueError(), "run_response", estado_actor=status, run_id=run_id
                ),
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
                f"Diagnóstico técnico Apify: fase=record_normalization; tipo={type(error).__name__}",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron procesar los resultados de LinkedIn.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
