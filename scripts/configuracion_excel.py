"""Configuración local de las rutas del libro de seguimiento Excel."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile


_RAIZ = Path(__file__).resolve().parents[1]
_RUTA_LOCAL = _RAIZ / "config" / "excel.json"
_RUTA_EJEMPLO = _RAIZ / "config" / "excel.example.json"
_CLAVES = {"original", "salida"}


class ConfiguracionExcelError(ValueError):
    """Error legible al cargar o guardar las rutas locales de Excel."""


def _normalizar(datos: object) -> dict[str, Path | None]:
    if not isinstance(datos, dict) or set(datos) != _CLAVES:
        raise ConfiguracionExcelError(
            "La configuración Excel debe contener únicamente 'original' y 'salida'."
        )
    valores: dict[str, Path | None] = {}
    for campo in ("original", "salida"):
        valor = datos[campo]
        if not isinstance(valor, str):
            raise ConfiguracionExcelError(f"La ruta '{campo}' debe ser texto.")
        valor = valor.strip()
        if not valor:
            valores[campo] = None
        else:
            ruta = Path(valor)
            valores[campo] = (ruta if ruta.is_absolute() else _RAIZ / ruta).resolve()
    if (valores["original"] is None) != (valores["salida"] is None):
        raise ConfiguracionExcelError("Configura ambas rutas Excel o deja las dos vacías.")
    if valores["original"] is not None and valores["original"] == valores["salida"]:
        raise ConfiguracionExcelError("El original y la salida Excel deben ser distintos.")
    return valores


def cargar_configuracion_excel() -> dict[str, Path | None]:
    """Lee config/excel.json o la plantilla; rutas relativas parten de la raíz."""
    archivo = _RUTA_LOCAL if _RUTA_LOCAL.exists() else _RUTA_EJEMPLO
    try:
        with archivo.open("r", encoding="utf-8") as stream:
            return _normalizar(json.load(stream))
    except FileNotFoundError as error:
        raise ConfiguracionExcelError("No se encontró la plantilla de configuración Excel.") from error
    except json.JSONDecodeError as error:
        raise ConfiguracionExcelError("La configuración Excel contiene JSON inválido.") from error
    except OSError as error:
        raise ConfiguracionExcelError("No se pudo leer la configuración Excel.") from error


def guardar_configuracion_excel(original: str, salida: str) -> dict[str, Path | None]:
    """Guarda rutas relativas a raíz o absolutas en el archivo local ignorado."""
    rutas = _normalizar({"original": original, "salida": salida})
    datos = {
        "original": str(rutas["original"]) if rutas["original"] is not None else "",
        "salida": str(rutas["salida"]) if rutas["salida"] is not None else "",
    }
    temporal: str | None = None
    try:
        _RUTA_LOCAL.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", prefix=".excel.",
            suffix=".tmp", dir=_RUTA_LOCAL.parent, delete=False,
        ) as stream:
            temporal = stream.name
            json.dump(datos, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporal, _RUTA_LOCAL)
    except OSError as error:
        raise ConfiguracionExcelError("No se pudo guardar la configuración local de Excel.") from error
    finally:
        if temporal is not None and os.path.exists(temporal):
            try:
                os.unlink(temporal)
            except OSError:
                pass
    return rutas
