"""Pruebas unitarias del motor de filtrado de ofertas."""

import copy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from scripts.filtrar_ofertas import filtrar_ofertas


def fecha_reciente() -> str:
    """Devuelve una fecha zonificada para tests que no prueban antigüedad."""
    return datetime.now(timezone.utc).isoformat()


class FiltrarOfertasTests(unittest.TestCase):
    """Comprueba puntuación, coincidencias y conservación de datos."""

    def setUp(self) -> None:
        self.configuracion = {
            "locations": ["Madrid"],
            "job_titles": ["Helpdesk", "IT Support", "CAU", "Sistemas junior"],
            "technologies": ["Windows", "Microsoft 365", "Active Directory"],
            "modalities": ["Presencial", "Híbrido", "Remoto"],
            "minimum_score": 3,
            "max_experience_years": 2,
            "max_publication_age_days": None,
        }

    def test_oferta_relevante(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Helpdesk",
            "location": "Madrid",
            "modality": "Híbrido",
            "description": "Soporte a usuarios",
            "published": fecha_reciente(),
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        registro = resultado["relevantes"][0]
        self.assertEqual(registro["puntuacion"], 6)
        self.assertEqual(len(registro["motivos"]), 4)
        self.assertIn("Experiencia no indicada o pendiente de revisión", registro["motivos"])

    def test_oferta_no_relevante(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Diseñador gráfico",
            "location": "Valencia",
            "modality": "Presencial",
            "published": fecha_reciente(),
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["relevantes"], [])
        self.assertEqual(len(resultado["descartadas"]), 1)
        self.assertEqual(resultado["descartadas"][0]["puntuacion"], 1)

    def test_compara_sin_distinguir_mayusculas_ni_acentos(self) -> None:
        oferta = {
            "title": "TÉCNICO DE CAU",
            "location": "MADRID",
            "modality": "HIBRIDO",
            "published": fecha_reciente(),
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["relevantes"][0]["puntuacion"], 6)

    def test_tecnologia_suma_un_punto_por_coincidencia(self) -> None:
        oferta = {
            "title": "Administrador de sistemas",
            "location": "Barcelona",
            "description": "Administración de Active Directory y Windows",
            "published": fecha_reciente(),
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        registro = resultado["descartadas"][0]
        self.assertEqual(registro["puntuacion"], 2)
        self.assertEqual(
            registro["motivos"],
            [
                "Experiencia no indicada o pendiente de revisión",
                "Tecnología: Windows (+1)",
                "Tecnología: Active Directory (+1)",
            ],
        )

    def test_acepta_listas_vacias(self) -> None:
        resultado = filtrar_ofertas([], self.configuracion)

        self.assertEqual(
            resultado,
            {"relevantes": [], "descartadas": [], "pendientes_revision": []},
        )

    def test_no_modifica_las_ofertas_originales(self) -> None:
        ofertas = [
            {
                "title": "Helpdesk",
                "location": "Madrid",
                "technologies": ["Windows"],
                "metadata": {"source": "demo"},
            }
        ]
        copia_original = copy.deepcopy(ofertas)

        filtrar_ofertas(ofertas, self.configuracion)

        self.assertEqual(ofertas, copia_original)

    def test_frases_de_experiencia_cero_no_descartan(self) -> None:
        for experiencia in ("No requerida", "Sin experiencia", "No se requiere experiencia"):
            with self.subTest(experiencia=experiencia):
                oferta = {
                    "title": "Helpdesk", "location": "Madrid", "experience": experiencia,
                    "published": fecha_reciente(),
                }
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado["relevantes"]), 1)
                self.assertFalse(resultado["descartadas"])

    def test_minimos_explicitos_se_comparan_con_el_limite(self) -> None:
        casos = (
            ("Al menos 1 año", "relevantes"),
            ("Al menos 2 años", "relevantes"),
            ("Al menos 3 años", "descartadas"),
            ("Más de 5 años", "descartadas"),
            ("Más de 10 años", "descartadas"),
        )
        for experiencia, categoria in casos:
            with self.subTest(experiencia=experiencia):
                oferta = {
                    "title": "Helpdesk", "location": "Madrid", "experience": experiencia,
                    "published": fecha_reciente(),
                }
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado[categoria]), 1)

    def test_experiencia_superior_descarta_con_motivo_y_sin_cambiar_puntuacion(self) -> None:
        oferta = {
            "title": "Helpdesk",
            "location": "Madrid",
            "experience": "Al menos 3 años",
            "published": fecha_reciente(),
        }
        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["descartadas"][0]["puntuacion"], 5)
        self.assertIn("supera el límite de 2 años", resultado["descartadas"][0]["motivos"][0])

    def test_experiencia_ausente_o_no_interpretable_queda_pendiente(self) -> None:
        for experiencia in (None, "", "Experiencia amplia en sistemas"):
            with self.subTest(experiencia=experiencia):
                oferta = {
                    "title": "Helpdesk", "location": "Madrid", "experience": experiencia,
                    "published": fecha_reciente(),
                }
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado["relevantes"]), 1)
                self.assertIn(
                    "Experiencia no indicada o pendiente de revisión",
                    resultado["relevantes"][0]["motivos"],
                )

    def test_null_desactiva_limite_de_experiencia(self) -> None:
        configuracion = {**self.configuracion, "max_experience_years": None}
        oferta = {
            "title": "Helpdesk", "location": "Madrid", "experience": "Más de 10 años",
            "published": fecha_reciente(),
        }

        resultado = filtrar_ofertas([oferta], configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertFalse(resultado["descartadas"])

    def test_max_experience_years_directo_debe_ser_no_negativo_o_none(self) -> None:
        for valor in (-1, True, "2"):
            with self.subTest(valor=valor):
                configuracion = {**self.configuracion, "max_experience_years": valor}
                with self.assertRaisesRegex(ValueError, "max_experience_years"):
                    filtrar_ofertas([], configuracion)

    def test_publicada_hace_dos_dias_pasa_el_limite_de_siete_dias(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        fecha = (ahora - timedelta(days=2)).isoformat().replace("+00:00", "Z")
        configuracion = {**self.configuracion, "max_publication_age_days": 7}
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas(
                [{"title": "Helpdesk", "location": "Madrid", "published": fecha}],
                configuracion,
            )

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertFalse(resultado["descartadas"])
        self.assertFalse(resultado["pendientes_revision"])

    def test_fecha_iso_solo_dia_usa_diferencia_de_dias_calendario(self) -> None:
        ahora = datetime(2026, 11, 24, 10, tzinfo=timezone.utc)
        configuracion = {**self.configuracion, "max_publication_age_days": 7}
        ofertas = [
            {"title": "Helpdesk", "location": "Madrid", "published": "2026-11-18"},
            {"title": "Helpdesk", "location": "Madrid", "published": "2026-11-17"},
            {"title": "Helpdesk", "location": "Madrid", "published": "2026-11-16"},
        ]
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas(ofertas, configuracion)

        self.assertEqual(
            [registro["oferta"]["published"] for registro in resultado["relevantes"]],
            ["2026-11-18", "2026-11-17"],
        )
        self.assertEqual(
            [registro["oferta"]["published"] for registro in resultado["descartadas"]],
            ["2026-11-16"],
        )
        self.assertFalse(resultado["pendientes_revision"])

    def test_publicada_hace_diez_dias_se_descarta_por_antiguedad(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        fecha = (ahora - timedelta(days=10)).isoformat()
        configuracion = {**self.configuracion, "max_publication_age_days": 7}
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas(
                [{"title": "Helpdesk", "location": "Madrid", "published": fecha}],
                configuracion,
            )

        self.assertEqual(len(resultado["descartadas"]), 1)
        self.assertTrue(
            any(
                "supera el límite de 7 días" in motivo
                for motivo in resultado["descartadas"][0]["motivos"]
            )
        )

    def test_updated_reciente_no_cambia_antiguedad_de_published(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        oferta = {
            "title": "Helpdesk",
            "location": "Madrid",
            "published": (ahora - timedelta(days=10)).isoformat(),
            "updated": (ahora - timedelta(days=1)).isoformat(),
        }
        configuracion = {**self.configuracion, "max_publication_age_days": 7}
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas([oferta], configuracion)

        self.assertEqual(len(resultado["descartadas"]), 1)
        self.assertEqual(resultado["descartadas"][0]["oferta"]["updated"], oferta["updated"])

    def test_fecha_ausente_invalida_o_sin_zona_queda_pendiente(self) -> None:
        casos = (
            {},
            {"published": "fecha-invalida"},
            {"published": "2026-02-30"},
            {"published": "2026-11-17T12:00:00"},
        )
        configuracion = {**self.configuracion, "max_publication_age_days": 7}
        for campos in casos:
            with self.subTest(campos=campos):
                resultado = filtrar_ofertas(
                    [{"title": "Helpdesk", "location": "Madrid", **campos}],
                    configuracion,
                )
                self.assertFalse(resultado["relevantes"])
                self.assertFalse(resultado["descartadas"])
                self.assertEqual(len(resultado["pendientes_revision"]), 1)
                self.assertIn(
                    "pendiente de revisión",
                    resultado["pendientes_revision"][0]["motivos"][0],
                )

    def test_null_desactiva_validacion_de_antiguedad(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        oferta = {
            "title": "Helpdesk",
            "location": "Madrid",
            "published": (ahora - timedelta(days=100)).isoformat(),
        }
        configuracion = {**self.configuracion, "max_publication_age_days": None}
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas([oferta], configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertFalse(resultado["pendientes_revision"])

    def test_null_no_inventa_fecha_ausente_ni_la_marca_como_verificada(self) -> None:
        configuracion = {**self.configuracion, "max_publication_age_days": None}
        resultado = filtrar_ofertas(
            [{"title": "Helpdesk", "location": "Madrid"}], configuracion
        )

        self.assertFalse(resultado["relevantes"])
        self.assertEqual(len(resultado["pendientes_revision"]), 1)

    def test_limite_cero_descarta_fecha_anterior_y_admite_fecha_igual_a_ahora(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        configuracion = {**self.configuracion, "max_publication_age_days": 0}
        ofertas = [
            {"title": "Helpdesk", "location": "Madrid", "published": ahora.isoformat()},
            {
                "title": "Helpdesk",
                "location": "Madrid",
                "published": (ahora - timedelta(seconds=1)).isoformat(),
            },
        ]
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas(ofertas, configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertEqual(len(resultado["descartadas"]), 1)

    def test_fecha_con_desplazamiento_se_convierte_a_utc(self) -> None:
        ahora = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)
        # 14:00 en UTC+02:00 equivale exactamente a las 12:00 UTC.
        configuracion = {**self.configuracion, "max_publication_age_days": 0}
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            resultado = filtrar_ofertas(
                [{"title": "Helpdesk", "location": "Madrid", "published": "2026-11-17T14:00:00+02:00"}],
                configuracion,
            )

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertFalse(resultado["pendientes_revision"])

    def test_max_publication_age_days_directo_rechaza_tipos_invalidos(self) -> None:
        for valor in (-1, True, "7", 1.5):
            with self.subTest(valor=valor):
                configuracion = {**self.configuracion, "max_publication_age_days": valor}
                with self.assertRaisesRegex(ValueError, "max_publication_age_days"):
                    filtrar_ofertas([], configuracion)


if __name__ == "__main__":
    unittest.main()
