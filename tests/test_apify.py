"""Pruebas seguras para la configuración y creación local del cliente Apify."""

import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from apify_client.errors import ApifyApiError

from scripts.fuentes import apify
from scripts.fuentes.apify import (
    ACTOR_ID,
    ApifyConfigurationError,
    ApifyConnectionError,
    comprobar_conexion_apify,
    crear_cliente_apify,
)
from scripts.comprobar_apify import main as main_comprobar_apify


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


class ComprobarConexionApifyTests(unittest.TestCase):
    """Comprueba el acceso de lectura con clientes y respuestas simulados."""

    def setUp(self) -> None:
        self.cliente = Mock()
        self.actor = self.cliente.actor.return_value
        self.actor.get.return_value = {"id": "actor-id", "name": "InfoJobs Scraper"}

    def test_conexion_correcta_devuelve_id_y_nombre(self) -> None:
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            resultado = comprobar_conexion_apify()

        self.cliente.actor.assert_called_once_with(ACTOR_ID)
        self.actor.get.assert_called_once_with()
        self.assertEqual(resultado, {"id": "actor-id", "name": "InfoJobs Scraper"})

    def test_actor_no_encontrado(self) -> None:
        self.actor.get.side_effect = self._error_api(404)
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyConnectionError, "No se encontró el Actor"):
                comprobar_conexion_apify()

    def test_permisos_insuficientes(self) -> None:
        self.actor.get.side_effect = self._error_api(403)
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyConnectionError, "Permisos insuficientes"):
                comprobar_conexion_apify()

    def test_error_de_autenticacion(self) -> None:
        self.actor.get.side_effect = self._error_api(401)
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyConnectionError, "Autenticación.*401"):
                comprobar_conexion_apify()

    def test_consulta_no_ejecuta_el_actor(self) -> None:
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            comprobar_conexion_apify()

        self.cliente.run.assert_not_called()
        self.actor.start.assert_not_called()
        self.actor.call.assert_not_called()

    def test_comando_muestra_solo_estado_y_nombre(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.comprobar_apify.comprobar_conexion_apify", return_value={
                "id": "actor-id",
                "name": "InfoJobs Scraper",
            }),
            redirect_stdout(salida),
            redirect_stderr(errores),
        ):
            codigo = main_comprobar_apify()

        self.assertEqual(codigo, 0)
        self.assertEqual(salida.getvalue(), "Conexión con Apify correcta. Actor: InfoJobs Scraper\n")
        self.assertEqual(errores.getvalue(), "")

    @staticmethod
    def _error_api(status_code: int) -> ApifyApiError:
        """Construye un error de API simulado cuyo detalle no debe propagarse."""
        class RespuestaFicticia:
            text = '{"error":"detalle privado"}'

            def __init__(self, codigo: int) -> None:
                self.status_code = codigo

            def json(self) -> dict[str, object]:
                return {"error": {"message": "detalle privado"}}

        return ApifyApiError(RespuestaFicticia(status_code), 1)

if __name__ == "__main__":
    unittest.main()
