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
from scripts.fuentes.tecnoempleo import (
    TecnoempleoDataError,
    normalizar_ofertas_tecnoempleo,
)
from scripts.perfil_busqueda import PerfilBusquedaError, cargar_perfil_busqueda


class AdaptadorTecnoempleo:
    """Ejecuta Tecnoempleo solo con confirmación y devuelve el contrato común."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if not contexto.confirm_run:
            raise ErrorAdaptadorFuente(
                "Tecnoempleo requiere confirmación explícita con --confirm-run."
            )

        try:
            opciones = cargar_configuracion_tecnoempleo()
            perfil = cargar_perfil_busqueda()
        except (ConfiguracionTecnoempleoError, PerfilBusquedaError) as error:
            raise ErrorAdaptadorFuente(
                f"No se pudo cargar la configuración de Tecnoempleo: {error}"
            ) from error

        # El esquema documenta startUrls como una lista de tareas de búsqueda
        # dentro de un mismo run; los resultados se fusionan y deduplican.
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
        try:
            ejecucion: dict[str, Any] = ejecutar_actor_tecnoempleo(
                run_input.copy(), max_items=max_items
            )
        except (ApifyConfigurationError, ApifyRunError) as error:
            raise ErrorAdaptadorFuente(str(error)) from error
        except Exception as error:
            raise ErrorAdaptadorFuente(
                "No se pudo completar la ejecución de Tecnoempleo."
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
                "La respuesta de ejecución de Tecnoempleo no es válida."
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
                f"No se pudieron normalizar ofertas de Tecnoempleo: {error}"
            ) from error
