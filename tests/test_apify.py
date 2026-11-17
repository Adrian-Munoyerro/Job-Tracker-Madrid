"""Pruebas seguras para la configuración y creación local del cliente Apify."""

import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fuentes import apify
from scripts.fuentes.apify import (
    ACTOR_ID,
    ApifyConfigurationError,
    crear_cliente_apify,
)


class CrearClienteApifyTests(unittest.TestCase):
    """Comprueba la configuración sin usar credenciales reales ni red."""

    def test_constante_actor(self) -> None:
        self.assertEqual(ACTOR_ID, "igolaizola/infojobs-scraper")

    def test_token_ausente(self) -> None:
        with (
            patch.object(apify, "load_dotenv"),
            patch.object(apify.os, "getenv", return_value=None),
        ):
            with self.assertRaisesRegex(ApifyConfigurationError, "APIFY_TOKEN"):
                crear_cliente_apify()

    def test_token_vacio(self) -> None:
        with (
            patch.object(apify, "load_dotenv"),
            patch.object(apify.os, "getenv", return_value=""),
        ):
            with self.assertRaises(ApifyConfigurationError):
                crear_cliente_apify()

    def test_token_compuesto_por_espacios(self) -> None:
        with (
            patch.object(apify, "load_dotenv"),
            patch.object(apify.os, "getenv", return_value="   "),
        ):
            with self.assertRaises(ApifyConfigurationError):
                crear_cliente_apify()

    def test_crea_cliente_con_token_ficticio(self) -> None:
        token_de_prueba = "test-token-not-a-credential"
        with (
            patch.object(apify, "load_dotenv"),
            patch.object(apify.os, "getenv", return_value=token_de_prueba),
            patch.object(apify, "ApifyClient") as cliente_mock,
        ):
            cliente = crear_cliente_apify()

        cliente_mock.assert_called_once_with(token=token_de_prueba)
        self.assertIs(cliente, cliente_mock.return_value)

    def test_token_con_espacios_exteriores_se_normaliza(self) -> None:
        token_de_prueba = "  test-token-not-a-credential  "
        with (
            patch.object(apify, "load_dotenv"),
            patch.object(apify.os, "getenv", return_value=token_de_prueba),
            patch.object(apify, "ApifyClient") as cliente_mock,
        ):
            crear_cliente_apify()

        cliente_mock.assert_called_once_with(token="test-token-not-a-credential")

    def test_carga_dotenv_desde_la_raiz_del_proyecto(self) -> None:
        with (
            patch.object(apify, "load_dotenv") as cargar_env,
            patch.object(apify.os, "getenv", return_value="token-de-prueba"),
            patch.object(apify, "ApifyClient"),
        ):
            crear_cliente_apify()

        cargar_env.assert_called_once_with(
            dotenv_path=Path(__file__).resolve().parents[1] / ".env"
        )

if __name__ == "__main__":
    unittest.main()
