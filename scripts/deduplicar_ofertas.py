"""Deduplica ofertas por procedencia y URL y señala coincidencias probables."""

from copy import deepcopy
from typing import Any
from urllib.parse import parse_qsl, urlsplit
import unicodedata


class DeduplicacionError(ValueError):
    """Indica que la colección de ofertas tiene una estructura incorrecta."""


_PARAMETROS_SEGUIMIENTO = {
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "refid",
    "referrer",
    "referrerid",
    "trk",
    "trackingid",
    "veroid",
}


def _normalizar_texto(valor: str) -> str:
    """Ignora mayúsculas, acentos y diferencias de espacios en blanco."""
    descompuesto = unicodedata.normalize("NFD", valor)
    sin_acentos = "".join(
        caracter
        for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def _clave_origen(oferta: dict[str, Any]) -> tuple[str, str] | None:
    """Devuelve una clave de fuente e ID solo si ambos valores son utilizables."""
    source = oferta.get("source")
    source_id = oferta.get("source_id")
    if not isinstance(source, str) or not source.strip():
        return None
    if isinstance(source_id, bool) or not isinstance(source_id, (str, int)):
        return None
    if isinstance(source_id, str) and not source_id.strip():
        return None

    return _normalizar_texto(source), str(source_id).strip()


def _es_parametro_seguimiento(nombre: str) -> bool:
    """Reconoce parámetros de seguimiento comunes, sin eliminar otros datos."""
    compacto = nombre.casefold().replace("_", "").replace("-", "")
    return compacto.startswith("utm") or compacto in _PARAMETROS_SEGUIMIENTO


def _clave_url(valor: Any) -> tuple[Any, ...] | None:
    """Normaliza una URL HTTP(S); devuelve None cuando está mal formada."""
    if not isinstance(valor, str) or not valor:
        return None
    if any(caracter.isspace() for caracter in valor) or "\\" in valor:
        return None

    try:
        partes = urlsplit(valor)
        hostname = partes.hostname
        puerto = partes.port
    except ValueError:
        return None

    esquema = partes.scheme.casefold()
    if esquema not in {"http", "https"} or not hostname:
        return None
    if partes.netloc.endswith(":"):
        return None

    hostname = hostname.casefold()
    puerto_predeterminado = 80 if esquema == "http" else 443
    usa_puerto_predeterminado = puerto is None or puerto == puerto_predeterminado
    grupo_esquema = "http-https" if usa_puerto_predeterminado else esquema
    puerto_normalizado = None if puerto == puerto_predeterminado else puerto

    ruta = partes.path.rstrip("/") or "/"
    parametros = [
        (nombre, valor_parametro)
        for nombre, valor_parametro in parse_qsl(partes.query, keep_blank_values=True)
        if not _es_parametro_seguimiento(nombre)
    ]
    consulta = tuple(sorted(parametros))

    return grupo_esquema, hostname, puerto_normalizado, ruta, consulta


def clave_url_normalizada(valor: Any) -> tuple[Any, ...] | None:
    """Expone la clave URL validada para reutilizarla al identificar detecciones."""
    return _clave_url(valor)


def _clave_posible(oferta: dict[str, Any]) -> tuple[str, str, str] | None:
    """Crea la clave conservadora de empresa, título y ubicación."""
    valores = (oferta.get("company"), oferta.get("title"), oferta.get("location"))
    if any(not isinstance(valor, str) or not valor.strip() for valor in valores):
        return None
    if _normalizar_texto(valores[0]) == _normalizar_texto("Empresa no publicada"):
        return None
    return tuple(_normalizar_texto(valor) for valor in valores)  # type: ignore[arg-type,return-value]


def deduplicar_ofertas(
    ofertas: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Separa ofertas conservadas, duplicados confirmados y posibles duplicados.

    Los índices de trazabilidad son de base cero. Los duplicados confirmados
    se resuelven primero por ``source/source_id`` y luego por URL. Los posibles
    duplicados permanecen en ``ofertas_conservadas``.
    """
    if not isinstance(ofertas, list):
        raise DeduplicacionError("La entrada debe ser una lista de ofertas.")
    if any(not isinstance(oferta, dict) for oferta in ofertas):
        raise DeduplicacionError("Cada oferta debe ser un diccionario.")

    ofertas_conservadas: list[dict[str, Any]] = []
    duplicadas_confirmadas: list[dict[str, Any]] = []
    origenes_vistos: dict[tuple[str, str], int] = {}
    urls_vistas: dict[tuple[Any, ...], int] = {}
    grupos_posibles: dict[tuple[str, str, str], list[tuple[int, dict[str, Any]]]] = {}

    for indice, oferta in enumerate(ofertas):
        clave_origen = _clave_origen(oferta)
        clave_url = _clave_url(oferta.get("url"))

        indice_conservado = None
        criterio = None
        clave = None
        if clave_origen is not None and clave_origen in origenes_vistos:
            indice_conservado = origenes_vistos[clave_origen]
            criterio = "source_id"
            clave = clave_origen
        elif clave_url is not None and clave_url in urls_vistas:
            indice_conservado = urls_vistas[clave_url]
            criterio = "url"
            clave = clave_url

        if indice_conservado is not None:
            duplicadas_confirmadas.append(
                {
                    "oferta": deepcopy(oferta),
                    "indice_original": indice,
                    "indice_conservado": indice_conservado,
                    "criterio": criterio,
                    "clave": clave,
                }
            )
            if clave_origen is not None:
                origenes_vistos.setdefault(clave_origen, indice_conservado)
            if clave_url is not None:
                urls_vistas.setdefault(clave_url, indice_conservado)
            continue

        ofertas_conservadas.append(deepcopy(oferta))
        if clave_origen is not None:
            origenes_vistos[clave_origen] = indice
        if clave_url is not None:
            urls_vistas[clave_url] = indice

        clave_posible = _clave_posible(oferta)
        if clave_posible is not None:
            grupos_posibles.setdefault(clave_posible, []).append((indice, oferta))

    posibles_duplicados = [
        {
            "indices_originales": [indice for indice, _ in grupo],
            "ofertas": [deepcopy(oferta) for _, oferta in grupo],
        }
        for grupo in grupos_posibles.values()
        if len(grupo) > 1
    ]

    return ofertas_conservadas, duplicadas_confirmadas, posibles_duplicados
