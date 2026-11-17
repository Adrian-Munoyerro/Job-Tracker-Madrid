"""Creación local y segura del cliente oficial de Apify."""

from __future__ import annotations

import os
from pathlib import Path

from apify_client import ApifyClient
from apify_client.errors import ApifyApiError, ForbiddenError, NotFoundError, UnauthorizedError
from dotenv import load_dotenv


ACTOR_ID = "igolaizola/infojobs-scraper"
_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


class ApifyConfigurationError(ValueError):
    """Indica que falta la configuración necesaria para Apify."""


class ApifyConnectionError(RuntimeError):
    """Indica que Apify no permitió consultar los metadatos del Actor."""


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


def comprobar_conexion_apify() -> dict[str, str]:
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

    if not isinstance(actor, dict):
        raise ApifyConnectionError("Apify devolvió metadatos de Actor no válidos.")

    actor_id = actor.get("id")
    nombre = actor.get("name")
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ApifyConnectionError("La respuesta de Apify no incluye el identificador del Actor.")
    if not isinstance(nombre, str) or not nombre.strip():
        raise ApifyConnectionError("La respuesta de Apify no incluye el nombre del Actor.")

    return {"id": actor_id, "name": nombre}
