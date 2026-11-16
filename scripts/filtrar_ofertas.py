"""Filtra ofertas de empleo aplicando preferencias configurables y puntuación."""

from typing import Any
import unicodedata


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

    resultado: dict[str, list[dict[str, Any]]] = {
        "relevantes": [],
        "descartadas": [],
    }

    for oferta in ofertas:
        puntuacion = 0
        motivos: list[str] = []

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

        registro = {
            "oferta": dict(oferta),
            "puntuacion": puntuacion,
            "motivos": motivos or ["Sin coincidencias con las preferencias"],
        }
        categoria = "relevantes" if puntuacion >= puntuacion_minima else "descartadas"
        resultado[categoria].append(registro)

    return resultado


def mostrar_resultados(resultados: dict[str, list[dict[str, Any]]]) -> None:
    """Imprime las ofertas relevantes y descartadas con puntuaciones y motivos."""
    for categoria in ("relevantes", "descartadas"):
        registros = resultados[categoria]
        print(f"{categoria.capitalize()}: {len(registros)}")
        for registro in registros:
            oferta = registro["oferta"]
            titulo = oferta.get("title", "(sin título)")
            empresa = oferta.get("company", "(sin empresa)")
            motivos = "; ".join(registro["motivos"])
            print(f"- {titulo} | {empresa} | {registro['puntuacion']} puntos | {motivos}")
