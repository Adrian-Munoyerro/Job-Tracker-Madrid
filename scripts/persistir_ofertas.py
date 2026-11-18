"""Almacena ofertas detectadas con trazabilidad de sus sucesivas detecciones."""

from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
import unicodedata

from scripts.deduplicar_ofertas import DeduplicacionError, deduplicar_ofertas


class PersistenciaError(ValueError):
    """Indica que el almacenamiento no se pudo leer, validar o guardar."""


_RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
_SCHEMA_VERSION = 1


def _ahora_utc() -> str:
    """Devuelve la fecha actual en ISO 8601 con zona UTC explícita."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _leer_almacenamiento(ruta: Path) -> dict[str, Any] | None:
    """Lee y valida el almacén previo; nunca ignora un archivo corrupto."""
    if not ruta.exists():
        return None

    try:
        with ruta.open("r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except json.JSONDecodeError as error:
        raise PersistenciaError(
            f"El almacenamiento contiene JSON inválido: línea {error.lineno}, "
            f"columna {error.colno}. No se sobrescribió."
        ) from error
    except UnicodeDecodeError as error:
        raise PersistenciaError(
            "El almacenamiento no está codificado en UTF-8. No se sobrescribió."
        ) from error
    except OSError as error:
        raise PersistenciaError(f"No se pudo leer el almacenamiento '{ruta}': {error}") from error

    if not isinstance(datos, dict):
        raise PersistenciaError("La raíz del almacenamiento debe ser un objeto JSON.")
    if type(datos.get("schema_version")) is not int or datos["schema_version"] != _SCHEMA_VERSION:
        raise PersistenciaError(
            f"Versión de esquema no compatible: se esperaba {_SCHEMA_VERSION}."
        )
    if not isinstance(datos.get("updated_at"), str):
        raise PersistenciaError("El almacenamiento debe incluir 'updated_at' como texto.")
    registros = datos.get("offers")
    if not isinstance(registros, list):
        raise PersistenciaError("El almacenamiento debe incluir 'offers' como lista.")

    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise PersistenciaError(f"El registro almacenado {indice} debe ser un objeto.")
        if not isinstance(registro.get("offer"), dict):
            raise PersistenciaError(f"El registro almacenado {indice} no contiene una oferta.")
        if not isinstance(registro.get("first_seen_at"), str):
            raise PersistenciaError(f"El registro almacenado {indice} no tiene first_seen_at válido.")
        if not isinstance(registro.get("last_seen_at"), str):
            raise PersistenciaError(f"El registro almacenado {indice} no tiene last_seen_at válido.")
        detecciones = registro.get("detecciones")
        if not isinstance(detecciones, list) or any(
            not isinstance(deteccion, dict)
            or not {"source", "source_id", "url", "detected_at"}.issubset(deteccion)
            for deteccion in detecciones
        ):
            raise PersistenciaError(
                f"El registro almacenado {indice} tiene una lista de detecciones inválida."
            )

    return datos


def _normalizar_fuente(source: str) -> str:
    """Normaliza el nombre de la fuente para reconocerla entre ejecuciones."""
    descompuesto = unicodedata.normalize("NFD", source)
    sin_acentos = "".join(
        caracter
        for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def _clave_deteccion(deteccion: dict[str, Any]) -> tuple[str, str] | None:
    """Devuelve la identidad de una detección si fuente e ID son utilizables."""
    source = deteccion.get("source")
    source_id = deteccion.get("source_id")
    if not isinstance(source, str) or not source.strip():
        return None
    if isinstance(source_id, bool) or not isinstance(source_id, (str, int)):
        return None
    if isinstance(source_id, str) and not source_id.strip():
        return None
    return _normalizar_fuente(source), str(source_id).strip()


def _registrar_deteccion(
    registro: dict[str, Any], oferta: dict[str, Any], momento: str
) -> None:
    """Añade una procedencia nueva o actualiza la ya registrada."""
    deteccion = {
        "source": oferta.get("source"),
        "source_id": oferta.get("source_id"),
        "url": oferta.get("url"),
        "detected_at": momento,
    }
    clave = _clave_deteccion(deteccion)
    if clave is not None:
        for existente in registro["detecciones"]:
            if _clave_deteccion(existente) == clave:
                # Mantiene una sola entrada por fuente/ID y registra la URL vista más reciente.
                existente["url"] = deteccion["url"]
                existente["detected_at"] = momento
                return
    registro["detecciones"].append(deteccion)


def _nuevo_registro(oferta: dict[str, Any], momento: str) -> dict[str, Any]:
    """Crea la entrada persistente inicial para una oferta."""
    registro: dict[str, Any] = {
        "offer": deepcopy(oferta),
        "first_seen_at": momento,
        "last_seen_at": momento,
        "detecciones": [],
    }
    _registrar_deteccion(registro, oferta, momento)
    return registro


def _crear_backup(ruta: Path) -> Path:
    """Copia el almacenamiento previo a la carpeta backups del proyecto."""
    directorio_backups = _RAIZ_PROYECTO / "backups"
    directorio_backups.mkdir(parents=True, exist_ok=True)
    marca_tiempo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    nombre_base = f"{ruta.name}.{marca_tiempo}.bak"
    destino = directorio_backups / nombre_base
    sufijo = 1
    while destino.exists():
        destino = directorio_backups / f"{ruta.name}.{marca_tiempo}.{sufijo}.bak"
        sufijo += 1
    shutil.copy2(ruta, destino)
    return destino


def _escribir_atomico(ruta: Path, datos: dict[str, Any], existia: bool) -> None:
    """Escribe primero en un temporal del mismo directorio y luego reemplaza."""
    temporal: str | None = None
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if existia:
            _crear_backup(ruta)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{ruta.name}.",
            suffix=".tmp",
            dir=ruta.parent,
            delete=False,
        ) as archivo:
            temporal = archivo.name
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
            archivo.flush()
            os.fsync(archivo.fileno())

        os.replace(temporal, ruta)
    except (OSError, TypeError, ValueError) as error:
        raise PersistenciaError(f"No se pudo guardar el almacenamiento '{ruta}': {error}") from error
    finally:
        if temporal is not None and os.path.exists(temporal):
            try:
                os.unlink(temporal)
            except OSError:
                pass


def persistir_ofertas(
    ofertas: list[dict[str, Any]], ruta: str | Path | None = None
) -> dict[str, Any]:
    """Añade o actualiza ofertas detectadas en el almacén JSON persistente.

    El almacenamiento predeterminado es ``data/ofertas_detectadas.json`` en
    la raíz del proyecto. ``nuevas`` y ``actualizadas`` son conteos; los
    posibles duplicados son los grupos devueltos por el deduplicador sobre la
    unión de registros previos y entradas de esta ejecución.
    """
    if not isinstance(ofertas, list) or any(not isinstance(oferta, dict) for oferta in ofertas):
        raise PersistenciaError("La entrada debe ser una lista de diccionarios de ofertas.")

    ruta_almacenamiento = (
        Path(ruta) if ruta is not None else _RAIZ_PROYECTO / "data" / "ofertas_detectadas.json"
    ).resolve()
    almacenamiento = _leer_almacenamiento(ruta_almacenamiento)
    registros_anteriores = almacenamiento["offers"] if almacenamiento else []
    ofertas_anteriores = [registro["offer"] for registro in registros_anteriores]
    ofertas_combinadas = ofertas_anteriores + ofertas

    try:
        conservadas, confirmadas, posibles = deduplicar_ofertas(ofertas_combinadas)
    except DeduplicacionError as error:
        raise PersistenciaError(f"No se pudieron deduplicar las ofertas: {error}") from error

    indices_duplicados = {
        duplicado["indice_original"]: duplicado["indice_conservado"]
        for duplicado in confirmadas
    }
    indices_conservados = [
        indice
        for indice in range(len(ofertas_combinadas))
        if indice not in indices_duplicados
    ]
    posicion_por_indice = {
        indice: posicion for posicion, indice in enumerate(indices_conservados)
    }

    momento = _ahora_utc()
    nuevos_registros: list[dict[str, Any]] = []
    for indice in indices_conservados:
        if indice < len(registros_anteriores):
            nuevos_registros.append(deepcopy(registros_anteriores[indice]))
        else:
            nuevos_registros.append(_nuevo_registro(ofertas_combinadas[indice], momento))

    ofertas_actualizadas_por_posicion: dict[int, dict[str, Any]] = {}
    indices_nuevas = [
        indice for indice in indices_conservados if indice >= len(registros_anteriores)
    ]
    nuevas_ofertas = [deepcopy(ofertas_combinadas[indice]) for indice in indices_nuevas]
    for indice_entrada, oferta in enumerate(ofertas, start=len(registros_anteriores)):
        indice_canonico = indices_duplicados.get(indice_entrada, indice_entrada)
        posicion = posicion_por_indice[indice_canonico]
        registro = nuevos_registros[posicion]
        registro["last_seen_at"] = momento
        _registrar_deteccion(registro, oferta, momento)
        if indice_canonico < len(registros_anteriores):
            ofertas_actualizadas_por_posicion.setdefault(posicion, deepcopy(oferta))

    def oferta_con_fechas_persistencia(
        oferta: dict[str, Any], posicion: int
    ) -> dict[str, Any]:
        """Añade first/last seen autoritativos sin alterar la oferta original."""
        resultado = deepcopy(oferta)
        registro = nuevos_registros[posicion]
        resultado["first_seen_at"] = registro["first_seen_at"]
        resultado["last_seen_at"] = registro["last_seen_at"]
        return resultado

    nuevas_ofertas_con_metadatos = [
        oferta_con_fechas_persistencia(
            ofertas_combinadas[indice], posicion_por_indice[indice]
        )
        for indice in indices_nuevas
    ]
    ofertas_actualizadas_con_metadatos = [
        oferta_con_fechas_persistencia(oferta, posicion)
        for posicion, oferta in ofertas_actualizadas_por_posicion.items()
    ]

    nuevo_almacenamiento = {
        "schema_version": _SCHEMA_VERSION,
        "updated_at": momento,
        "offers": nuevos_registros,
    }
    _escribir_atomico(ruta_almacenamiento, nuevo_almacenamiento, almacenamiento is not None)

    return {
        # Se conservan los conteos y la clave histórica para compatibilidad.
        "nuevas": len(nuevas_ofertas),
        "actualizadas": len(ofertas_actualizadas_por_posicion),
        "nuevas_ofertas": nuevas_ofertas,
        "ofertas_actualizadas": list(ofertas_actualizadas_por_posicion.values()),
        # Contratos aditivos para consumidores que necesitan fechas de detección.
        "nuevas_ofertas_con_metadatos": nuevas_ofertas_con_metadatos,
        "ofertas_actualizadas_con_metadatos": ofertas_actualizadas_con_metadatos,
        "total_almacenado": len(nuevos_registros),
        "posibles_duplicados": posibles,
        "ruta": ruta_almacenamiento,
        "ruta_almacenamiento": ruta_almacenamiento,
    }
