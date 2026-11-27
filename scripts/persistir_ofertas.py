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

from scripts.deduplicar_ofertas import (
    DeduplicacionError,
    clave_url_normalizada,
    deduplicar_ofertas,
)


class PersistenciaError(ValueError):
    """Indica que el almacenamiento no se pudo leer, validar o guardar."""


_RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
_SCHEMA_VERSION = 1
_CAMPOS_PROCEDENCIA = ("source_actor", "source_run_id", "extraction_method", "captured_at")
_CAMPOS_VOLATILES_ORDEN = frozenset({"captured_at", "source_run_id"})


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
    """Usa fuente+ID o, si falta, fuente+URL HTTP(S) normalizada."""
    source = deteccion.get("source")
    source_id = deteccion.get("source_id")
    if not isinstance(source, str) or not source.strip():
        return None
    fuente_normalizada = _normalizar_fuente(source)
    if (
        not isinstance(source_id, bool)
        and isinstance(source_id, (str, int))
        and (not isinstance(source_id, str) or source_id.strip())
    ):
        return fuente_normalizada, f"id:{str(source_id).strip()}"

    url = clave_url_normalizada(deteccion.get("url"))
    if url is not None:
        return fuente_normalizada, f"url:{url!r}"
    return None


def _tiene_valor(valor: Any) -> bool:
    """Un valor vacío no debe borrar información ya persistida."""
    if valor is None:
        return False
    if isinstance(valor, str):
        return bool(valor.strip())
    if isinstance(valor, (list, dict, tuple, set)):
        return bool(valor)
    return True


def _fusionar_campos(
    existentes: dict[str, Any], nuevos: dict[str, Any], *, reemplazar: bool = True
) -> dict[str, Any]:
    """Copia campos disponibles; opcionalmente solo completa huecos."""
    resultado = deepcopy(existentes)
    for campo, valor in nuevos.items():
        if not _tiene_valor(valor):
            continue
        actual = resultado.get(campo)
        if isinstance(actual, dict) and isinstance(valor, dict):
            resultado[campo] = _fusionar_campos(
                actual, valor, reemplazar=reemplazar
            )
            continue
        if reemplazar or not _tiene_valor(resultado.get(campo)):
            # Las listas son valores indivisibles: sustituir la lista completa
            # cuando se actualiza; nunca combinar sus elementos por posición.
            resultado[campo] = deepcopy(valor)
    return resultado


def _registrar_deteccion(
    registro: dict[str, Any],
    oferta: dict[str, Any],
    momento: str,
    *,
    conservar_oferta: bool = False,
) -> None:
    """Añade/actualiza una procedencia conservando metadatos disponibles."""
    deteccion = {
        "source": oferta.get("source"),
        "source_id": oferta.get("source_id"),
        "url": oferta.get("url"),
        "detected_at": momento,
    }
    for campo in _CAMPOS_PROCEDENCIA:
        valor = oferta.get(campo)
        if _tiene_valor(valor):
            deteccion[campo] = deepcopy(valor)
    if conservar_oferta:
        deteccion["offer"] = deepcopy(oferta)

    clave = _clave_deteccion(deteccion)
    if clave is not None:
        for existente in registro["detecciones"]:
            if _clave_deteccion(existente) == clave:
                for campo, valor in deteccion.items():
                    if campo in {"source", "source_id"}:
                        continue
                    if not _tiene_valor(valor):
                        continue
                    if campo == "offer" and isinstance(existente.get(campo), dict):
                        existente[campo] = _fusionar_campos(existente[campo], valor)
                    else:
                        existente[campo] = deepcopy(valor)
                return
    registro["detecciones"].append(deteccion)


def _fechas_extremas(*valores: str) -> tuple[str, str]:
    """Ordena ISO con zona en UTC; si hay fechas ambiguas, usa extremos léxicos.

    Una fecha ingenua o inválida no se convierte a UTC. Si aparece alguna, no
    se puede afirmar un orden cronológico común; se preservan los strings
    originales elegidos por orden léxico estable, sin fabricar una zona/fecha.
    """
    if not valores:
        return "", ""
    interpretadas: list[tuple[datetime, str]] = []
    for fecha in valores:
        try:
            parseada = datetime.fromisoformat(fecha.replace("Z", "+00:00"))
            if parseada.tzinfo is None:
                raise ValueError("timestamp sin zona")
            interpretadas.append((parseada.astimezone(timezone.utc), fecha))
        except (ValueError, OverflowError):
            interpretadas = []
            break
    if len(interpretadas) == len(valores):
        return min(interpretadas)[1], max(interpretadas)[1]
    ordenadas = sorted(valores)
    return ordenadas[0], ordenadas[-1]


def _misma_procedencia(primera: dict[str, Any], segunda: dict[str, Any]) -> bool:
    """Indica si dos ofertas comparten la identidad fuente/ID normalizada."""
    clave_primera = _clave_deteccion(primera)
    clave_segunda = _clave_deteccion(segunda)
    return clave_primera is not None and clave_primera == clave_segunda


def _fusionar_oferta(
    canonica: dict[str, Any], observada: dict[str, Any], *, misma_fuente: bool
) -> dict[str, Any]:
    """Actualiza datos sin cambiar la identidad de la oferta canónica."""
    resultado = _fusionar_campos(
        canonica, observada, reemplazar=misma_fuente
    )
    if misma_fuente:
        for campo in ("source", "source_id"):
            if campo in canonica:
                resultado[campo] = deepcopy(canonica[campo])
    return resultado


def _clave_orden_determinista(oferta: dict[str, Any]) -> str:
    """Ordena por contenido estable, sin usar metadatos de ejecución/captura.

    Los campos excluidos solo afectan al desempate de nuevas ofertas. Siguen
    intactos en la oferta persistida y en las detecciones de cada procedencia.
    """
    try:
        contenido_estable = {
            campo: valor
            for campo, valor in oferta.items()
            if campo not in _CAMPOS_VOLATILES_ORDEN
        }
        return json.dumps(
            contenido_estable,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as error:
        raise PersistenciaError(
            "Las ofertas deben contener únicamente datos serializables como JSON."
        ) from error


def _fusionar_detecciones(destino: dict[str, Any], deteccion: dict[str, Any]) -> None:
    """Incorpora una detección histórica sin perder campos adicionales."""
    clave = _clave_deteccion(deteccion)
    for existente in destino["detecciones"]:
        if clave is not None and _clave_deteccion(existente) == clave:
            existente_fecha = existente.get("detected_at")
            nueva_fecha = deteccion.get("detected_at")
            fecha_mas_reciente = nueva_fecha
            if isinstance(existente_fecha, str) and isinstance(nueva_fecha, str):
                _, fecha_mas_reciente = _fechas_extremas(existente_fecha, nueva_fecha)
            for campo, valor in deteccion.items():
                if campo in {"source", "source_id"} or not _tiene_valor(valor):
                    continue
                if campo == "detected_at":
                    existente[campo] = fecha_mas_reciente
                    continue
                if campo == "offer" and isinstance(existente.get(campo), dict):
                    existente[campo] = _fusionar_campos(existente[campo], valor)
                else:
                    existente[campo] = deepcopy(valor)
            return
    destino["detecciones"].append(deepcopy(deteccion))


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

    El reemplazo del archivo es atómico. No hay bloqueo entre procesos: se
    presupone un único escritor local; CLI y GUI ejecutadas simultáneamente
    podrían competir en el ciclo de lectura-modificación-escritura.
    """
    if not isinstance(ofertas, list) or any(not isinstance(oferta, dict) for oferta in ofertas):
        raise PersistenciaError("La entrada debe ser una lista de diccionarios de ofertas.")

    ruta_almacenamiento = (
        Path(ruta) if ruta is not None else _RAIZ_PROYECTO / "data" / "ofertas_detectadas.json"
    ).resolve()
    almacenamiento = _leer_almacenamiento(ruta_almacenamiento)
    registros_anteriores = almacenamiento["offers"] if almacenamiento else []
    ofertas_anteriores = [registro["offer"] for registro in registros_anteriores]
    # Las ofertas ya almacenadas siguen siendo canónicas. Entre ofertas nuevas
    # equivalentes, un orden JSON estable evita que el orden de selección de
    # fuentes decida la representación canónica.
    ofertas_ordenadas_con_indices = sorted(
        enumerate(ofertas), key=lambda elemento: _clave_orden_determinista(elemento[1])
    )
    ofertas_ordenadas = [oferta for _, oferta in ofertas_ordenadas_con_indices]
    indice_original_por_indice_ordenado = {
        indice: indice for indice in range(len(registros_anteriores))
    }
    indice_original_por_indice_ordenado.update({
        len(registros_anteriores) + indice_ordenado:
        len(registros_anteriores) + indice_original
        for indice_ordenado, (indice_original, _) in enumerate(ofertas_ordenadas_con_indices)
    })
    ofertas_combinadas = ofertas_anteriores + ofertas_ordenadas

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

    indices_nuevas = [
        indice for indice in indices_conservados if indice >= len(registros_anteriores)
    ]
    posiciones_actualizadas: set[int] = set()

    # Incorporar cada registro antiguo a su registro canónico. Esto también compacta
    # los duplicados confirmados históricos sin descartar detalles de origen ni fechas.
    for indice, registro_antiguo in enumerate(registros_anteriores):
        indice_canonico = indices_duplicados.get(indice, indice)
        posicion = posicion_por_indice[indice_canonico]
        destino = nuevos_registros[posicion]
        oferta_antigua = registro_antiguo["offer"]
        misma_fuente = _misma_procedencia(destino["offer"], oferta_antigua)
        destino["offer"] = _fusionar_oferta(
            destino["offer"], oferta_antigua, misma_fuente=misma_fuente
        )
        destino["first_seen_at"], destino["last_seen_at"] = _fechas_extremas(
            destino["first_seen_at"], registro_antiguo["first_seen_at"],
            destino["last_seen_at"], registro_antiguo["last_seen_at"],
        )
        for deteccion in registro_antiguo["detecciones"]:
            _fusionar_detecciones(destino, deteccion)
        if not registro_antiguo["detecciones"]:
            _registrar_deteccion(
                destino, oferta_antigua, registro_antiguo["last_seen_at"],
                conservar_oferta=not misma_fuente,
            )
        elif not misma_fuente:
            # Un registro de un esquema anterior puede no haber conservado la oferta secundaria.
            _registrar_deteccion(
                destino, oferta_antigua, registro_antiguo["last_seen_at"],
                conservar_oferta=True,
            )

    # Procesar el lote actual. Las observaciones de la misma fuente actualizan los campos
    # informados; las coincidencias de URL entre fuentes solo completan huecos canónicos
    # y conservan la oferta completa en la detección de esa fuente.
    for indice_entrada, oferta_entrada in enumerate(
        ofertas_ordenadas, start=len(registros_anteriores)
    ):
        indice_canonico = indices_duplicados.get(indice_entrada, indice_entrada)
        posicion = posicion_por_indice[indice_canonico]
        destino = nuevos_registros[posicion]
        misma_fuente = _misma_procedencia(destino["offer"], oferta_entrada)
        destino["offer"] = _fusionar_oferta(
            destino["offer"], oferta_entrada, misma_fuente=misma_fuente
        )
        destino["last_seen_at"] = momento
        _registrar_deteccion(
            destino, oferta_entrada, momento, conservar_oferta=not misma_fuente
        )
        if indice_canonico < len(registros_anteriores):
            posiciones_actualizadas.add(posicion)

    indices_nuevas.sort(key=lambda indice: indice_original_por_indice_ordenado[indice])
    nuevas_ofertas = [
        deepcopy(nuevos_registros[posicion_por_indice[indice]]["offer"])
        for indice in indices_nuevas
    ]
    ofertas_actualizadas = [
        deepcopy(nuevos_registros[posicion]["offer"])
        for posicion in sorted(posiciones_actualizadas)
    ]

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
            nuevos_registros[posicion_por_indice[indice]]["offer"],
            posicion_por_indice[indice],
        )
        for indice in indices_nuevas
    ]
    ofertas_actualizadas_con_metadatos = [
        oferta_con_fechas_persistencia(oferta, posicion)
        for posicion, oferta in zip(
            sorted(posiciones_actualizadas), ofertas_actualizadas, strict=True
        )
    ]

    nuevo_almacenamiento = {
        "schema_version": _SCHEMA_VERSION,
        "updated_at": momento,
        "offers": nuevos_registros,
    }
    _escribir_atomico(ruta_almacenamiento, nuevo_almacenamiento, almacenamiento is not None)

    posibles_publicos = deepcopy(posibles)
    for grupo in posibles_publicos:
        pares = sorted(
            zip(grupo["indices_originales"], grupo["ofertas"], strict=True),
            key=lambda par: indice_original_por_indice_ordenado[par[0]],
        )
        grupo["indices_originales"] = [
            indice_original_por_indice_ordenado[indice] for indice, _ in pares
        ]
        grupo["ofertas"] = [oferta for _, oferta in pares]

    return {
        # Se conservan los conteos y la clave histórica para compatibilidad.
        "nuevas": len(nuevas_ofertas),
        "actualizadas": len(posiciones_actualizadas),
        "nuevas_ofertas": nuevas_ofertas,
        "ofertas_actualizadas": ofertas_actualizadas,
        # Contratos aditivos para consumidores que necesitan fechas de detección.
        "nuevas_ofertas_con_metadatos": nuevas_ofertas_con_metadatos,
        "ofertas_actualizadas_con_metadatos": ofertas_actualizadas_con_metadatos,
        "total_almacenado": len(nuevos_registros),
        "posibles_duplicados": posibles_publicos,
        "ruta": ruta_almacenamiento,
        "ruta_almacenamiento": ruta_almacenamiento,
    }
