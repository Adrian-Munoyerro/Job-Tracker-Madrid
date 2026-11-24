"""Filtra ofertas de empleo aplicando preferencias configurables y puntuación."""

from datetime import date, datetime, timedelta, timezone
import unicodedata
import re
from typing import Any


def normalizar_texto(texto: str) -> str:
    """Pasa el texto a minúsculas y elimina sus acentos."""
    texto_sin_acentos = unicodedata.normalize("NFD", texto)
    return "".join(
        caracter
        for caracter in texto_sin_acentos
        if unicodedata.category(caracter) != "Mn"
    ).casefold()


def _coincidencia(texto: str, preferencias: list[str]) -> str | None:
    """Devuelve la preferencia coincidente, ignorando caso y acentos."""
    texto_normalizado = normalizar_texto(texto)
    for preferencia in preferencias:
        preferencia_normalizada = normalizar_texto(preferencia)
        if preferencia_normalizada and preferencia_normalizada in texto_normalizado:
            return preferencia
    return None


def _textos_tecnicos(oferta: dict[str, Any]) -> str:
    """Combina los campos habituales que pueden describir tecnologías."""
    partes: list[str] = []
    for campo in ("title", "description", "technologies", "skills"):
        valor = oferta.get(campo)
        if isinstance(valor, str):
            partes.append(valor)
        elif isinstance(valor, list):
            partes.extend(elemento for elemento in valor if isinstance(elemento, str))
    return " ".join(partes)


_PATRON_EXPERIENCIA = re.compile(r"^(al menos|mas de)\s+(\d+)\s+anos?$")
_PATRON_FECHA_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXPERIENCIA_CERO = {
    "no requerida",
    "sin experiencia",
    "no se requiere experiencia",
}


def _interpretar_experiencia(valor: object) -> int | None:
    """Devuelve años mínimos solo para formatos explícitos y reconocidos.

    ``más de N años`` se interpreta conservadoramente como al menos N+1 años.
    Los textos ambiguos, vacíos o ausentes devuelven None y quedan pendientes.
    """
    if not isinstance(valor, str) or not valor.strip():
        return None

    texto = " ".join(normalizar_texto(valor).split())
    if texto in _EXPERIENCIA_CERO:
        return 0

    coincidencia = _PATRON_EXPERIENCIA.fullmatch(texto)
    if coincidencia is None:
        return None

    tipo_requisito, cantidad = coincidencia.groups()
    anios = int(cantidad)
    return anios + 1 if tipo_requisito == "mas de" else anios


def _interpretar_fecha_publicacion(valor: object) -> datetime | date | None:
    """Parsea fechas ISO zonificadas o fechas sin hora con precisión de día."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    texto = valor.strip()
    if _PATRON_FECHA_DIA.fullmatch(texto):
        try:
            return date.fromisoformat(texto)
        except ValueError:
            return None
    if texto.endswith("Z"):
        texto = f"{texto[:-1]}+00:00"
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        return None
    if fecha.tzinfo is None or fecha.utcoffset() is None:
        return None
    return fecha.astimezone(timezone.utc)


def _ahora_utc() -> datetime:
    """Devuelve la hora actual con zona UTC para comparar fechas publicadas."""
    return datetime.now(timezone.utc)


def filtrar_ofertas(
    ofertas: list[dict[str, Any]], configuracion: dict[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    """Separa ofertas por puntuación y devuelve puntuación y motivos de cada una.

    Cada resultado incluye una copia superficial del diccionario original en
    ``oferta``, junto con ``puntuacion`` y ``motivos``. Las preferencias se
    comparan como subcadenas sin distinguir mayúsculas ni acentos.
    """
    pesos = {"job_titles": 3, "locations": 2, "modalities": 1}
    preferencias = {
        clave: configuracion.get(clave, [])
        for clave in ("job_titles", "locations", "modalities", "technologies")
    }
    for clave, valores in preferencias.items():
        if not isinstance(valores, list) or any(not isinstance(valor, str) for valor in valores):
            raise ValueError(f"La configuración '{clave}' debe ser una lista de textos.")

    puntuacion_minima = configuracion.get("minimum_score", 3)
    if not isinstance(puntuacion_minima, int) or isinstance(puntuacion_minima, bool):
        raise ValueError("La configuración 'minimum_score' debe ser un entero.")

    max_experiencia = configuracion.get("max_experience_years", 2)
    if max_experiencia is not None and (
        not isinstance(max_experiencia, int)
        or isinstance(max_experiencia, bool)
        or max_experiencia < 0
    ):
        raise ValueError(
            "La configuración 'max_experience_years' debe ser un entero no negativo o None."
        )

    max_antiguedad_publicacion = configuracion.get("max_publication_age_days", 7)
    if max_antiguedad_publicacion is not None and (
        not isinstance(max_antiguedad_publicacion, int)
        or isinstance(max_antiguedad_publicacion, bool)
        or max_antiguedad_publicacion < 0
    ):
        raise ValueError(
            "La configuración 'max_publication_age_days' debe ser un entero "
            "no negativo o None."
        )

    resultado: dict[str, list[dict[str, Any]]] = {
        "relevantes": [],
        "descartadas": [],
        "pendientes_revision": [],
    }

    ahora = _ahora_utc() if max_antiguedad_publicacion is not None else None

    for oferta in ofertas:
        puntuacion = 0
        motivos: list[str] = []
        fecha_publicacion = _interpretar_fecha_publicacion(oferta.get("published"))
        publicacion_desconocida = fecha_publicacion is None
        publicacion_antigua = False
        if (
            max_antiguedad_publicacion is not None
            and fecha_publicacion is not None
            and ahora is not None
        ):
            if isinstance(fecha_publicacion, datetime):
                publicacion_antigua = (
                    ahora - fecha_publicacion > timedelta(days=max_antiguedad_publicacion)
                )
            else:
                publicacion_antigua = (
                    ahora.date() - fecha_publicacion
                ).days > max_antiguedad_publicacion
        if publicacion_antigua:
            motivos.append(
                f"Publicación: supera el límite de {max_antiguedad_publicacion} días"
            )
        elif publicacion_desconocida:
            motivos.append(
                "Fecha de publicación ausente o inválida; pendiente de revisión"
            )

        anios_experiencia = _interpretar_experiencia(oferta.get("experience"))
        supera_limite_experiencia = (
            max_experiencia is not None
            and anios_experiencia is not None
            and anios_experiencia > max_experiencia
        )
        if supera_limite_experiencia:
            motivos.append(
                f"Experiencia: {oferta['experience']} "
                f"(supera el límite de {max_experiencia} años)"
            )
        elif anios_experiencia is None:
            motivos.append("Experiencia no indicada o pendiente de revisión")

        for clave, campo, etiqueta in (
            ("job_titles", "title", "Puesto"),
            ("locations", "location", "Ubicación"),
            ("modalities", "modality", "Modalidad"),
        ):
            valor = oferta.get(campo, "")
            texto = valor if isinstance(valor, str) else ""
            preferencia = _coincidencia(texto, preferencias[clave])
            if preferencia is not None:
                puntos = pesos[clave]
                puntuacion += puntos
                motivos.append(f"{etiqueta}: {preferencia} (+{puntos})")

        texto_tecnico = _textos_tecnicos(oferta)
        for tecnologia in preferencias["technologies"]:
            if _coincidencia(texto_tecnico, [tecnologia]) is not None:
                puntuacion += 1
                motivos.append(f"Tecnología: {tecnologia} (+1)")

        if puntuacion == 0:
            motivos.append("Sin coincidencias con las preferencias")

        registro = {
            "oferta": dict(oferta),
            "puntuacion": puntuacion,
            "motivos": motivos,
        }
        if publicacion_desconocida:
            categoria = "pendientes_revision"
        elif publicacion_antigua or supera_limite_experiencia:
            categoria = "descartadas"
        elif puntuacion < puntuacion_minima:
            categoria = "descartadas"
        else:
            categoria = "relevantes"
        resultado[categoria].append(registro)

    return resultado


def mostrar_resultados(resultados: dict[str, list[dict[str, Any]]]) -> None:
    """Imprime ofertas relevantes, descartadas y pendientes de revisión."""
    etiquetas = {
        "relevantes": "Relevantes",
        "descartadas": "Descartadas",
        "pendientes_revision": "Pendientes de revisión",
    }
    for categoria, etiqueta in etiquetas.items():
        registros = resultados.get(categoria, [])
        print(f"{etiqueta}: {len(registros)}")
        for registro in registros:
            oferta = registro["oferta"]
            titulo = oferta.get("title", "(sin título)")
            empresa = oferta.get("company", "(sin empresa)")
            motivos = "; ".join(registro["motivos"])
            print(f"- {titulo} | {empresa} | {registro['puntuacion']} puntos | {motivos}")
