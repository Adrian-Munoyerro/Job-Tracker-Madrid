"""Creación local y segura del cliente oficial de Apify."""

from __future__ import annotations

import os
from pathlib import Path

from apify_client import ApifyClient
from dotenv import load_dotenv


ACTOR_ID = "igolaizola/infojobs-scraper"
_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


class ApifyConfigurationError(ValueError):
    """Indica que falta la configuración necesaria para Apify."""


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
