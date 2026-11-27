"""Pruebas para la normalización de registros del Actor de InfoJobs."""

import copy
import unittest

from scripts.fuentes.infojobs import (
    SOURCE_ACTOR,
    InfoJobsDataError,
    normalizar_ofertas_infojobs,
)


METADATOS = {"run_id": "run-123", "captured_at": "2026-11-17T10:30:00Z"}


def registro_infojobs(**cambios: object) -> dict[str, object]:
    """Devuelve un registro completo de ejemplo, sin datos personales reales."""
    registro: dict[str, object] = {
        "author": {"name": "Empresa Demo"},
        "title": "Técnico Helpdesk",
        "city": "Madrid",
        "province": {"value": "Madrid"},
        "link": "https://www.infojobs.net/oferta/123",
        "id": "123",
        "published": "2026-11-10T09:00:00Z",
        "updated": "2026-11-12T12:30:00+00:00",
        "salaryDescription": "18.000-22.000 € bruto/año",
        "experienceMin": {"value": "No requerida"},
        "teleworking": {"value": "Híbrido"},
        "contractType": {"value": "Indefinido"},
        "requirementMin": "FP de grado medio",
        "subcategory": {"value": "Sistemas"},
    }
    registro.update(cambios)
    return registro


class NormalizarInfoJobsTests(unittest.TestCase):
    """Comprueba el mapeo, los opcionales y la procedencia."""

    def normalizar(self, registro: dict[str, object]) -> dict[str, object]:
        return normalizar_ofertas_infojobs([registro], METADATOS)[0]

    def test_oferta_completa(self) -> None:
        oferta = self.normalizar(registro_infojobs())

        self.assertEqual(oferta["company"], "Empresa Demo")
        self.assertEqual(oferta["title"], "Técnico Helpdesk")
        self.assertEqual(oferta["location"], "Madrid")
        self.assertEqual(oferta["url"], "https://www.infojobs.net/oferta/123")
        self.assertEqual(oferta["source_id"], "123")
        self.assertEqual(oferta["published"], "2026-11-10T09:00:00Z")
        self.assertEqual(oferta["updated"], "2026-11-12T12:30:00+00:00")
        self.assertEqual(oferta["salary"], "18.000-22.000 € bruto/año")
        self.assertEqual(oferta["experience"], "No requerida")
        self.assertEqual(oferta["modality"], "Híbrido")
        self.assertEqual(oferta["contract_type"], "Indefinido")
        self.assertEqual(oferta["requirements"], "FP de grado medio")
        self.assertEqual(oferta["subcategory"], "Sistemas")
        self.assertNotIn("technologies", oferta)

    def test_salario_no_disponible_es_none(self) -> None:
        oferta = self.normalizar(registro_infojobs(salaryDescription=None))
        self.assertIsNone(oferta["salary"])

    def test_salario_literal_no_disponible_es_none_sin_distinguir_caso(self) -> None:
        oferta = self.normalizar(
            registro_infojobs(salaryDescription="  SALARIO NO DISPONIBLE  ")
        )
        self.assertIsNone(oferta["salary"])

    def test_salario_real_conserva_su_texto_original(self) -> None:
        salario = "  18.000-22.000 € bruto/año  "
        oferta = self.normalizar(registro_infojobs(salaryDescription=salario))
        self.assertEqual(oferta["salary"], salario)

    def test_sin_requisitos(self) -> None:
        oferta = self.normalizar(registro_infojobs(requirementMin=None))
        self.assertIsNone(oferta["requirements"])

    def test_sin_modalidad(self) -> None:
        oferta = self.normalizar(registro_infojobs(teleworking=None))
        self.assertIsNone(oferta["modality"])

    def test_campos_opcionales_vacios_se_normalizan_con_subtests(self) -> None:
        casos = (
            ("salario", {"salaryDescription": ""}, "salary"),
            ("requisitos", {"requirementMin": ""}, "requirements"),
            ("experiencia", {"experienceMin": {"value": ""}}, "experience"),
            ("modalidad", {"teleworking": {"value": "   "}}, "modality"),
        )
        for nombre, cambios, campo in casos:
            with self.subTest(campo=nombre):
                oferta = self.normalizar(registro_infojobs(**cambios))
                self.assertIsNone(oferta[campo])

    def test_ciudad_y_provincia_iguales_no_se_repite(self) -> None:
        oferta = self.normalizar(
            registro_infojobs(city="Málaga", province={"value": "Malaga"})
        )
        self.assertEqual(oferta["location"], "Málaga")

    def test_ciudad_y_provincia_diferentes_se_combinan(self) -> None:
        oferta = self.normalizar(
            registro_infojobs(city="Alcalá de Henares", province={"value": "Madrid"})
        )
        self.assertEqual(oferta["location"], "Alcalá de Henares, Madrid")

    def test_falta_campo_obligatorio_produce_error_con_indice(self) -> None:
        registro = registro_infojobs()
        del registro["link"]
        with self.assertRaisesRegex(InfoJobsDataError, "Registro 0.*url"):
            self.normalizar(registro)

    def test_segundo_registro_invalido_indica_indice_uno(self) -> None:
        registros = [registro_infojobs(), registro_infojobs()]
        del registros[1]["link"]

        with self.assertRaisesRegex(InfoJobsDataError, "Registro 1.*url"):
            normalizar_ofertas_infojobs(registros, METADATOS)

    def test_lista_vacia_devuelve_lista_vacia(self) -> None:
        self.assertEqual(normalizar_ofertas_infojobs([], METADATOS), [])

    def test_metadatos_de_procedencia(self) -> None:
        oferta = self.normalizar(registro_infojobs())

        self.assertEqual(oferta["source"], "InfoJobs")
        self.assertEqual(oferta["source_actor"], SOURCE_ACTOR)
        self.assertEqual(oferta["source_run_id"], "run-123")
        self.assertEqual(oferta["extraction_method"], "apify_actor")
        self.assertEqual(oferta["captured_at"], METADATOS["captured_at"])

    def test_no_modifica_registros_ni_metadatos_recibidos(self) -> None:
        registros = [registro_infojobs()]
        copia = copy.deepcopy(registros)
        metadatos = dict(METADATOS)

        normalizar_ofertas_infojobs(registros, metadatos)

        self.assertEqual(registros, copia)
        self.assertEqual(metadatos, METADATOS)

    def test_captured_at_debe_incluir_huso_utc(self) -> None:
        with self.assertRaisesRegex(InfoJobsDataError, "zona horaria UTC"):
            normalizar_ofertas_infojobs(
                [registro_infojobs()], {"run_id": "run-123", "captured_at": "2026-11-17T10:30:00"}
            )


if __name__ == "__main__":
    unittest.main()
