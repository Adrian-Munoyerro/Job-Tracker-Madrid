"""Pruebas de credenciales con almacén del sistema completamente simulado."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import credenciales_apify as credenciales


class FakeNativeKeyring:
    def __init__(self):
        self.values = {}
        backend_type = type(
            "WinVaultKeyring", (), {"__module__": "keyring.backends.Windows", "priority": 5}
        )
        self.backend = backend_type()

    def get_keyring(self):
        return self.backend

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[(service, username)] = password

    def delete_password(self, service, username):
        del self.values[(service, username)]


class CredencialesApifyTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeNativeKeyring()
        self.env_patch = patch.dict(os.environ, {}, clear=False)
        self.env_patch.start()
        os.environ.pop("APIFY_TOKEN", None)
        self.keyring = patch.object(
            credenciales, "_cargar_keyring", return_value=self.backend
        )
        self.keyring.start()
        self.dotenv = patch.object(credenciales, "_leer_dotenv", return_value=None)
        self.dotenv.start()
        self.platform = patch.object(credenciales.sys, "platform", "win32")
        self.platform.start()
        self.addCleanup(self.env_patch.stop)
        self.addCleanup(self.keyring.stop)
        self.addCleanup(self.dotenv.stop)
        self.addCleanup(self.platform.stop)

    def test_guardar_recuperar_sustituir_y_eliminar(self):
        credenciales.guardar_token_apify("  token-ficticio-uno  ")
        self.assertEqual(credenciales.obtener_token_apify(), "token-ficticio-uno")
        credenciales.guardar_token_apify("token-ficticio-dos")
        self.assertEqual(credenciales.obtener_token_apify(), "token-ficticio-dos")
        credenciales.eliminar_token_apify()
        with self.assertRaises(credenciales.CredencialesApifyError):
            credenciales.obtener_token_apify()

    def test_guardar_no_devuelve_el_token_y_estado_no_lo_contiene(self):
        token = "token-ficticio-no-visible"
        resultado = credenciales.guardar_token_apify(token)
        estado = credenciales.obtener_estado_credencial_apify()
        self.assertIsNone(resultado)
        self.assertTrue(estado.configurada)
        self.assertEqual(estado.origen, "keyring")
        self.assertNotIn(token, repr(estado))
        self.assertNotIn(token, str(estado))

    def test_no_guarda_si_el_backend_no_es_nativo_seguro(self):
        self.backend.backend = SimpleNamespace()
        with self.assertRaisesRegex(credenciales.CredencialesApifyError, "No se guardó"):
            credenciales.guardar_token_apify("token-ficticio")
        self.assertEqual(self.backend.values, {})

    def test_reconoce_backends_nativos_de_los_tres_sistemas(self):
        casos = (
            ("win32", "keyring.backends.Windows", "WinVaultKeyring"),
            ("darwin", "keyring.backends.macOS", "Keyring"),
            ("linux", "keyring.backends.SecretService", "Keyring"),
            ("linux", "keyring.backends.libsecret", "Keyring"),
            ("linux", "keyring.backends.kwallet", "DBusKeyring"),
        )
        for plataforma, modulo, nombre in casos:
            with self.subTest(plataforma=plataforma, modulo=modulo):
                backend_type = type(nombre, (), {"__module__": modulo, "priority": 5})
                with patch.object(credenciales.sys, "platform", plataforma):
                    self.assertTrue(credenciales._es_backend_nativo(backend_type()))

    def test_precedencia_variable_entorno_sobre_keyring_y_dotenv(self):
        self.backend.set_password(
            credenciales._SERVICE_NAME, credenciales._USERNAME, "keyring-ficticio"
        )
        with patch.dict(os.environ, {"APIFY_TOKEN": " entorno-ficticio "}):
            with patch.object(credenciales, "_leer_dotenv", return_value="dotenv-ficticio"):
                self.assertEqual(credenciales.obtener_token_apify(), "entorno-ficticio")

    def test_precedencia_keyring_sobre_dotenv(self):
        self.backend.set_password(
            credenciales._SERVICE_NAME, credenciales._USERNAME, "keyring-ficticio"
        )
        with patch.object(credenciales, "_leer_dotenv", return_value="dotenv-ficticio"):
            self.assertEqual(credenciales.obtener_token_apify(), "keyring-ficticio")

    def test_guardar_desde_fuentes_sustituye_dotenv_y_eliminar_recupera_fallback(self):
        with patch.object(credenciales, "_leer_dotenv", return_value="dotenv-antiguo-ficticio"):
            self.assertEqual(credenciales.obtener_token_apify(), "dotenv-antiguo-ficticio")

            credenciales.guardar_token_apify("token-keyring-nuevo-ficticio")
            self.assertEqual(credenciales.obtener_token_apify(), "token-keyring-nuevo-ficticio")

            credenciales.eliminar_token_apify()
            self.assertEqual(credenciales.obtener_token_apify(), "dotenv-antiguo-ficticio")

    def test_dotenv_heredado_sigue_funcionando(self):
        with patch.object(credenciales, "_leer_dotenv", return_value="dotenv-ficticio"):
            self.assertEqual(credenciales.obtener_token_apify(), "dotenv-ficticio")

    def test_variable_entorno_funciona_si_keyring_no_esta_disponible(self):
        with (
            patch.object(credenciales, "_obtener_keyring_seguro", side_effect=credenciales.CredencialesApifyError("sin almacén")),
            patch.dict(os.environ, {"APIFY_TOKEN": "entorno-ficticio"}),
        ):
            self.assertEqual(credenciales.obtener_token_apify(), "entorno-ficticio")

    def test_no_hace_fallback_de_guardado_en_texto_plano(self):
        with patch.object(
            credenciales, "_obtener_keyring_seguro",
            side_effect=credenciales.CredencialesApifyError("sin almacén"),
        ):
            with self.assertRaises(credenciales.CredencialesApifyError):
                credenciales.guardar_token_apify("token-ficticio")

    def test_error_de_almacen_no_incluye_el_token(self):
        token = "token-ficticio-confidencial"
        with patch.object(
            credenciales, "_obtener_keyring_seguro",
            side_effect=RuntimeError(token),
        ):
            with self.assertRaises(credenciales.CredencialesApifyError) as contexto:
                credenciales.guardar_token_apify(token)
        self.assertNotIn(token, str(contexto.exception))

    def test_rechaza_token_vacio(self):
        with self.assertRaises(credenciales.CredencialesApifyError):
            credenciales.guardar_token_apify("  ")

    def test_ruta_dotenv_es_raiz_del_proyecto_sin_revelar_valores(self):
        self.dotenv.stop()
        with patch.object(credenciales, "dotenv_values", return_value={"APIFY_TOKEN": "dotenv-ficticio"}) as leer:
            self.assertEqual(credenciales._leer_dotenv(), "dotenv-ficticio")
        leer.assert_called_once_with(credenciales._ENV_PATH)
        self.assertEqual(credenciales._ENV_PATH.name, ".env")
        self.assertEqual(credenciales._ENV_PATH.parent.name, "Job-Tracker-Madrid")


if __name__ == "__main__":
    unittest.main()
