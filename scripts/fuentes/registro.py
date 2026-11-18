"""Registro estático y validación de fuentes disponibles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from scripts.fuentes.contratos import AdaptadorFuente


MAX_FUENTES = 5


class ErrorRegistroFuentes(ValueError):
    """Indica una definición o selección de fuentes no válida."""


@dataclass(frozen=True)
class DefinicionFuente:
    """Metadatos de una fuente sin ejecutarla ni crear su adaptador."""

    fuente_id: str
    nombre: str
    crear_adaptador: Callable[[], AdaptadorFuente]
    descripcion: str = ""
    requiere_confirmacion: bool = False
    puede_tener_coste: bool = False


class RegistroFuentes:
    """Mantiene fuentes implementadas y valida selecciones antes de ejecutarlas."""

    def __init__(self, fuentes: Iterable[DefinicionFuente]) -> None:
        definiciones = tuple(fuentes)
        if len(definiciones) > MAX_FUENTES:
            raise ErrorRegistroFuentes(
                f"El registro admite como máximo {MAX_FUENTES} fuentes."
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
            for fuente in definiciones
        ):
            raise ErrorRegistroFuentes("Cada fuente requiere nombre y fábrica de adaptador.")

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
        if len(ids) > MAX_FUENTES:
            raise ErrorRegistroFuentes(
                f"Puedes seleccionar como máximo {MAX_FUENTES} fuentes."
            )
        if any(not isinstance(fuente_id, str) or not fuente_id for fuente_id in ids):
            raise ErrorRegistroFuentes("Cada selección de fuente debe ser un ID de texto no vacío.")
        if len(set(ids)) != len(ids):
            raise ErrorRegistroFuentes("La selección contiene fuentes duplicadas.")
        return tuple(self.obtener(fuente_id) for fuente_id in ids)


def _crear_registro_predeterminado() -> RegistroFuentes:
    # Las fábricas cargan módulos y crean adaptadores solo cuando una fuente
    # seleccionada va a ejecutarse; registrar InfoJobs no crea un cliente.
    def crear_adaptador_json() -> AdaptadorFuente:
        from scripts.fuentes.entrada_json import AdaptadorEntradaJson

        return AdaptadorEntradaJson()

    def crear_adaptador_infojobs() -> AdaptadorFuente:
        from scripts.fuentes.adaptador_infojobs import AdaptadorInfoJobs

        return AdaptadorInfoJobs()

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
            ),
        )
    )


REGISTRO_FUENTES = _crear_registro_predeterminado()
