"""Pruebas del extractor seguro de metadatos de errores Apify."""

import unittest
from decimal import Decimal

from apify_client.errors import ApifyApiError

from scripts.fuentes.diagnosticos import (
    diagnosticar_excepcion,
    formatear_diagnostico_fuente,
)


REQUEST_ID = "123e4567-e89b-12d3-a456-426614174000"


class RespuestaApifyFicticia:
    status_code = 400
    text = "CUERPO_HTTP_CONFIDENCIAL"
    headers = {
        "Authorization": "Bearer CABECERA_CONFIDENCIAL",
        "X-Request-ID": "CABECERA_REQUEST_ID_CONFIDENCIAL",
    }

    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def json(self) -> dict[str, object]:
        return self.payload


class DiagnosticoApifyTests(unittest.TestCase):
    def crear_error(self, message: str, data: object) -> ApifyApiError:
        return ApifyApiError(
            RespuestaApifyFicticia({
                "error": {
                    "type": "max-total-charge-usd-below-minimum",
                    "message": message,
                    "data": data,
                }
            }),
            1,
            method="POST",
            url="https://usuario:CREDENCIAL_URL@api.apify.com/v2/actors/id/runs?token=TOKEN_URL_PRIVADO",
        )

    def test_extrae_importes_y_request_id_de_data_sin_filtrar_otros_datos(self) -> None:
        error = self.crear_error("detalle confidencial token=secreto", {
            "minimumMaxTotalChargeUsd": "0.0030",
            "maxTotalChargeUsd": 1e-3,
            "requestId": REQUEST_ID,
            "token": "credencial-privada",
            "amount": 999,
        })

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.minimo_total_usd, "0.003")
        self.assertEqual(diagnostico.tope_total_usd, "0.001")
        self.assertEqual(diagnostico.request_id, REQUEST_ID)
        self.assertIn("minimum_max_total_charge_usd=0.003", salida)
        self.assertIn("received_max_total_charge_usd=0.001", salida)
        self.assertIn(f"request_id={REQUEST_ID}", salida)
        for dato_privado in (
            "detalle confidencial", "secreto", "credencial-privada", "999", "usuario",
            "CREDENCIAL_URL", "api.apify.com", "TOKEN_URL_PRIVADO",
            "CABECERA_CONFIDENCIAL", "CABECERA_REQUEST_ID_CONFIDENCIAL", "CUERPO_HTTP_CONFIDENCIAL",
        ):
            self.assertNotIn(dato_privado, salida)

    def test_extrae_solo_importes_con_etiqueta_explicita_del_mensaje(self) -> None:
        error = self.crear_error(
            f"minimumMaxTotalChargeUsd=0.004 requestedMaxTotalChargeUsd=0.002 requestId={REQUEST_ID}; secreto",
            {},
        )

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.minimo_total_usd, "0.004")
        self.assertEqual(diagnostico.tope_total_usd, "0.002")
        self.assertEqual(diagnostico.request_id, REQUEST_ID)
        self.assertNotIn("secreto", salida)
        self.assertNotIn(error.message or "", salida)

    def test_rechaza_importes_no_numericos_y_request_id_no_uuid(self) -> None:
        error = self.crear_error("minimumMaxTotalChargeUsd=Bearer secret", {
            "minimumMaxTotalChargeUsd": "NaN",
            "maxTotalChargeUsd": True,
            "requestId": "token-privado-no-uuid",
        })

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertIsNone(diagnostico.minimo_total_usd)
        self.assertIsNone(diagnostico.tope_total_usd)
        self.assertIsNone(diagnostico.request_id)
        self.assertNotIn("Bearer", salida)
        self.assertNotIn("token-privado", salida)

    def test_rechaza_no_finitos_negativos_y_booleanos_en_ambos_importes(self) -> None:
        invalidos = (
            float("nan"), float("inf"), float("-inf"),
            Decimal("NaN"), Decimal("Infinity"), -1, -0.01, Decimal("-0.5"),
            True, False,
        )
        for importe in invalidos:
            with self.subTest(importe=repr(importe)):
                error = self.crear_error("mensaje privado", {
                    "minimumMaxTotalChargeUsd": importe,
                    "maxTotalChargeUsd": importe,
                })
                diagnostico = diagnosticar_excepcion(error, "actor_call")
                self.assertIsNone(diagnostico.minimo_total_usd)
                self.assertIsNone(diagnostico.tope_total_usd)

    def test_acepta_enteros_floats_y_decimal_validos(self) -> None:
        casos = (
            (3, "3"),
            (0.00125, "0.00125"),
            (Decimal("2.4500"), "2.45"),
        )
        for importe, esperado in casos:
            with self.subTest(importe=repr(importe)):
                error = self.crear_error("mensaje privado", {
                    "minimumMaxTotalChargeUsd": importe,
                    "maxTotalChargeUsd": importe,
                })
                diagnostico = diagnosticar_excepcion(error, "actor_call")
                self.assertEqual(diagnostico.minimo_total_usd, esperado)
                self.assertEqual(diagnostico.tope_total_usd, esperado)

    def test_ignora_claves_economicas_no_permitidas(self) -> None:
        error = self.crear_error("amount=12", {
            "amount": 12,
            "minimumUsd": 0.1,
            "budget": 99,
            "other": {"charge": 10},
        })

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        self.assertIsNone(diagnostico.minimo_total_usd)
        self.assertIsNone(diagnostico.tope_total_usd)

    def test_recorrido_anidado_y_lista_conserva_el_limite_de_profundidad(self) -> None:
        error = self.crear_error("mensaje privado", {
            "d1": {"d2": {
                "minimumMaxTotalChargeUsd": "0.02",
                "events": [{"requestedMaxTotalChargeUsd": "0.01"}],
                "d3": {"d4": {"d5": {"requestId": REQUEST_ID}}},
            }}}
        )

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        self.assertEqual(diagnostico.minimo_total_usd, "0.02")
        self.assertEqual(diagnostico.tope_total_usd, "0.01")
        self.assertIsNone(diagnostico.request_id)

    def test_data_con_tipo_inesperado_se_ignora_sin_fallar(self) -> None:
        for data in (None, "texto privado", 42, True):
            with self.subTest(tipo=type(data).__name__):
                error = self.crear_error("mensaje privado", data)
                diagnostico = diagnosticar_excepcion(error, "actor_call")
                self.assertIsNone(diagnostico.minimo_total_usd)
                self.assertIsNone(diagnostico.tope_total_usd)
                self.assertIsNone(diagnostico.request_id)

        error_lista_inesperada = self.crear_error(
            "mensaje privado", [None, "texto privado", 42, {"campo_desconocido": []}]
        )
        diagnostico_lista = diagnosticar_excepcion(error_lista_inesperada, "actor_call")
        self.assertIsNone(diagnostico_lista.minimo_total_usd)
        self.assertIsNone(diagnostico_lista.tope_total_usd)
        self.assertIsNone(diagnostico_lista.request_id)

    def test_solo_recorrer_los_primeros_cien_campos_de_cada_diccionario(self) -> None:
        campos_omitidos = {f"campo_{indice}": indice for indice in range(100)}
        campos_omitidos["minimumMaxTotalChargeUsd"] = "0.01"
        error_omitido = self.crear_error("mensaje privado", campos_omitidos)
        self.assertIsNone(diagnosticar_excepcion(error_omitido, "actor_call").minimo_total_usd)

        campos_incluidos = {f"campo_{indice}": indice for indice in range(99)}
        campos_incluidos["minimumMaxTotalChargeUsd"] = "0.01"
        error_incluido = self.crear_error("mensaje privado", campos_incluidos)
        self.assertEqual(
            diagnosticar_excepcion(error_incluido, "actor_call").minimo_total_usd,
            "0.01",
        )

    def test_mensaje_de_respuesta_http_de_fallback_no_se_imprime(self) -> None:
        respuesta = RespuestaApifyFicticia({"error": {"type": "invalid-request"}})
        error = ApifyApiError(respuesta, 1, method="POST")

        salida = formatear_diagnostico_fuente(
            "linkedin", diagnosticar_excepcion(error, "actor_call")
        )
        self.assertNotIn(respuesta.text, salida)
        self.assertNotIn("CUERPO_HTTP_CONFIDENCIAL", salida)

    def test_uuid_con_version_o_variante_invalidas_se_rechazan(self) -> None:
        uuids_invalidos = (
            "123e4567-e89b-02d3-a456-426614174000",
            "123e4567-e89b-12d3-7456-426614174000",
            "not-a-uuid",
        )
        for request_id in uuids_invalidos:
            with self.subTest(request_id=request_id):
                error = self.crear_error("mensaje privado", {"requestId": request_id})
                diagnostico = diagnosticar_excepcion(error, "actor_call")
                self.assertIsNone(diagnostico.request_id)

    def test_no_trata_un_uuid_bajo_una_clave_no_permitida_como_request_id(self) -> None:
        error = self.crear_error("mensaje privado", {"id": REQUEST_ID, "token": REQUEST_ID})
        diagnostico = diagnosticar_excepcion(error, "actor_call")
        self.assertIsNone(diagnostico.request_id)

    def test_extrae_cadena_causa_codigos_y_numero_de_intento_sin_texto_original(self) -> None:
        class ErrorConCodigos(Exception):
            pass

        externo = RuntimeError("URL_PRIVADA token=SECRETO")
        causa = ErrorConCodigos("CABECERA_PRIVADA")
        causa.errno = 10060
        causa.winerror = 10060
        externo.__cause__ = causa
        externo.attempt = 2

        diagnostico = diagnosticar_excepcion(externo, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.tipos_causa, ("ErrorConCodigos",))
        self.assertEqual(diagnostico.errno, 10060)
        self.assertEqual(diagnostico.winerror, 10060)
        self.assertEqual(diagnostico.intento, 2)
        for dato_privado in ("URL_PRIVADA", "SECRETO", "CABECERA_PRIVADA"):
            self.assertNotIn(dato_privado, salida)
        self.assertIn("causas=ErrorConCodigos", salida)
        self.assertIn("errno=10060", salida)
        self.assertIn("winerror=10060", salida)
        self.assertIn("intento=2", salida)

    def test_recorrido_de_causas_tolera_ciclos(self) -> None:
        primero = RuntimeError("dato privado uno")
        segundo = LookupError("dato privado dos")
        primero.__cause__ = segundo
        segundo.__cause__ = primero

        diagnostico = diagnosticar_excepcion(primero, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.tipos_causa, ("LookupError",))
        self.assertNotIn("dato privado", salida)

    def test_recorrido_usa_contexto_si_no_hay_causa_explicita(self) -> None:
        externo = RuntimeError("mensaje privado")
        contexto = ValueError("dato confidencial")
        externo.__context__ = contexto

        diagnostico = diagnosticar_excepcion(externo, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.tipos_causa, ("ValueError",))
        self.assertNotIn("dato confidencial", salida)

    def test_ausencia_de_atributos_tecnicos_conserva_formato_basico(self) -> None:
        error = RuntimeError("mensaje confidencial")

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertEqual(diagnostico.tipos_causa, ())
        self.assertIsNone(diagnostico.errno)
        self.assertIsNone(diagnostico.winerror)
        self.assertIsNone(diagnostico.intento)
        self.assertEqual(
            salida,
            "Diagnostico Apify: fuente=linkedin; fase=actor_call; tipo=RuntimeError",
        )
        self.assertNotIn("mensaje confidencial", salida)

    def test_rechaza_codigos_booleanos_y_fuera_de_rango(self) -> None:
        error = RuntimeError("mensaje privado")
        error.errno = True
        error.winerror = 2_147_483_648
        error.attempt = False

        diagnostico = diagnosticar_excepcion(error, "actor_call")
        salida = formatear_diagnostico_fuente("linkedin", diagnostico)

        self.assertIsNone(diagnostico.errno)
        self.assertIsNone(diagnostico.winerror)
        self.assertIsNone(diagnostico.intento)
        self.assertNotIn("errno=", salida)
        self.assertNotIn("winerror=", salida)
        self.assertNotIn("intento=", salida)


if __name__ == "__main__":
    unittest.main()
