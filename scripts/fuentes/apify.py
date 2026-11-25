"""Creación local y segura del cliente oficial de Apify."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from datetime import timedelta
from typing import Any

from apify_client import ApifyClient
from apify_client.errors import ApifyApiError, ForbiddenError, NotFoundError, UnauthorizedError
from dotenv import load_dotenv

from scripts.fuentes.configuracion_tecnoempleo import MAX_RESULTADOS_TECNOEMPLEO
from scripts.fuentes.diagnosticos import (
    DiagnosticoTecnicoFuente,
    diagnosticar_excepcion,
    formatear_diagnostico_fuente,
)

ACTOR_ID = "HlGZYxGXm8F3553Ji"
ACTOR_STORE_ID = "igolaizola/infojobs-scraper"
TECNOEMPLEO_ACTOR_ID = "KRyguh0t4MhZMUGTQ"
TECNOEMPLEO_ACTOR_STORE_ID = "blackfalcondata/tecnoempleo-scraper"
LINKEDIN_ACTOR_ID = "hKByXkMQaC5Qt9UMN"
LINKEDIN_ACTOR_STORE_ID = "curious_coder/linkedin-jobs-scraper"
LINKEDIN_MAX_TOTAL_CHARGE_USD = Decimal("0.003")
INDEED_ACTOR_ID = "BIeK7ZcYUrdxDgOEQ"
INDEED_ACTOR_STORE_ID = "kaix/indeed-scraper"
SPAIN_JOBS_ACTOR_ID = "pkRL2Qjbb12CMnyBX"
SPAIN_JOBS_ACTOR_STORE_ID = "bibian/spain-jobs-scraper"
SPAIN_JOBS_MAX_TOTAL_CHARGE_USD = Decimal("0.03")
_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


class ApifyConfigurationError(ValueError):
    """Indica que falta la configuración necesaria para Apify."""


class ApifyConnectionError(RuntimeError):
    """Indica que Apify no permitió consultar los metadatos del Actor."""


_ESTADOS_APIFY = {"READY", "RUNNING", "SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTING", "ABORTED"}


def _diagnostico_tecnico(
    error: BaseException,
    fase: str,
    *,
    estado: object = None,
    run_id: object = None,
) -> str:
    """Return a safe allowlist summary without exception text."""
    diagnostico = diagnosticar_excepcion(
        error, fase, estado_actor=estado, run_id=run_id
    )
    return formatear_diagnostico_fuente("apify", diagnostico)


class ApifyRunError(RuntimeError):
    """Error seguro de ejecucion o lectura de resultados del Actor."""

    def __init__(
        self,
        mensaje: str = "",
        *,
        diagnostico: DiagnosticoTecnicoFuente | None = None,
    ) -> None:
        super().__init__(mensaje)
        self.diagnostico = diagnostico


class ApifyInputError(ValueError):
    """Invalid input with safe local diagnostic metadata."""

    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.diagnostico = diagnosticar_excepcion(self, "input_validation")


def crear_cliente_apify() -> ApifyClient:
    """Carga ``.env`` desde la raíz y crea un cliente sin hacer peticiones.

    La biblioteca oficial solo se instancia aquí; las llamadas a la API o la
    ejecución de Actors corresponden a otra capa de la aplicación.
    """
    ruta_env = _RAIZ_PROYECTO / ".env"
    load_dotenv(dotenv_path=ruta_env)

    token = os.getenv("APIFY_TOKEN")
    if token is None or not token.strip():
        raise ApifyConfigurationError(
            "Falta APIFY_TOKEN. Configúralo en el archivo .env de la raíz del proyecto."
        )

    return ApifyClient(token=token.strip())


def _leer_metadato(actor_info: object, campo: str) -> object:
    """Lee un campo de los metadatos como atributo tipado o clave JSON."""
    if isinstance(actor_info, dict):
        return actor_info.get(campo)
    return getattr(actor_info, campo, None)


def comprobar_conexion_apify() -> dict[str, str | None]:
    """Consulta los metadatos del Actor y devuelve su identificador y nombre.

    Esta comprobación es de solo lectura: consulta ``get()`` y nunca ejecuta
    el Actor. Los detalles de respuesta de la API no se propagan para evitar
    filtrar información sensible en mensajes de error.
    """
    cliente = crear_cliente_apify()
    try:
        actor = cliente.actor(ACTOR_ID).get()
    except UnauthorizedError as error:
        raise ApifyConnectionError(
            "Autenticación de Apify rechazada (HTTP 401). Comprueba APIFY_TOKEN."
        ) from error
    except ForbiddenError as error:
        raise ApifyConnectionError(
            "Permisos insuficientes para consultar los metadatos del Actor (HTTP 403)."
        ) from error
    except NotFoundError as error:
        raise ApifyConnectionError(
            f"No se encontró el Actor '{ACTOR_ID}' o no está disponible para este token (HTTP 404)."
        ) from error
    except ApifyApiError as error:
        raise ApifyConnectionError(
            f"Error de Apify al consultar el Actor (HTTP {error.status_code})."
        ) from error

    if actor is None:
        raise ApifyConnectionError(
            f"No se encontró el Actor '{ACTOR_ID}' o no está disponible para este token."
        )

    actor_id = _leer_metadato(actor, "id")
    nombre = _leer_metadato(actor, "name")
    username = _leer_metadato(actor, "username")
    title = _leer_metadato(actor, "title")
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ApifyConnectionError("La respuesta de Apify no incluye el identificador del Actor.")
    if not isinstance(nombre, str) or not nombre.strip():
        raise ApifyConnectionError("La respuesta de Apify no incluye el nombre técnico del Actor.")
    if not isinstance(username, str) or not username.strip():
        raise ApifyConnectionError("La respuesta de Apify no incluye el propietario del Actor.")

    propietario_esperado, separador, nombre_esperado = ACTOR_STORE_ID.partition("/")
    if not separador or (username, nombre) != (propietario_esperado, nombre_esperado):
        raise ApifyConnectionError(
            "Los metadatos devueltos no corresponden al Actor de Store esperado."
        )
    if title is not None and not isinstance(title, str):
        raise ApifyConnectionError("La respuesta de Apify contiene un título de Actor no válido.")

    return {
        "id": actor_id,
        "name": nombre,
        "username": username,
        "title": title,
    }


def _resumir_error_apify(error: ApifyApiError, operacion: str) -> str:
    """Describe un fallo API por estado sin copiar el cuerpo de respuesta."""
    if isinstance(error, UnauthorizedError):
        return f"Autenticación de Apify rechazada durante {operacion} (HTTP 401)."
    if isinstance(error, ForbiddenError):
        return f"Permisos insuficientes durante {operacion} (HTTP 403)."
    if isinstance(error, NotFoundError):
        return f"El recurso de Apify no se encontró durante {operacion} (HTTP 404)."
    return f"Error de Apify durante {operacion} (HTTP {error.status_code})."


def _ejecutar_actor(
    actor_id: str,
    run_input: dict[str, Any],
    max_items: int,
    *,
    max_total_charge_usd: Decimal | None = None,
) -> dict[str, Any]:
    """Ejecuta el Actor indicado y devuelve únicamente un resumen y su dataset."""
    if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items <= 0:
        raise ApifyInputError("max_items debe ser un entero positivo.")
    if not isinstance(run_input, dict):
        raise ApifyInputError("run_input debe ser un diccionario.")
    if max_total_charge_usd is not None and (
        not isinstance(max_total_charge_usd, Decimal)
        or not max_total_charge_usd.is_finite()
        or max_total_charge_usd <= 0
    ):
        raise ApifyInputError("max_total_charge_usd debe ser un Decimal positivo y finito.")

    try:
        cliente = crear_cliente_apify()
    except Exception as error:
        diagnostico = diagnosticar_excepcion(error, "client_creation")
        raise ApifyRunError(
            "No se pudo crear el cliente de Apify. "
            f"({_diagnostico_tecnico(error, 'client_creation')})",
            diagnostico=diagnostico,
        ) from error
    try:
        opciones_ejecucion: dict[str, Any] = {
            "run_input": run_input,
            "max_items": max_items,
            "run_timeout": timedelta(minutes=4),
            "wait_duration": timedelta(minutes=5),
        }
        if max_total_charge_usd is not None:
            opciones_ejecucion["max_total_charge_usd"] = max_total_charge_usd
        run = cliente.actor(actor_id).call(**opciones_ejecucion)
    except ApifyApiError as error:
        run_id_error = getattr(error, "run_id", None)
        diagnostico = diagnosticar_excepcion(error, "actor_call", run_id=run_id_error)
        raise ApifyRunError(
            f"{_resumir_error_apify(error, 'la ejecución del Actor')} "
            f"({_diagnostico_tecnico(error, 'actor_call', run_id=run_id_error)})",
            diagnostico=diagnostico,
        ) from error
    except Exception as error:
        run_id_error = getattr(error, "run_id", None)
        diagnostico = diagnosticar_excepcion(error, "actor_call", run_id=run_id_error)
        raise ApifyRunError(
            "No se pudo completar la ejecución del Actor por un error de conexión. "
            f"({_diagnostico_tecnico(error, 'actor_call', run_id=run_id_error)})",
            diagnostico=diagnostico,
        ) from error

    if run is None:
        error = ApifyRunError()
        diagnostico = diagnosticar_excepcion(error, "run_response")
        raise ApifyRunError(
            "Apify no devolvió información de la ejecución del Actor. "
            f"({_diagnostico_tecnico(error, 'run_response')})",
            diagnostico=diagnostico,
        )

    run_id = _leer_metadato(run, "id")
    status = _leer_metadato(run, "status")
    dataset_id = _leer_metadato(run, "default_dataset_id")
    if not isinstance(run_id, str) or not run_id.strip():
        error = ApifyRunError()
        diagnostico = diagnosticar_excepcion(error, "run_response")
        raise ApifyRunError(
            "La ejecución no incluye un identificador válido. "
            f"({_diagnostico_tecnico(error, 'run_response')})",
            diagnostico=diagnostico,
        )
    if not isinstance(status, str) or not status.strip():
        error = ApifyRunError()
        diagnostico = diagnosticar_excepcion(error, "run_response")
        raise ApifyRunError(
            "La ejecución no incluye un estado final válido. "
            f"({_diagnostico_tecnico(error, 'run_response')})",
            diagnostico=diagnostico,
        )
    if status != "SUCCEEDED":
        estado_seguro = status if isinstance(status, str) and status in _ESTADOS_APIFY else None
        error = ApifyRunError()
        diagnostico = diagnosticar_excepcion(
            error, "run_status", estado_actor=estado_seguro, run_id=run_id
        )
        raise ApifyRunError(
            f"La ejecución del Actor terminó con estado {estado_seguro or 'desconocido'}. "
            f"({_diagnostico_tecnico(error, 'run_status', estado=estado_seguro, run_id=run_id)})",
            diagnostico=diagnostico,
        )
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        error = ApifyRunError()
        diagnostico = diagnosticar_excepcion(
            error, "run_response", estado_actor=status, run_id=run_id
        )
        raise ApifyRunError(
            "La ejecución finalizó sin un dataset de resultados. "
            f"({_diagnostico_tecnico(error, 'run_response', estado=status, run_id=run_id)})",
            diagnostico=diagnostico,
        )

    try:
        registros = list(cliente.dataset(dataset_id).iterate_items(limit=max_items))
    except ApifyApiError as error:
        diagnostico = diagnosticar_excepcion(
            error, "dataset_read", estado_actor=status, run_id=run_id
        )
        raise ApifyRunError(
            f"{_resumir_error_apify(error, 'la lectura del dataset')} "
            f"({_diagnostico_tecnico(error, 'dataset_read', estado=status, run_id=run_id)})",
            diagnostico=diagnostico,
        ) from error
    except Exception as error:
        diagnostico = diagnosticar_excepcion(
            error, "dataset_read", estado_actor=status, run_id=run_id
        )
        raise ApifyRunError(
            "No se pudieron recuperar los resultados del dataset. "
            f"({_diagnostico_tecnico(error, 'dataset_read', estado=status, run_id=run_id)})",
            diagnostico=diagnostico,
        ) from error

    return {
        "run_id": run_id,
        "dataset_id": dataset_id,
        "status": status,
        "records": registros,
    }


def ejecutar_actor_infojobs(
    run_input: dict[str, Any], max_items: int
) -> dict[str, Any]:
    """Ejecuta InfoJobs y recupera hasta ``max_items`` resultados."""
    return _ejecutar_actor(ACTOR_ID, run_input, max_items)


def ejecutar_actor_tecnoempleo(
    run_input: dict[str, Any], max_items: int
) -> dict[str, Any]:
    """Ejecuta exclusivamente el Actor Tecnoempleo con un máximo de diez items.

    Tanto la consulta al Actor como la lectura de su dataset respetan el límite
    configurado. La fuente requiere confirmación en su adaptador y no utiliza
    un tope monetario de Apify porque su precio se calcula por resultado.
    """
    if isinstance(max_items, bool) or not isinstance(max_items, int):
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not 1 <= max_items <= MAX_RESULTADOS_TECNOEMPLEO:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not isinstance(run_input, dict):
        raise ApifyInputError("run_input debe ser un diccionario.")
    max_results = run_input.get("maxResults")
    if isinstance(max_results, bool) or not isinstance(max_results, int):
        raise ApifyInputError("run_input debe incluir un maxResults entero.")
    if max_results != max_items:
        raise ApifyInputError("maxResults debe coincidir con el límite de ejecución.")
    return _ejecutar_actor(TECNOEMPLEO_ACTOR_ID, run_input, max_items)


def ejecutar_actor_linkedin(
    run_input: dict[str, Any], max_items: int
) -> dict[str, Any]:
    """Ejecuta LinkedIn y aplica el límite específico del Actor y del dataset."""
    if type(max_items) is not int:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not 1 <= max_items <= 10:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not isinstance(run_input, dict):
        raise ApifyInputError("run_input debe ser un objeto para LinkedIn.")
    limite_actor = run_input.get("limitPerSource")
    if type(limite_actor) is not int or limite_actor <= 0 or limite_actor != max_items:
        raise ApifyInputError("limitPerSource debe ser un entero positivo igual a max_items.")
    return _ejecutar_actor(
        LINKEDIN_ACTOR_ID,
        run_input,
        max_items,
        max_total_charge_usd=LINKEDIN_MAX_TOTAL_CHARGE_USD,
    )


def ejecutar_actor_indeed(
    run_input: dict[str, Any], max_items: int
) -> dict[str, Any]:
    """Ejecuta exclusivamente Indeed, con un máximo global de diez resultados."""
    if isinstance(max_items, bool) or not isinstance(max_items, int):
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not 1 <= max_items <= 10:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not isinstance(run_input, dict) or run_input.get("maxItems") != max_items:
        raise ApifyInputError("maxItems debe coincidir con el límite de ejecución.")
    return _ejecutar_actor(INDEED_ACTOR_ID, run_input, max_items)


def ejecutar_actor_spain_jobs(
    run_input: dict[str, Any], max_items: int
) -> dict[str, Any]:
    """Ejecuta Spain Jobs Scraper con máximo total de diez ofertas."""
    if type(max_items) is not int:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not 1 <= max_items <= 10:
        raise ApifyInputError("max_items debe ser un entero entre 1 y 10.")
    if not isinstance(run_input, dict):
        raise ApifyInputError("run_input debe ser un diccionario.")
    limite_actor = run_input.get("maxItems")
    if type(limite_actor) is not int or limite_actor != max_items:
        raise ApifyInputError("maxItems debe coincidir con el límite global de ejecución.")
    return _ejecutar_actor(
        SPAIN_JOBS_ACTOR_ID,
        run_input,
        max_items,
        max_total_charge_usd=SPAIN_JOBS_MAX_TOTAL_CHARGE_USD,
    )
