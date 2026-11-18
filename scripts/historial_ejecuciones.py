"""Almacenamiento JSON del resumen de ejecuciones del motor de búsqueda."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Iterator


class HistorialEjecucionesError(ValueError):
    """El historial no se puede leer, validar o actualizar de forma segura."""


_SCHEMA_VERSION = 1
_RUTA_PREDETERMINADA = Path(__file__).resolve().parent.parent / "data" / "historial_ejecuciones.json"
_LOCK = threading.RLock()
_ESTADOS = {"success", "partial", "failed"}
_ESTADOS_FUENTE = {"exito", "error", "no_iniciada"}
_ESTADOS_EXCEL = {"no_solicitada", "exito", "error", "no_ejecutada"}


def _ahora_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _orden_cronologico(item: dict[str, Any]) -> tuple[datetime, str]:
    return datetime.fromisoformat(item["started_at"].replace("Z", "+00:00")), item["execution_id"]


def _es_fecha_utc(valor: Any) -> bool:
    if not isinstance(valor, str):
        return False
    try:
        fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return False
    return fecha.tzinfo is not None and fecha.utcoffset() == timezone.utc.utcoffset(fecha)


def _entero_no_negativo(valor: Any) -> bool:
    return type(valor) is int and valor >= 0


def _duracion_valida(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor) and valor >= 0


def _normalizar_fuente(fuente: Any) -> dict[str, Any]:
    if not isinstance(fuente, dict):
        raise HistorialEjecucionesError("El resultado de una fuente debe ser un objeto.")
    fuente_id = fuente.get("source_id")
    nombre = fuente.get("name")
    estado = fuente.get("status")
    cantidad = fuente.get("offer_count")
    duracion = fuente.get("duration_seconds")
    error = fuente.get("error")
    if not isinstance(fuente_id, str) or not fuente_id.strip():
        raise HistorialEjecucionesError("Cada resultado de fuente necesita source_id.")
    if not isinstance(nombre, str) or not nombre.strip():
        raise HistorialEjecucionesError("Cada resultado de fuente necesita un nombre.")
    if estado not in _ESTADOS_FUENTE:
        raise HistorialEjecucionesError("El estado de una fuente no es válido.")
    if not _entero_no_negativo(cantidad) or not _duracion_valida(duracion):
        raise HistorialEjecucionesError("Los conteos o la duración de una fuente no son válidos.")
    if error is not None and not isinstance(error, str):
        raise HistorialEjecucionesError("El error de una fuente debe ser texto o null.")
    # Los detalles de excepciones pueden contener rutas, credenciales o respuestas
    # externas. El historial conserva el hecho del fallo, no el mensaje original.
    error_seguro = "Error controlado durante la ejecución de la fuente." if error else None
    return {
        "source_id": fuente_id,
        "name": nombre,
        "status": estado,
        "offer_count": cantidad,
        "duration_seconds": float(duracion),
        "error": error_seguro,
    }


def _normalizar_ejecucion(registro: Any) -> dict[str, Any]:
    if not isinstance(registro, dict):
        raise HistorialEjecucionesError("La ejecución debe ser un objeto.")
    execution_id = registro.get("execution_id")
    started_at = registro.get("started_at")
    finished_at = registro.get("finished_at")
    duration = registro.get("duration_seconds")
    sources = registro.get("selected_sources")
    status = registro.get("status")
    total = registro.get("offers_obtained")
    new = registro.get("new_offers")
    updated = registro.get("updated_offers")
    confirmed = registro.get("confirmed_duplicates")
    possible = registro.get("possible_duplicate_groups")
    source_results = registro.get("source_results")
    excel = registro.get("excel_export")
    if not isinstance(execution_id, str) or not execution_id.strip():
        raise HistorialEjecucionesError("La ejecución necesita un identificador.")
    if not _es_fecha_utc(started_at) or not _es_fecha_utc(finished_at):
        raise HistorialEjecucionesError("Las fechas deben ser ISO 8601 con zona UTC.")
    if datetime.fromisoformat(finished_at.replace("Z", "+00:00")) < datetime.fromisoformat(started_at.replace("Z", "+00:00")):
        raise HistorialEjecucionesError("La fecha final no puede preceder a la inicial.")
    if not _duracion_valida(duration) or status not in _ESTADOS:
        raise HistorialEjecucionesError("El estado o la duración global no son válidos.")
    if not isinstance(sources, list) or any(not isinstance(item, str) or not item.strip() for item in sources):
        raise HistorialEjecucionesError("Las fuentes seleccionadas deben ser una lista de identificadores.")
    if any(not _entero_no_negativo(valor) for valor in (total, new, updated, confirmed, possible)):
        raise HistorialEjecucionesError("Los conteos de la ejecución deben ser enteros no negativos.")
    if not isinstance(source_results, list):
        raise HistorialEjecucionesError("Los resultados por fuente deben ser una lista.")
    fuentes_normalizadas = [_normalizar_fuente(item) for item in source_results]
    if len({item["source_id"] for item in fuentes_normalizadas}) != len(fuentes_normalizadas):
        raise HistorialEjecucionesError("Hay resultados repetidos para una misma fuente.")
    if excel is not None:
        if not isinstance(excel, dict) or excel.get("status") not in _ESTADOS_EXCEL:
            raise HistorialEjecucionesError("El estado de exportación Excel no es válido.")
        excel_normalizado = {"status": excel["status"]}
        for clave in ("new_rows", "updated_rows", "total_rows"):
            valor = excel.get(clave)
            if valor is not None:
                if not _entero_no_negativo(valor):
                    raise HistorialEjecucionesError("El resumen de filas Excel no es válido.")
                excel_normalizado[clave] = valor
        if excel.get("error"):
            excel_normalizado["error"] = "La exportación Excel no se completó."
    else:
        excel_normalizado = None
    # Se reconstruye una lista blanca: no se guardan ofertas, rutas ni campos extra.
    return {
        "execution_id": execution_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": float(duration),
        "selected_sources": list(sources),
        "status": status,
        "offers_obtained": total,
        "new_offers": new,
        "updated_offers": updated,
        "confirmed_duplicates": confirmed,
        "possible_duplicate_groups": possible,
        "source_results": fuentes_normalizadas,
        "excel_export": excel_normalizado,
    }


def _ruta(ruta: str | Path | None) -> Path:
    return Path(ruta) if ruta is not None else _RUTA_PREDETERMINADA


def _leer(archivo: Path) -> dict[str, Any]:
    try:
        if not archivo.exists():
            return {"schema_version": _SCHEMA_VERSION, "updated_at": None, "executions": []}
    except OSError as error:
        raise HistorialEjecucionesError("No se pudo comprobar el archivo del historial.") from error
    try:
        with archivo.open("r", encoding="utf-8") as stream:
            datos = json.load(stream)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HistorialEjecucionesError(
            f"No se pudo leer el historial ({type(error).__name__})."
        ) from error
    if (
        not isinstance(datos, dict)
        or type(datos.get("schema_version")) is not int
        or datos.get("schema_version") != _SCHEMA_VERSION
        or not isinstance(datos.get("executions"), list)
        or "updated_at" not in datos
        or datos.get("updated_at") is not None and not _es_fecha_utc(datos["updated_at"])
    ):
        raise HistorialEjecucionesError("El historial tiene una estructura no válida.")
    normalizadas = [_normalizar_ejecucion(item) for item in datos["executions"]]
    ids = [item["execution_id"] for item in normalizadas]
    if len(ids) != len(set(ids)):
        raise HistorialEjecucionesError("El historial contiene identificadores repetidos.")
    return {
        "schema_version": _SCHEMA_VERSION,
        "updated_at": datos["updated_at"],
        "executions": sorted(normalizadas, key=_orden_cronologico),
    }


@contextmanager
def _bloqueo_archivo(archivo: Path) -> Iterator[None]:
    """Bloqueo exclusivo entre hilos y procesos, con implementaciones estándar."""
    archivo.parent.mkdir(parents=True, exist_ok=True)
    lock_path = archivo.with_name(f".{archivo.name}.lock")
    with lock_path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            inicio_espera = time.monotonic()
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if getattr(error, "winerror", None) not in (33, 36) and error.errno not in (11, 13):
                        raise
                    if time.monotonic() - inicio_espera > 30:
                        raise HistorialEjecucionesError("Se agotó el tiempo de espera para actualizar el historial.") from error
                    time.sleep(0.05)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _escribir_atomico(archivo: Path, datos: dict[str, Any]) -> None:
    temporal: str | None = None
    try:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", prefix=f".{archivo.name}.",
            suffix=".tmp", dir=archivo.parent, delete=False,
        ) as stream:
            temporal = stream.name
            json.dump(datos, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporal, archivo)
    except (OSError, TypeError, ValueError) as error:
        raise HistorialEjecucionesError("No se pudo guardar el historial de ejecuciones.") from error
    finally:
        if temporal and os.path.exists(temporal):
            try:
                os.unlink(temporal)
            except OSError:
                pass


def registrar_ejecucion(registro: dict[str, Any], ruta: str | Path | None = None) -> dict[str, Any]:
    """Añade una ejecución completa sin sobrescribir datos inválidos ni registros previos."""
    archivo = _ruta(ruta)
    normalizada = _normalizar_ejecucion(registro)
    try:
        with _LOCK, _bloqueo_archivo(archivo):
            datos = _leer(archivo)
            if any(item["execution_id"] == normalizada["execution_id"] for item in datos["executions"]):
                raise HistorialEjecucionesError("El identificador de ejecución ya existe.")
            datos["executions"].append(normalizada)
            datos["executions"].sort(key=_orden_cronologico)
            datos["updated_at"] = _ahora_utc()
            _escribir_atomico(archivo, datos)
    except HistorialEjecucionesError:
        raise
    except OSError as error:
        raise HistorialEjecucionesError("No se pudo bloquear o actualizar el historial de ejecuciones.") from error
    return dict(normalizada)


def consultar_ejecuciones(ruta: str | Path | None = None) -> list[dict[str, Any]]:
    """Devuelve una copia de todas las ejecuciones en orden cronológico ascendente."""
    archivo = _ruta(ruta)
    # El replace atómico permite leer una versión completa sin tomar un bloqueo
    # de escritura ni crear archivos auxiliares durante una consulta vacía.
    datos = _leer(archivo)
    return json.loads(json.dumps(datos["executions"], ensure_ascii=False))


def consultar_ejecucion(execution_id: str, ruta: str | Path | None = None) -> dict[str, Any] | None:
    """Busca una ejecución por ID; devuelve None si no existe."""
    if not isinstance(execution_id, str) or not execution_id.strip():
        raise HistorialEjecucionesError("El identificador de ejecución debe ser texto no vacío.")
    return next(
        (item for item in consultar_ejecuciones(ruta) if item["execution_id"] == execution_id),
        None,
    )
