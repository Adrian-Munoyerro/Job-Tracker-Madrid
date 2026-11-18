"""Adaptador de entrada JSON basado en el importador existente."""

from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente, Oferta
from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas


class AdaptadorEntradaJson:
    """Carga y valida ofertas locales sin añadir lógica de importación duplicada."""

    def ejecutar(self, contexto: ContextoFuente) -> list[Oferta]:
        if contexto.ruta_ofertas is None:
            raise ErrorAdaptadorFuente("No se indicó una ruta de entrada JSON.")

        try:
            return cargar_ofertas(contexto.ruta_ofertas)
        except FileNotFoundError as error:
            raise ErrorAdaptadorFuente(
                "No se encontró el archivo JSON de entrada."
            ) from error
        except ErrorDatosOfertas as error:
            raise ErrorAdaptadorFuente(
                f"El archivo JSON no contiene ofertas válidas: {error}"
            ) from error
        except OSError as error:
            raise ErrorAdaptadorFuente("No se pudo leer el archivo JSON de entrada.") from error
