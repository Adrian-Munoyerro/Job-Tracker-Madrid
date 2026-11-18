"""Pruebas del esquema documentado de Tecnoempleo sin conexiones externas."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.fuentes.configuracion_tecnoempleo import (
    ConfiguracionTecnoempleoError,
    _validar_configuracion,
    cargar_configuracion_tecnoempleo,
)
from scripts.fuentes.tecnoempleo import (
    SOURCE_ACTOR,
    TecnoempleoDataError,
    normalizar_ofertas_tecnoempleo,
)


FIXTURE = Path(__file__).parent / "fixtures" / "tecnoempleo.json"
RAIZ_PROYECTO = Path(__file__).resolve().parents[1]
CONFIG_EJEMPLO = RAIZ_PROYECTO / "config" / "tecnoempleo.example.json"
METADATOS = {"run_id": "run-ficticio-1", "captured_at": "2026-11-18T10:30:00Z"}


def registro_tecnoempleo(**cambios: object) -> dict[str, object]:
    registro = json.loads(FIXTURE.read_text(encoding="utf-8"))
    registro.update(cambios)
    return registro


class NormalizarTecnoempleoTests(unittest.TestCase):
    def normalizar(self, registro: dict[str, object]) -> dict[str, object]:
        return normalizar_ofertas_tecnoempleo([registro], METADATOS)[0]

    def test_normaliza_oferta_documentada_y_su_procedencia(self) -> None:
        oferta = self.normalizar(registro_tecnoempleo())
        self.assertEqual(oferta["title"], "Técnico de soporte IT")
        self.assertEqual(oferta["company"], "Empresa Ficticia Madrid")
        self.assertEqual(oferta["location"], "Madrid")
        self.assertEqual(oferta["source"], "tecnoempleo")
        self.assertEqual(oferta["source_id"], "demo-job-7421")
        self.assertEqual(oferta["published"], "2026-11-12T00:00:00.000Z")
        self.assertEqual(oferta["experience"], "0-2 años")
        self.assertEqual(oferta["technologies"], ["Windows", "Microsoft 365", "Active Directory", "Redes"])
        self.assertEqual(oferta["contract_type"], "Indefinido")
        self.assertEqual(oferta["modality"], "HYBRID")
        self.assertEqual(oferta["requirements"], "Descripción ficticia de una oferta de soporte técnico.")
        self.assertEqual(oferta["source_actor"], SOURCE_ACTOR)
        self.assertEqual(oferta["source_run_id"], "run-ficticio-1")
        self.assertEqual(oferta["captured_at"], METADATOS["captured_at"])
        self.assertEqual(oferta["extraction_method"], "apify_actor")

    def test_salario_estructurado_se_resume_y_se_conservan_los_datos(self) -> None:
        oferta = self.normalizar(registro_tecnoempleo())
        self.assertEqual(oferta["salary"], "28000–32000 EUR")
        self.assertEqual(oferta["salary_min"], 28000)
        self.assertEqual(oferta["salary_max"], 32000)
        self.assertEqual(oferta["salary_currency"], "EUR")

    def test_campos_opcionales_ausentes_no_se_inventan(self) -> None:
        registro = registro_tecnoempleo(
            publishDateISO=None,
            experienceLevel=None,
            technologies=None,
            contractType=None,
            employmentType=None,
            workArrangement=None,
            salaryMin=None,
            salaryMax=None,
            salaryCurrency=None,
            description=None,
            descriptionText=None,
        )
        oferta = self.normalizar(registro)
        self.assertIsNone(oferta["published"])
        self.assertIsNone(oferta["experience"])
        self.assertEqual(oferta["technologies"], [])
        self.assertIsNone(oferta["contract_type"])
        self.assertIsNone(oferta["modality"])
        self.assertIsNone(oferta["salary"])
        self.assertIsNone(oferta["requirements"])

    def test_fecha_publicada_se_conserva_exactamente(self) -> None:
        fecha = "2026-11-15T13:04:05.123+01:00"
        oferta = self.normalizar(registro_tecnoempleo(publishDateISO=fecha))
        self.assertEqual(oferta["published"], fecha)

    def test_job_key_es_respaldo_estable_si_no_hay_job_id(self) -> None:
        oferta = self.normalizar(registro_tecnoempleo(jobId=None))
        self.assertEqual(oferta["source_id"], "demo-key-7421")

    def test_ubicacion_utiliza_provincia_como_respaldo_sin_repetirla(self) -> None:
        misma = self.normalizar(registro_tecnoempleo(location="Málaga", province="Malaga"))
        etiquetada = self.normalizar(
            registro_tecnoempleo(location="Madrid", province="Madrid (Presencial)")
        )
        distinta = self.normalizar(
            registro_tecnoempleo(location="Alcalá de Henares", province="Madrid")
        )
        solo_provincia = self.normalizar(registro_tecnoempleo(location=None, province="Madrid"))
        self.assertEqual(misma["location"], "Málaga")
        self.assertEqual(etiquetada["location"], "Madrid")
        self.assertEqual(distinta["location"], "Alcalá de Henares, Madrid")
        self.assertEqual(solo_provincia["location"], "Madrid")

    def test_descripcion_no_se_convierte_en_tecnologias(self) -> None:
        oferta = self.normalizar(
            registro_tecnoempleo(technologies=None, descriptionText="Windows y Active Directory")
        )
        self.assertEqual(oferta["technologies"], [])
        self.assertIn("Windows", oferta["requirements"])

    def test_url_invalida_y_campos_obligatorios_se_rechazan(self) -> None:
        with self.assertRaisesRegex(TecnoempleoDataError, "(?i)url"):
            self.normalizar(registro_tecnoempleo(url="javascript:alert(1)"))
        for campos in (("company",), ("title",), ("location", "province"), ("url",)):
            etiqueta = "/".join(campos)
            with self.subTest(campo=etiqueta):
                registro = registro_tecnoempleo()
                for campo in campos:
                    registro[campo] = ""
                with self.assertRaises(TecnoempleoDataError):
                    self.normalizar(registro)

    def test_requiere_identificador_estable(self) -> None:
        with self.assertRaisesRegex(TecnoempleoDataError, "jobId.*jobKey"):
            self.normalizar(registro_tecnoempleo(jobId=None, jobKey=None))

    def test_rechaza_tecnologias_con_tipos_no_documentados(self) -> None:
        with self.assertRaisesRegex(TecnoempleoDataError, "technologies"):
            self.normalizar(registro_tecnoempleo(technologies="Windows"))

    def test_rechaza_metadatos_incompletos(self) -> None:
        with self.assertRaisesRegex(TecnoempleoDataError, "run_id"):
            normalizar_ofertas_tecnoempleo([registro_tecnoempleo()], {"captured_at": METADATOS["captured_at"]})


class ConfiguracionTecnoempleoTests(unittest.TestCase):
    def test_configuracion_predeterminada_limita_madrid_a_diez_resultados(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            with patch(
                "scripts.fuentes.configuracion_tecnoempleo._RUTA_PERSONAL",
                Path(temporal) / "no-creada.json",
            ):
                configuracion = cargar_configuracion_tecnoempleo()
        self.assertEqual(configuracion["province"], "Madrid")
        self.assertEqual(configuracion["maxResults"], 10)
        self.assertIn("Windows", configuracion["query"])
        self.assertTrue(configuracion["includeDetails"])

    def test_ruta_personalizada_relativa_al_directorio_actual(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "tecnoempleo.json"
            contenido = {
                "query": "soporte IT", "province": "Madrid",
                "professionalSkill": "Soporte Técnico", "maxResults": 4,
                "includeDetails": False,
            }
            ruta.write_text(json.dumps(contenido), encoding="utf-8")
            self.assertEqual(cargar_configuracion_tecnoempleo(ruta), contenido | {"descriptionMaxLength": 3000})

    def test_rechaza_limites_no_seguros_o_campos_no_admitidos(self) -> None:
        base = cargar_configuracion_tecnoempleo(CONFIG_EJEMPLO)
        for limite in (0, 11, True, 2.5):
            with self.subTest(limite=limite):
                configuracion = dict(base, maxResults=limite)
                with self.assertRaises(ConfiguracionTecnoempleoError):
                    _validar_configuracion(configuracion)
        with self.assertRaisesRegex(ConfiguracionTecnoempleoError, "no admitidos"):
            _validar_configuracion(dict(base, webhookUrl="https://secret.invalid"))


if __name__ == "__main__":
    unittest.main()
