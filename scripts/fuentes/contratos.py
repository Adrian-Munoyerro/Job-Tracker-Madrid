"""Contratos compartidos por los adaptadores de fuentes de ofertas."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol


Oferta = dict[str, Any]
NotificarEjecucion = Callable[[str, Mapping[str, Any]], None]


class ErrorAdaptadorFuente(RuntimeError):
    """Error controlado cuyo mensaje puede mostrarse al usuario."""


@dataclass(frozen=True)
class ContextoFuente:
    """Opciones compartidas para una ejecución de fuente."""

    ruta_ofertas: Path | None = None
    confirm_run: bool = False
    notificar_ejecucion: NotificarEjecucion | None = None


class AdaptadorFuente(Protocol):
    """Interfaz mínima que debe implementar cada fuente."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        """Obtiene ofertas en el formato común del pipeline."""


@dataclass
class ResultadoFuente:
    """Resultado aislado de una fuente individual."""

    fuente_id: str
    nombre: str
    estado: str
    ofertas: list[Oferta] = field(default_factory=list)
    duracion_segundos: float = 0.0
    error: str | None = None

    @property
    def cantidad(self) -> int:
        return len(self.ofertas)


@dataclass
class ResultadoOrquestacion:
    """Ofertas agregadas y resultados individuales de las fuentes ejecutadas."""

    ofertas: list[Oferta]
    fuentes: list[ResultadoFuente]

    @property
    def tiene_errores(self) -> bool:
        return any(resultado.estado == "error" for resultado in self.fuentes)

    @property
    def fuentes_exitosas(self) -> int:
        return sum(resultado.estado == "exito" for resultado in self.fuentes)
