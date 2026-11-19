"""Registro estático y validación de fuentes disponibles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from scripts.fuentes.contratos import AdaptadorFuente


MAX_CONECTORES_EXTERNOS = 5
# Compatibilidad para código que importaba el nombre anterior.
MAX_FUENTES = MAX_CONECTORES_EXTERNOS


class ErrorRegistroFuentes(ValueError):
    """Indica una definición o selección de fuentes no válida."""


@dataclass(frozen=True)
class DefinicionFuente:
    """Metadatos de una fuente sin ejecutarla ni crear su adaptador.

    ``es_externa`` distingue conectores de empleo externos de entradas locales
    como JSON para aplicar el cupo de fuentes sin limitar la importación local.
    """

    fuente_id: str
    nombre: str
    crear_adaptador: Callable[[], AdaptadorFuente]
    descripcion: str = ""
    requiere_confirmacion: bool = False
    puede_tener_coste: bool = False
    es_externa: bool = False


class RegistroFuentes:
    """Mantiene fuentes implementadas y valida selecciones antes de ejecutarlas."""

    def __init__(self, fuentes: Iterable[DefinicionFuente]) -> None:
        definiciones = tuple(fuentes)
        conectores_externos = sum(fuente.es_externa for fuente in definiciones)
        if conectores_externos > MAX_CONECTORES_EXTERNOS:
            raise ErrorRegistroFuentes(
                f"El registro admite como máximo {MAX_CONECTORES_EXTERNOS} conectores externos."
            )

        ids = [fuente.fuente_id for fuente in definiciones]
        if any(
            not isinstance(fuente_id, str)
            or not fuente_id
            or fuente_id.strip() != fuente_id
            for fuente_id in ids
        ):
            raise ErrorRegistroFuentes("Cada fuente debe tener un ID no vacío y estable.")
        if len(set(ids)) != len(ids):
            raise ErrorRegistroFuentes("Los IDs de las fuentes deben ser únicos.")
        if any(
            not isinstance(fuente.nombre, str)
            or not fuente.nombre.strip()
            or not callable(fuente.crear_adaptador)
            or not isinstance(fuente.es_externa, bool)
            for fuente in definiciones
        ):
            raise ErrorRegistroFuentes(
                "Cada fuente requiere nombre, fábrica de adaptador y tipo externo válido."
            )

        self._fuentes = {fuente.fuente_id: fuente for fuente in definiciones}

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(self._fuentes)

    def obtener(self, fuente_id: str) -> DefinicionFuente:
        try:
            return self._fuentes[fuente_id]
        except KeyError as error:
            raise ErrorRegistroFuentes(f"Fuente desconocida: {fuente_id}.") from error

    def validar_seleccion(self, seleccion: Iterable[str]) -> tuple[DefinicionFuente, ...]:
        ids = tuple(seleccion)
        if not ids:
            raise ErrorRegistroFuentes("Selecciona al menos una fuente.")
        if any(not isinstance(fuente_id, str) or not fuente_id for fuente_id in ids):
            raise ErrorRegistroFuentes("Cada selección de fuente debe ser un ID de texto no vacío.")
        if len(set(ids)) != len(ids):
            raise ErrorRegistroFuentes("La selección contiene fuentes duplicadas.")
        definiciones = tuple(self.obtener(fuente_id) for fuente_id in ids)
        if sum(fuente.es_externa for fuente in definiciones) > MAX_CONECTORES_EXTERNOS:
            raise ErrorRegistroFuentes(
                f"Puedes seleccionar como máximo {MAX_CONECTORES_EXTERNOS} conectores externos."
            )
        return definiciones


def _crear_registro_predeterminado() -> RegistroFuentes:
    # Las fábricas crean adaptadores solo cuando una fuente seleccionada va a
    # ejecutarse; registrar un Actor no crea clientes ni inicia servicios.
    def crear_adaptador_json() -> AdaptadorFuente:
        from scripts.fuentes.entrada_json import AdaptadorEntradaJson

        return AdaptadorEntradaJson()

    def crear_adaptador_infojobs() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_infojobs import AdaptadorInfoJobs

        return AdaptadorInfoJobs()

    def crear_adaptador_tecnoempleo() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_tecnoempleo import AdaptadorTecnoempleo

        return AdaptadorTecnoempleo()

    def crear_adaptador_linkedin() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn

        return AdaptadorLinkedIn()

    def crear_adaptador_indeed() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_indeed import AdaptadorIndeed

        return AdaptadorIndeed()

    def crear_adaptador_spain_jobs() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_spain_jobs import AdaptadorSpainJobs

        return AdaptadorSpainJobs()

    return RegistroFuentes(
        (
            DefinicionFuente(
                fuente_id="json",
                nombre="JSON local",
                crear_adaptador=crear_adaptador_json,
                descripcion="Importa ofertas desde un archivo JSON local.",
            ),
            DefinicionFuente(
                fuente_id="infojobs",
                nombre="InfoJobs mediante Apify",
                crear_adaptador=crear_adaptador_infojobs,
                descripcion="Busca ofertas en InfoJobs mediante un Actor de Apify; el servicio externo puede generar costes.",
                requiere_confirmacion=True,
                puede_tener_coste=True,
                es_externa=True,
            ),
            DefinicionFuente(
                fuente_id="tecnoempleo",
                nombre="Tecnoempleo mediante Apify",
                crear_adaptador=crear_adaptador_tecnoempleo,
                descripcion="Busca ofertas en Tecnoempleo mediante un Actor de Apify; requiere confirmación y puede generar costes.",
                requiere_confirmacion=True,
                puede_tener_coste=True,
                es_externa=True,
            ),
            DefinicionFuente(
                fuente_id="linkedin",
                nombre="LinkedIn mediante Apify",
                crear_adaptador=crear_adaptador_linkedin,
                descripcion="Busca ofertas en LinkedIn mediante un Actor de Apify; requiere confirmación y puede generar costes.",
                requiere_confirmacion=True,
                puede_tener_coste=True,
                es_externa=True,
            ),
            DefinicionFuente(
                fuente_id="indeed",
                nombre="Indeed mediante Apify",
                crear_adaptador=crear_adaptador_indeed,
                descripcion="Busca ofertas en Indeed mediante el Actor de Apify; requiere confirmación y puede generar costes.",
                requiere_confirmacion=True,
                puede_tener_coste=True,
                es_externa=True,
            ),
            DefinicionFuente(
                fuente_id="spain_jobs",
                nombre="Spain Jobs Scraper mediante Apify",
                crear_adaptador=crear_adaptador_spain_jobs,
                descripcion="Busca en Infoempleo, Empléate, Trabajos.com y Ticjob con un Actor de Apify; requiere confirmación y puede generar costes.",
                requiere_confirmacion=True,
                puede_tener_coste=True,
                es_externa=True,
            ),
        )
    )


REGISTRO_FUENTES = _crear_registro_predeterminado()
