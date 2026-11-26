"""Adaptador Tecnoempleo: confirma, ejecuta y normaliza el Actor seleccionado."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from scripts.fuentes.apify import (
    ApifyConfigurationError,
    ApifyRunError,
    ejecutar_actor_tecnoempleo,
)
from scripts.fuentes.configuracion_tecnoempleo import (
    ConfiguracionTecnoempleoError,
    cargar_configuracion_tecnoempleo,
)
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
from scripts.fuentes.tecnoempleo import (
    TecnoempleoDataError,
    normalizar_ofertas_tecnoempleo,
)
from scripts.perfil_busqueda import (
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    perfil_con_limite_contexto,
)


class AdaptadorTecnoempleo:
    """Ejecuta Tecnoempleo solo con confirmación y devuelve el contrato común."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente(
                "Tecnoempleo requiere confirmación explícita con --confirm-run."
            )

        try:
            opciones = cargar_configuracion_tecnoempleo()
        except ConfiguracionTecnoempleoError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar la configuración de Tecnoempleo.",
                diagnostico=diagnosticar_excepcion(error, "source_config"),
            ) from error
        try:
            perfil = perfil_con_limite_contexto(cargar_perfil_busqueda(), contexto)
        except PerfilBusquedaError as error:
            raise ErrorAdaptadorFuente(
                "No se pudo cargar el perfil de búsqueda.",
                diagnostico=diagnosticar_excepcion(error, "profile_load"),
            ) from error

        # El esquema documenta startUrls como una lista de tareas de búsqueda
        # dentro de un mismo run; los resultados se fusionan y deduplican.
        try:
            max_items = perfil["max_results_per_source"]
            run_input = {
                **opciones,
                "startUrls": [
                    "https://www.tecnoempleo.com/busqueda-empleo.php?"
                    + urlencode({"te": termino, "prov": perfil["location"]})
                    for termino in perfil["keywords"]
                ],
                "maxResults": max_items,
            }
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo validar el input de Tecnoempleo.",
                diagnostico=diagnosticar_excepcion(error, "input_validation"),
            ) from error
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_tecnoempleo(
                run_input.copy(), max_items=max_items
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
                "No se pudo completar Tecnoempleo.",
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
                "La respuesta de ejecución de Tecnoempleo no es válida.",
                diagnostico=diagnosticar_excepcion(
                    ValueError(), "run_response", estado_actor=status, run_id=run_id
                ),
            )

        if contexto.notificar_ejecucion is not None:
            contexto.notificar_ejecucion(
                "tecnoempleo",
                {
                    "run_id": run_id,
                    "status": status,
                    "records_count": len(registros),
                },
            )

        captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            return normalizar_ofertas_tecnoempleo(
                registros,
                {"run_id": run_id, "captured_at": captured_at},
            )
        except TecnoempleoDataError as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron normalizar ofertas de Tecnoempleo.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudieron procesar los resultados de Tecnoempleo.",
                diagnostico=diagnosticar_excepcion(
                    error, "result_normalization", estado_actor=status, run_id=run_id
                ),
            ) from error
