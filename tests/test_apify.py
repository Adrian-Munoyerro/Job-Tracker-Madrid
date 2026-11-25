"""Pruebas seguras para la configuración y creación local del cliente Apify."""

import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch

from apify_client.errors import ApifyApiError
from apify_client._models import ActorResource

from scripts.fuentes import apify
from scripts.fuentes.apify import (
    ACTOR_ID,
    ACTOR_STORE_ID,
    TECNOEMPLEO_ACTOR_ID,
    TECNOEMPLEO_ACTOR_STORE_ID,
    LINKEDIN_ACTOR_ID,
    LINKEDIN_ACTOR_STORE_ID,
    INDEED_ACTOR_ID,
    INDEED_ACTOR_STORE_ID,
    SPAIN_JOBS_ACTOR_ID,
    SPAIN_JOBS_ACTOR_STORE_ID,
    SPAIN_JOBS_MAX_TOTAL_CHARGE_USD,
    ApifyConfigurationError,
    ApifyConnectionError,
    ApifyRunError,
    comprobar_conexion_apify,
    crear_cliente_apify,
    ejecutar_actor_infojobs,
    ejecutar_actor_tecnoempleo,
    ejecutar_actor_linkedin,
    ejecutar_actor_indeed,
    ejecutar_actor_spain_jobs,
)
from scripts.comprobar_apify import main as main_comprobar_apify


class CrearClienteApifyTests(unittest.TestCase):
    """Comprueba la configuración sin usar credenciales reales ni red."""

    def test_constante_actor(self) -> None:
        self.assertEqual(ACTOR_ID, "HlGZYxGXm8F3553Ji")
        self.assertEqual(ACTOR_STORE_ID, "igolaizola/infojobs-scraper")
        self.assertEqual(TECNOEMPLEO_ACTOR_ID, "KRyguh0t4MhZMUGTQ")
        self.assertEqual(TECNOEMPLEO_ACTOR_STORE_ID, "blackfalcondata/tecnoempleo-scraper")
        self.assertEqual(LINKEDIN_ACTOR_ID, "hKByXkMQaC5Qt9UMN")
        self.assertEqual(LINKEDIN_ACTOR_STORE_ID, "curious_coder/linkedin-jobs-scraper")
        self.assertEqual(INDEED_ACTOR_ID, "BIeK7ZcYUrdxDgOEQ")
        self.assertEqual(INDEED_ACTOR_STORE_ID, "kaix/indeed-scraper")
        self.assertEqual(SPAIN_JOBS_ACTOR_ID, "pkRL2Qjbb12CMnyBX")
        self.assertEqual(SPAIN_JOBS_ACTOR_STORE_ID, "bibian/spain-jobs-scraper")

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
        self.actor.get.return_value = {
            "id": "HlGZYxGXm8F3553Ji",
            "name": "infojobs-scraper",
            "username": "igolaizola",
            "title": "InfoJobs Scraper",
        }

    def test_conexion_correcta_devuelve_id_y_nombre(self) -> None:
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            resultado = comprobar_conexion_apify()

        self.cliente.actor.assert_called_once_with(ACTOR_ID)
        self.actor.get.assert_called_once_with()
        self.assertEqual(
            resultado,
            {
                "id": "HlGZYxGXm8F3553Ji",
                "name": "infojobs-scraper",
                "username": "igolaizola",
                "title": "InfoJobs Scraper",
            },
        )

    def test_admite_modelo_actor_resource_y_no_compara_el_id_interno(self) -> None:
        self.actor.get.return_value = ActorResource.model_construct(
            id="internal-id-distinto-del-store-id",
            user_id="owner-internal-id",
            username="igolaizola",
            name="infojobs-scraper",
            title="InfoJobs Scraper",
        )

        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            resultado = comprobar_conexion_apify()

        self.assertEqual(resultado["id"], "internal-id-distinto-del-store-id")
        self.assertEqual(resultado["username"], "igolaizola")
        self.assertEqual(resultado["name"], "infojobs-scraper")
        self.assertEqual(resultado["title"], "InfoJobs Scraper")

    def test_actor_diferente_no_supera_validacion_de_identidad_store(self) -> None:
        for campo, valor in (("username", "otra-cuenta"), ("name", "otro-actor")):
            with self.subTest(campo=campo):
                self.actor.get.return_value = {
                    "id": "HlGZYxGXm8F3553Ji",
                    "name": "infojobs-scraper",
                    "username": "igolaizola",
                    "title": "InfoJobs Scraper",
                    campo: valor,
                }
                with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
                    with self.assertRaisesRegex(ApifyConnectionError, "no corresponden"):
                        comprobar_conexion_apify()

    def test_get_none_se_informa_como_actor_no_encontrado(self) -> None:
        self.actor.get.return_value = None
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyConnectionError, "No se encontró el Actor"):
                comprobar_conexion_apify()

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
                "id": "HlGZYxGXm8F3553Ji",
                "name": "infojobs-scraper",
                "username": "igolaizola",
                "title": "InfoJobs Scraper",
            }),
            redirect_stdout(salida),
            redirect_stderr(errores),
        ):
            codigo = main_comprobar_apify()

        self.assertEqual(codigo, 0)
        self.assertEqual(
            salida.getvalue(),
            f"Conexión con Apify correcta. Actor: {ACTOR_STORE_ID} "
            "(InfoJobs Scraper)\n",
        )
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


class EjecutarActorInfoJobsTests(unittest.TestCase):
    """Prueba el contrato de ejecución y lectura sin contactar con Apify."""

    def setUp(self) -> None:
        self.cliente = Mock()
        self.actor = self.cliente.actor.return_value
        self.dataset = self.cliente.dataset.return_value
        self.registros = [{"id": str(indice)} for indice in range(5)]
        self.dataset.iterate_items.return_value = iter(self.registros)
        self.actor.call.return_value = {
            "id": "run-123",
            "status": "SUCCEEDED",
            "default_dataset_id": "dataset-456",
        }

    def test_ejecuta_con_limites_y_recupera_dataset(self) -> None:
        entrada = {"query": "administrador de sistemas junior", "maxItems": 5}
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            resultado = ejecutar_actor_infojobs(entrada, max_items=5)

        self.cliente.actor.assert_called_once_with(ACTOR_ID)
        self.actor.call.assert_called_once_with(
            run_input=entrada,
            max_items=5,
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        self.cliente.dataset.assert_called_once_with("dataset-456")
        self.dataset.iterate_items.assert_called_once_with(limit=5)
        self.assertEqual(
            resultado,
            {
                "run_id": "run-123",
                "dataset_id": "dataset-456",
                "status": "SUCCEEDED",
                "records": self.registros,
            },
        )

    def test_no_hay_ejecucion_devuelta(self) -> None:
        self.actor.call.return_value = None
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "no devolvió información"):
                ejecutar_actor_infojobs({}, max_items=5)
        self.cliente.dataset.assert_not_called()

    def test_estado_final_fallido_no_recupera_dataset(self) -> None:
        self.actor.call.return_value["status"] = "FAILED"
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "estado FAILED"):
                ejecutar_actor_infojobs({}, max_items=5)
        self.cliente.dataset.assert_not_called()

    def test_ejecucion_sin_dataset_no_intenta_recuperar_resultados(self) -> None:
        self.actor.call.return_value["default_dataset_id"] = None
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "sin un dataset"):
                ejecutar_actor_infojobs({}, max_items=5)
        self.cliente.dataset.assert_not_called()

    def test_fallo_api_se_resume_sin_exponer_respuesta(self) -> None:
        self.actor.call.side_effect = ComprobarConexionApifyTests._error_api(403)
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "Permisos insuficientes") as error:
                ejecutar_actor_infojobs({}, max_items=5)
        self.assertNotIn("detalle privado", str(error.exception))
        self.assertIn("fase=actor_call", str(error.exception))
        self.assertIn("tipo=ForbiddenError", str(error.exception))
        self.assertIn("http=403", str(error.exception))

    def test_error_de_conexion_incluye_tipo_sin_mensaje_privado(self) -> None:
        self.actor.call.side_effect = RuntimeError("token=secreto; respuesta privada")
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaises(ApifyRunError) as error:
                ejecutar_actor_infojobs({}, max_items=5)
        self.assertIn("fase=actor_call", str(error.exception))
        self.assertIn("tipo=RuntimeError", str(error.exception))
        self.assertNotIn("secreto", str(error.exception))
        self.assertNotIn("respuesta privada", str(error.exception))

    def test_error_al_crear_cliente_tiene_fase_y_no_expone_el_mensaje(self) -> None:
        with patch.object(
            apify,
            "crear_cliente_apify",
            side_effect=ApifyConfigurationError("APIFY_TOKEN=secreto"),
        ):
            with self.assertRaises(ApifyRunError) as error:
                ejecutar_actor_infojobs({}, max_items=1)
        self.assertIn("fase=client_creation", str(error.exception))
        self.assertIn("tipo=ApifyConfigurationError", str(error.exception))
        self.assertNotIn("secreto", str(error.exception))

    def test_validacion_de_input_se_diagnostica_antes_de_crear_cliente(self) -> None:
        with patch.object(apify, "crear_cliente_apify") as crear:
            with self.assertRaises(ValueError) as error:
                ejecutar_actor_linkedin({"limit": 2}, max_items=1)
        self.assertEqual(error.exception.diagnostico.fase, "input_validation")
        crear.assert_not_called()

    def test_max_items_debe_ser_positivo(self) -> None:
        with self.assertRaisesRegex(ValueError, "entero positivo"):
            ejecutar_actor_infojobs({}, max_items=0)


class EjecutarActorTecnoempleoTests(unittest.TestCase):
    """Prueba el límite y el aislamiento del Actor Tecnoempleo mediante mocks."""

    def setUp(self) -> None:
        self.cliente = Mock()
        self.actor = self.cliente.actor.return_value
        self.dataset = self.cliente.dataset.return_value
        self.registros = [{"jobId": f"demo-{indice}"} for indice in range(10)]
        self.dataset.iterate_items.return_value = iter(self.registros)
        self.actor.call.return_value = {
            "id": "run-tecno-10", "status": "SUCCEEDED",
            "default_dataset_id": "dataset-tecno-10",
        }
        self.run_input = {
            "query": "soporte IT administrador de sistemas Windows Microsoft 365 Active Directory redes",
            "province": "Madrid", "professionalSkill": "Soporte Técnico",
            "maxResults": 10, "includeDetails": True, "descriptionMaxLength": 3000,
        }

    def test_ejecuta_solo_tecnoempleo_y_recupera_hasta_diez_registros(self) -> None:
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            resultado = ejecutar_actor_tecnoempleo(self.run_input, max_items=10)

        self.cliente.actor.assert_called_once_with(TECNOEMPLEO_ACTOR_ID)
        self.assertEqual(TECNOEMPLEO_ACTOR_ID, "KRyguh0t4MhZMUGTQ")
        self.assertNotEqual(TECNOEMPLEO_ACTOR_ID, ACTOR_ID)
        self.assertNotEqual(TECNOEMPLEO_ACTOR_ID, ACTOR_STORE_ID)
        self.actor.call.assert_called_once_with(
            run_input=self.run_input,
            max_items=10,
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        self.cliente.dataset.assert_called_once_with("dataset-tecno-10")
        self.dataset.iterate_items.assert_called_once_with(limit=10)
        self.assertEqual(resultado["run_id"], "run-tecno-10")
        self.assertEqual(resultado["dataset_id"], "dataset-tecno-10")
        self.assertEqual(resultado["records"], self.registros)

    def test_fallo_de_conexion_no_expone_respuesta(self) -> None:
        self.actor.call.side_effect = ConnectionError("detalle de conexión privado")
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "error de conexión") as error:
                ejecutar_actor_tecnoempleo(self.run_input, max_items=10)
        self.assertNotIn("privado", str(error.exception))
        self.cliente.dataset.assert_not_called()

    def test_error_403_se_sanitiza_y_no_recupera_dataset(self) -> None:
        self.actor.call.side_effect = ComprobarConexionApifyTests._error_api(403)
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "Permisos insuficientes") as error:
                ejecutar_actor_tecnoempleo(self.run_input, max_items=10)
        self.assertNotIn("detalle privado", str(error.exception))
        self.cliente.dataset.assert_not_called()

    def test_estado_fallido_no_consulta_dataset(self) -> None:
        self.actor.call.return_value["status"] = "FAILED"
        with patch.object(apify, "crear_cliente_apify", return_value=self.cliente):
            with self.assertRaisesRegex(ApifyRunError, "estado FAILED"):
                ejecutar_actor_tecnoempleo(self.run_input, max_items=10)
        self.cliente.dataset.assert_not_called()

    def test_lote_mayor_que_el_limite_o_inconsistente_se_rechaza_antes_de_crear_cliente(self) -> None:
        with patch.object(apify, "crear_cliente_apify") as crear:
            with self.assertRaisesRegex(ValueError, "entre 1 y 10"):
                ejecutar_actor_tecnoempleo(self.run_input, max_items=11)
            with self.assertRaisesRegex(ValueError, "coincidir"):
                ejecutar_actor_tecnoempleo(self.run_input, max_items=5)
            with self.assertRaisesRegex(ValueError, "diccionario"):
                ejecutar_actor_tecnoempleo(None, max_items=10)  # type: ignore[arg-type]
        crear.assert_not_called()


class EjecutarActorLinkedInTests(unittest.TestCase):
    def test_ejecuta_solo_linkedin_con_limites_y_recupera_dataset(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "linkedin-run", "status": "SUCCEEDED", "default_dataset_id": "linkedin-dataset"
        }
        cliente.dataset.return_value.iterate_items.return_value = iter([{"id": "job-1"}])
        entrada = {
            "keywords": "helpdesk", "location": "Madrid", "datePosted": "pastWeek",
            "limitPerSource": 1, "autoConvertToAiSearch": True,
        }
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            resultado = ejecutar_actor_linkedin(entrada, max_items=1)
        cliente.actor.assert_called_once_with(LINKEDIN_ACTOR_ID)
        self.assertEqual(LINKEDIN_ACTOR_ID, "hKByXkMQaC5Qt9UMN")
        cliente.actor.return_value.call.assert_called_once_with(
            run_input=entrada,
            max_items=1,
            max_total_charge_usd=Decimal("0.003"),
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        input_transmitido = cliente.actor.return_value.call.call_args.kwargs["run_input"]
        self.assertIs(input_transmitido, entrada)
        self.assertEqual(input_transmitido["keywords"], "helpdesk")
        cliente.dataset.assert_called_once_with("linkedin-dataset")
        cliente.dataset.return_value.iterate_items.assert_called_once_with(limit=1)
        self.assertEqual(resultado["records"], [{"id": "job-1"}])

    def test_limite_monetario_invalido_se_rechaza_antes_de_crear_cliente(self) -> None:
        for importe in (True, 0.003, Decimal("NaN"), Decimal("Infinity"), Decimal("0"), Decimal("-0.001")):
            with self.subTest(importe=importe), patch.object(apify, "crear_cliente_apify") as crear:
                with self.assertRaisesRegex(ValueError, "Decimal positivo y finito"):
                    apify._ejecutar_actor(
                        LINKEDIN_ACTOR_ID,
                        {"limitPerSource": 1},
                        1,
                        max_total_charge_usd=importe,  # type: ignore[arg-type]
                    )
                crear.assert_not_called()

    def test_limite_incorrecto_se_rechaza_sin_cliente(self) -> None:
        with patch.object(apify, "crear_cliente_apify") as crear:
            with self.assertRaisesRegex(ValueError, "entre 1 y 10"):
                ejecutar_actor_linkedin({"limitPerSource": 11}, max_items=11)
            for max_items, actor_limit in ((5, 4), (1, 0), (1, -1), (True, 1), (1, True)):
                with self.subTest(max_items=max_items, actor_limit=actor_limit), self.assertRaises(ValueError):
                    ejecutar_actor_linkedin({"limitPerSource": actor_limit}, max_items=max_items)
        crear.assert_not_called()

    def test_estado_fallido_no_lee_dataset(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "linkedin-run", "status": "FAILED", "default_dataset_id": "dataset"
        }
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            with self.assertRaisesRegex(ApifyRunError, "estado FAILED") as error:
                ejecutar_actor_linkedin({"limitPerSource": 10}, max_items=10)
        self.assertIn("fase=run_status", str(error.exception))
        self.assertIn("tipo=ApifyRunError", str(error.exception))
        self.assertIn("estado=FAILED", str(error.exception))
        cliente.dataset.assert_not_called()

    def test_fallo_al_leer_dataset_conserva_http_y_run_id(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "linkedin-run-123", "status": "SUCCEEDED", "default_dataset_id": "dataset"
        }
        cliente.dataset.return_value.iterate_items.side_effect = (
            ComprobarConexionApifyTests._error_api(503)
        )
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            with self.assertRaises(ApifyRunError) as error:
                ejecutar_actor_linkedin({"limitPerSource": 1}, max_items=1)
        self.assertEqual(error.exception.diagnostico.fase, "dataset_read")
        self.assertEqual(error.exception.diagnostico.codigo_http, 503)
        self.assertEqual(error.exception.diagnostico.estado_actor, "SUCCEEDED")
        self.assertEqual(error.exception.diagnostico.run_id, "linkedin-run-123")
        self.assertNotIn("detalle privado", str(error.exception))

    def test_diagnostico_incluye_type_apify_sin_exponer_mensaje(self) -> None:
        class RespuestaFicticia:
            status_code = 400
            text = '{"error":{"type":"invalid-input","message":"token=secreto"}}'

            def json(self) -> dict[str, object]:
                return {"error": {"type": "invalid-input", "message": "token=secreto"}}

        error_api = ApifyApiError(RespuestaFicticia(), 1, method="POST")
        cliente = Mock()
        cliente.actor.return_value.call.side_effect = error_api
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            with self.assertRaises(ApifyRunError) as error:
                ejecutar_actor_linkedin(
                    {"keywords": "helpdesk", "limitPerSource": 1}, max_items=1
                )
        self.assertEqual(error.exception.diagnostico.tipo_apify, "invalid-input")
        self.assertIn("apify_type=invalid-input", str(error.exception))
        self.assertNotIn("token=secreto", str(error.exception))


class EjecutarActorIndeedTests(unittest.TestCase):
    def test_ejecuta_actor_indeed_y_limita_dataset(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "indeed-run", "status": "SUCCEEDED", "default_dataset_id": "indeed-dataset"
        }
        registros = [{"id": f"demo-{indice}"} for indice in range(10)]
        cliente.dataset.return_value.iterate_items.return_value = iter(registros)
        entrada = {"keyword": 'title:("helpdesk" or "CAU")', "country": "ES", "maxItems": 10}
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            resultado = ejecutar_actor_indeed(entrada, max_items=10)
        cliente.actor.assert_called_once_with(INDEED_ACTOR_ID)
        self.assertEqual(INDEED_ACTOR_ID, "BIeK7ZcYUrdxDgOEQ")
        cliente.actor.return_value.call.assert_called_once_with(
            run_input=entrada,
            max_items=10,
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        cliente.dataset.assert_called_once_with("indeed-dataset")
        cliente.dataset.return_value.iterate_items.assert_called_once_with(limit=10)
        self.assertEqual(resultado["records"], registros)

    def test_rechaza_limite_inconsistente_y_fallo_sin_otro_actor(self) -> None:
        with patch.object(apify, "crear_cliente_apify") as crear:
            with self.assertRaisesRegex(ValueError, "coincidir"):
                ejecutar_actor_indeed({"maxItems": 9}, max_items=10)
            with self.assertRaisesRegex(ValueError, "entre 1 y 10"):
                ejecutar_actor_indeed({"maxItems": 11}, max_items=11)
        crear.assert_not_called()


class EjecutarActorSpainJobsTests(unittest.TestCase):
    def test_ejecuta_actor_con_identificador_api_y_limite_global(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "spain-run", "status": "SUCCEEDED", "default_dataset_id": "spain-dataset"
        }
        registros = [{"source": "portal.example", "sourceId": str(i)} for i in range(10)]
        cliente.dataset.return_value.iterate_items.return_value = iter(registros)
        entrada = {"keywords": "soporte N1", "sources": ["infoempleo", "empleate", "trabajos", "ticjob"], "maxItems": 10}
        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            resultado = ejecutar_actor_spain_jobs(entrada, max_items=10)
        cliente.actor.assert_called_once_with(SPAIN_JOBS_ACTOR_ID)
        self.assertEqual(SPAIN_JOBS_ACTOR_ID, "pkRL2Qjbb12CMnyBX")
        self.assertEqual(SPAIN_JOBS_MAX_TOTAL_CHARGE_USD, Decimal("0.03"))
        cliente.actor.return_value.call.assert_called_once_with(
            run_input=entrada,
            max_items=10,
            max_total_charge_usd=Decimal("0.03"),
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        cliente.dataset.assert_called_once_with("spain-dataset")
        cliente.dataset.return_value.iterate_items.assert_called_once_with(limit=10)
        self.assertEqual(resultado["records"], registros)

    def test_tope_economico_no_altera_limite_de_un_resultado(self) -> None:
        cliente = Mock()
        cliente.actor.return_value.call.return_value = {
            "id": "spain-run-one", "status": "SUCCEEDED", "default_dataset_id": "spain-dataset-one"
        }
        cliente.dataset.return_value.iterate_items.return_value = iter([{"sourceId": "demo-1"}])
        entrada = {"keywords": "soporte N1", "sources": ["infoempleo"], "maxItems": 1}

        with patch.object(apify, "crear_cliente_apify", return_value=cliente):
            ejecutar_actor_spain_jobs(entrada, max_items=1)

        cliente.actor.assert_called_once_with(SPAIN_JOBS_ACTOR_ID)
        cliente.actor.return_value.call.assert_called_once_with(
            run_input=entrada,
            max_items=1,
            max_total_charge_usd=Decimal("0.03"),
            run_timeout=timedelta(minutes=4),
            wait_duration=timedelta(minutes=5),
        )
        cliente.dataset.return_value.iterate_items.assert_called_once_with(limit=1)

    def test_limite_incorrecto_no_crea_cliente(self) -> None:
        with patch.object(apify, "crear_cliente_apify") as crear:
            with self.assertRaisesRegex(ValueError, "global"):
                ejecutar_actor_spain_jobs({"maxItems": 9}, max_items=10)
            with self.assertRaisesRegex(ValueError, "entre 1 y 10"):
                ejecutar_actor_spain_jobs({"maxItems": 11}, max_items=11)
            for input_limit, max_items in (
                (True, 1), (False, 1), (0, 1), (-1, 1), (1, True), (1, False),
                (1, 0), (1, -1),
            ):
                with self.subTest(input_limit=input_limit, max_items=max_items), self.assertRaises(ValueError):
                    ejecutar_actor_spain_jobs({"maxItems": input_limit}, max_items=max_items)
        crear.assert_not_called()

if __name__ == "__main__":
    unittest.main()
