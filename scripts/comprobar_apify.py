"""Punto de entrada para verificar acceso de lectura al Actor de InfoJobs."""

from __future__ import annotations

import sys

from scripts.fuentes.apify import (
    ACTOR_STORE_ID,
    ApifyConfigurationError,
    ApifyConnectionError,
    comprobar_conexion_apify,
)


def main() -> int:
    """Comprueba el acceso al Actor y presenta un resumen sin datos sensibles."""
    try:
        actor = comprobar_conexion_apify()
    except ApifyConfigurationError as error:
        print(f"Error de configuración: {error}", file=sys.stderr)
        return 1
    except ApifyConnectionError as error:
        print(f"No se pudo comprobar la conexión con Apify: {error}", file=sys.stderr)
        return 1

    nombre_visible = actor["title"] or actor["name"]
    print(
        "Conexión con Apify correcta. "
        f"Actor: {ACTOR_STORE_ID} ({nombre_visible})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
