"""Adaptador que confirma, ejecuta y normaliza únicamente Indeed."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.fuentes.apify import ApifyConfigurationError, ApifyRunError, ejecutar_actor_indeed
from scripts.fuentes.configuracion_indeed import ConfiguracionIndeedError, cargar_configuracion_indeed
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.indeed import IndeedDataError, normalizar_ofertas_indeed
from scripts.perfil_busqueda import PerfilBusquedaError, cargar_perfil_busqueda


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
            perfil = cargar_perfil_busqueda()
            configuracion = cargar_configuracion_indeed()
        except (PerfilBusquedaError, ConfiguracionIndeedError) as error:
            raise ErrorAdaptadorFuente(f"No se pudo cargar la configuración de Indeed: {error}") from error

        limite = perfil["max_results_per_source"]
        entrada = construir_entrada_indeed(perfil, configuracion)
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_indeed(entrada, max_items=limite)
        except (ApifyConfigurationError, ApifyRunError) as error:
            raise ErrorAdaptadorFuente(str(error)) from error
        except Exception as error:
            raise ErrorAdaptadorFuente("No se pudo completar la ejecución de Indeed.") from error

        registros = ejecucion.get("records")
        run_id = ejecucion.get("run_id")
        status = ejecucion.get("status")
        if not isinstance(registros, list) or not isinstance(run_id, str) or not run_id.strip() or status != "SUCCEEDED":
            raise ErrorAdaptadorFuente("La respuesta de ejecución de Indeed no es válida.")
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
            raise ErrorAdaptadorFuente(f"No se pudieron normalizar ofertas de Indeed: {error}") from error
