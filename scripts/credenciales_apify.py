"""Gestión local de la credencial Apify mediante almacenes seguros del sistema."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import os
from pathlib import Path
import sys
from typing import Any

from dotenv import dotenv_values


_SERVICE_NAME = "Job-Tracker-Madrid"
_USERNAME = "APIFY_TOKEN"
_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


class CredencialesApifyError(RuntimeError):
    """Error seguro al consultar o modificar credenciales de Apify."""


@dataclass(frozen=True)
class EstadoCredencialApify:
    """Estado apto para la UI: no contiene ni expone la credencial."""

    configurada: bool
    origen: str | None
    almacen_seguro_disponible: bool


def _cargar_keyring() -> Any:
    try:
        return importlib.import_module("keyring")
    except Exception:
        raise CredencialesApifyError(
            "La biblioteca de credenciales del sistema no está disponible."
        ) from None


def _es_backend_nativo(backend: object) -> bool:
    tipo = type(backend)
    modulo, nombre = tipo.__module__, tipo.__name__
    soportados = {
        "win32": modulo == "keyring.backends.Windows" and nombre == "WinVaultKeyring",
        "darwin": modulo == "keyring.backends.macOS" and nombre == "Keyring",
        "linux": (
            (modulo in {"keyring.backends.SecretService", "keyring.backends.libsecret"} and nombre == "Keyring")
            or (modulo == "keyring.backends.kwallet" and nombre.startswith("DBusKeyring"))
        ),
    }
    plataforma = "win32" if sys.platform.startswith("win") else sys.platform
    if not soportados.get(plataforma, False):
        return False
    try:
        prioridad = getattr(tipo, "priority", 0)
    except Exception:
        return False
    return type(prioridad) in (int, float) and prioridad >= 1


def _obtener_keyring_seguro() -> tuple[Any, object]:
    modulo = _cargar_keyring()
    try:
        backend = modulo.get_keyring()
    except Exception:
        raise CredencialesApifyError(
            "No se pudo acceder al almacén seguro de credenciales del sistema."
        ) from None
    if not _es_backend_nativo(backend):
        raise CredencialesApifyError(
            "No hay un almacén nativo seguro disponible. No se guardó el token."
        )
    return modulo, backend


def _leer_dotenv() -> str | None:
    """Lee el valor heredado sin cargarlo en ``os.environ``."""
    try:
        valores = dotenv_values(_ENV_PATH)
    except Exception:
        raise CredencialesApifyError(
            "No se pudo leer la configuración heredada de credenciales."
        ) from None
    valor = valores.get(_USERNAME)
    return valor.strip() if isinstance(valor, str) and valor.strip() else None


def _resolver_credencial() -> tuple[str | None, str | None, bool]:
    """Prioriza entorno externo, keyring seguro y finalmente `.env`."""
    variable = os.environ.get(_USERNAME)
    if isinstance(variable, str) and variable.strip():
        # Se consulta el almacén solo para informar de su disponibilidad en la UI.
        try:
            _obtener_keyring_seguro()
        except CredencialesApifyError:
            return variable.strip(), "environment", False
        return variable.strip(), "environment", True

    disponible = True
    try:
        modulo, _backend = _obtener_keyring_seguro()
        almacenado = modulo.get_password(_SERVICE_NAME, _USERNAME)
        if isinstance(almacenado, str) and almacenado.strip():
            return almacenado.strip(), "keyring", True
    except CredencialesApifyError:
        disponible = False
    except Exception:
        disponible = False

    dotenv = _leer_dotenv()
    if dotenv:
        return dotenv, "dotenv", disponible
    return None, None, disponible


def obtener_token_apify() -> str:
    """Resuelve el token con precedencia entorno, keyring y `.env` heredado."""
    token, _origen, disponible = _resolver_credencial()
    if token:
        return token
    if not disponible:
        raise CredencialesApifyError(
            "No hay credencial disponible y el almacén seguro del sistema no está accesible."
        )
    raise CredencialesApifyError(
        "No hay APIFY_TOKEN configurado. Guárdalo en Fuentes o configura una variable de entorno."
    )


def obtener_estado_credencial_apify() -> EstadoCredencialApify:
    """Devuelve solo si hay credencial y su origen; nunca devuelve el token."""
    token, origen, disponible = _resolver_credencial()
    return EstadoCredencialApify(bool(token), origen, disponible)


def guardar_token_apify(token: str) -> None:
    """Guarda o sustituye el token en el almacén nativo; no lo devuelve."""
    if not isinstance(token, str) or not token.strip():
        raise CredencialesApifyError("Introduce un token no vacío.")
    valor = token.strip()
    try:
        modulo, _backend = _obtener_keyring_seguro()
        modulo.set_password(_SERVICE_NAME, _USERNAME, valor)
        guardado = modulo.get_password(_SERVICE_NAME, _USERNAME)
        if not isinstance(guardado, str) or guardado != valor:
            raise RuntimeError
    except Exception:
        raise CredencialesApifyError(
            "No se pudo guardar la credencial en el almacén seguro. No se guardó en texto plano."
        ) from None


def eliminar_token_apify() -> None:
    """Elimina solo la entrada de Job-Tracker-Madrid del almacén del sistema."""
    try:
        modulo, _backend = _obtener_keyring_seguro()
        if modulo.get_password(_SERVICE_NAME, _USERNAME) is not None:
            modulo.delete_password(_SERVICE_NAME, _USERNAME)
    except CredencialesApifyError:
        raise
    except Exception:
        raise CredencialesApifyError(
            "No se pudo eliminar la credencial del almacén seguro."
        ) from None
