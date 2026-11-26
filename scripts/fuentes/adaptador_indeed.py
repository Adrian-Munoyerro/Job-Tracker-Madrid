"""Adaptador que confirma, ejecuta y normaliza únicamente Indeed."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_indeed
from scripts.fuentes.configuracion_indeed import ConfiguracionIndeedError, cargar_configuracion_indeed
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
from scripts.fuentes.indeed import IndeedDataError, normalizar_ofertas_indeed
from scripts.perfil_busqueda import (
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    perfil_con_limite_contexto,
)


def construir_entrada_indeed(
    perfil: dict[str, Any], configuracion: dict[str, Any]
) -> dict[str, Any]:
    """Traduce el perfil común a una consulta avanzada única de Indeed."""
    terminos = [f'"{termino}"' for termino in perfil["keywords"]]
    consulta = "title:(" + " or ".join(terminos) + ")"
    return {
        "keyword": consulta,
        "location": perfil["location"],
        "country": configuracion["country"],
        "maxItems": perfil["max_results_per_source"],
        **{campo: configuracion[campo] for campo in (
            "fromDays", "sort", "searchMode", "radius", "radiusUnit", "proxyConfig"
        )},
    }


class AdaptadorIndeed:
    """Devuelve ofertas comunes solo tras confirmación explícita."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente("Indeed requiere confirmación explícita con --confirm-run.")
        try:
            perfil = perfil_con_limite_contexto(cargar_perfil_busqueda(), contexto)
        except PerfilBusquedaError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar el perfil de búsqueda.",
                diagnostico=diagnosticar_excepcion(error, "profile_load"),
            ) from error
        try:
            configuracion = cargar_configuracion_indeed()
        except ConfiguracionIndeedError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar la configuración de Indeed.",
                diagnostico=diagnosticar_excepcion(error, "source_config"),
            ) from error

        try:
            limite = perfil["max_results_per_source"]
            entrada = construir_entrada_indeed(perfil, configuracion)
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo validar el input de Indeed.",
                diagnostico=diagnosticar_excepcion(error, "input_validation"),
            ) from error
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_indeed(entrada, max_items=limite)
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
                "No se pudo completar Indeed.",
                diagnostico=getattr(error, "diagnostico", None) or diagnosticar_excepcion(
                    error, "input_validation" if isinstance(error, ValueError) else "actor_call"
                ),
            ) from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if not isinstance(registros, list) or not isinstance(run_id, str) or not run_id.strip() or status != "SUCCEEDED":
            raise ErrorAdaptadorFuente(
                "La respuesta de ejecución de Indeed no es válida.",
                diagnostico=diagnosticar_excepcion(
                    ValueError(), "run_response", estado_actor=status, run_id=run_id
                ),
            )
        if contexto.notificar_ejecucion is not None:
            contexto.notificar_ejecucion("indeed", {
                "run_id": run_id, "status": status, "records_count": len(registros)
            })
        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            return normalizar_ofertas_indeed(
                registros, {"run_id": run_id, "captured_at": captured_at}
            )
        except IndeedDataError as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron normalizar ofertas de Indeed.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron procesar los resultados de Indeed.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
