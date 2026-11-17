"""Pruebas del cargador y validador de configuración."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.cargar_configuracion import ConfiguracionError, cargar_configuracion
from scripts.filtrar_ofertas import filtrar_ofertas


CLAVES_LISTA = ("locations", "job_titles", "technologies", "modalities")


def configuracion_valida() -> dict[str, object]:
    """Construye una configuración completa para usar en las pruebas."""
    return {
        "locations": ["Madrid"],
        "job_titles": ["Helpdesk"],
        "technologies": ["Windows"],
        "modalities": ["Híbrido"],
        "minimum_score": 3,
        "max_experience_years": 2,
        "max_publication_age_days": 7,
    }


class CargarConfiguracionTests(unittest.TestCase):
    """Comprueba lectura, validación, selección de rutas e integración."""

    def setUp(self) -> None:
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.directorio_temporal.cleanup)
        self.directorio = Path(self.directorio_temporal.name)
        self.ruta = self.directorio / "config.json"

    def escribir_json(self, ruta: Path, datos: object) -> None:
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    def test_configuracion_valida(self) -> None:
        esperada = configuracion_valida()
        self.escribir_json(self.ruta, esperada)

        self.assertEqual(cargar_configuracion(self.ruta), esperada)

    def test_archivo_inexistente(self) -> None:
        with self.assertRaisesRegex(ConfiguracionError, "No se encontró"):
            cargar_configuracion(self.directorio / "no-existe.json")

    def test_json_invalido(self) -> None:
        self.ruta.write_text("{ JSON incorrecto", encoding="utf-8")

        with self.assertRaisesRegex(ConfiguracionError, "JSON válido"):
            cargar_configuracion(self.ruta)

    def test_raiz_debe_ser_diccionario(self) -> None:
        self.escribir_json(self.ruta, [configuracion_valida()])

        with self.assertRaisesRegex(ConfiguracionError, "raíz.*objeto"):
            cargar_configuracion(self.ruta)

    def test_cada_clave_obligatoria_debe_existir(self) -> None:
        for clave in (
            *CLAVES_LISTA,
            "minimum_score",
            "max_experience_years",
            "max_publication_age_days",
        ):
            with self.subTest(clave=clave):
                datos = configuracion_valida()
                del datos[clave]
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, clave):
                    cargar_configuracion(self.ruta)

    def test_listas_deben_tener_tipo_lista(self) -> None:
        for clave in CLAVES_LISTA:
            with self.subTest(clave=clave):
                datos = configuracion_valida()
                datos[clave] = "Madrid"  # type: ignore[literal-required]
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, clave):
                    cargar_configuracion(self.ruta)

    def test_listas_no_admiten_elementos_vacios(self) -> None:
        for clave in CLAVES_LISTA:
            with self.subTest(clave=clave):
                datos = configuracion_valida()
                datos[clave] = [" "]  # type: ignore[literal-required]
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, clave):
                    cargar_configuracion(self.ruta)

    def test_listas_no_admiten_elementos_no_textuales(self) -> None:
        for clave in CLAVES_LISTA:
            with self.subTest(clave=clave):
                datos = configuracion_valida()
                datos[clave] = [123]  # type: ignore[literal-required]
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, clave):
                    cargar_configuracion(self.ruta)

    def test_se_permiten_listas_vacias(self) -> None:
        datos = configuracion_valida()
        for clave in CLAVES_LISTA:
            datos[clave] = []  # type: ignore[literal-required]
        self.escribir_json(self.ruta, datos)

        self.assertEqual(cargar_configuracion(self.ruta), datos)

    def test_minimum_score_debe_ser_positivo(self) -> None:
        for valor in (0, -1, -10):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["minimum_score"] = valor
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, "entero positivo"):
                    cargar_configuracion(self.ruta)

    def test_minimum_score_no_admite_decimal_ni_booleano(self) -> None:
        for valor in (3.5, True, False):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["minimum_score"] = valor
                self.escribir_json(self.ruta, datos)

                with self.assertRaisesRegex(ConfiguracionError, "entero positivo"):
                    cargar_configuracion(self.ruta)

    def test_max_experience_years_acepta_cero_o_null(self) -> None:
        for valor in (0, None):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["max_experience_years"] = valor
                self.escribir_json(self.ruta, datos)
                self.assertEqual(cargar_configuracion(self.ruta), datos)

    def test_max_experience_years_rechaza_valores_invalidos(self) -> None:
        for valor in (-1, True, False, "2", 2.5):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["max_experience_years"] = valor
                self.escribir_json(self.ruta, datos)
                with self.assertRaisesRegex(ConfiguracionError, "max_experience_years"):
                    cargar_configuracion(self.ruta)

    def test_max_publication_age_days_acepta_entero_cero_y_null(self) -> None:
        for valor in (0, 7, None):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["max_publication_age_days"] = valor
                self.escribir_json(self.ruta, datos)
                self.assertEqual(cargar_configuracion(self.ruta), datos)

    def test_max_publication_age_days_rechaza_valores_invalidos(self) -> None:
        for valor in (-1, True, False, "7", 2.5):
            with self.subTest(valor=valor):
                datos = configuracion_valida()
                datos["max_publication_age_days"] = valor
                self.escribir_json(self.ruta, datos)
                with self.assertRaisesRegex(ConfiguracionError, "max_publication_age_days"):
                    cargar_configuracion(self.ruta)

    def test_no_admite_claves_desconocidas(self) -> None:
        datos = configuracion_valida()
        datos["extra"] = "valor"
        self.escribir_json(self.ruta, datos)

        with self.assertRaisesRegex(ConfiguracionError, "desconocidas.*extra"):
            cargar_configuracion(self.ruta)

    def test_selecciona_config_json_si_existe(self) -> None:
        directorio_config = self.directorio / "config"
        directorio_config.mkdir()
        ruta_personal = directorio_config / "config.json"
        ruta_ejemplo = directorio_config / "config.example.json"
        datos_personales = configuracion_valida()
        datos_personales["minimum_score"] = 5
        self.escribir_json(ruta_personal, datos_personales)
        self.escribir_json(ruta_ejemplo, configuracion_valida())

        with patch("scripts.cargar_configuracion._DIRECTORIO_CONFIG", directorio_config):
            resultado = cargar_configuracion()

        self.assertEqual(resultado, datos_personales)

    def test_usa_ejemplo_si_config_personal_no_existe(self) -> None:
        directorio_config = self.directorio / "config"
        directorio_config.mkdir()
        ruta_ejemplo = directorio_config / "config.example.json"
        datos_ejemplo = configuracion_valida()
        self.escribir_json(ruta_ejemplo, datos_ejemplo)

        with patch("scripts.cargar_configuracion._DIRECTORIO_CONFIG", directorio_config):
            resultado = cargar_configuracion()

        self.assertEqual(resultado, datos_ejemplo)

    def test_config_personal_invalida_no_recurre_al_ejemplo(self) -> None:
        directorio_config = self.directorio / "config"
        directorio_config.mkdir()
        (directorio_config / "config.json").write_text("{}", encoding="utf-8")
        self.escribir_json(
            directorio_config / "config.example.json", configuracion_valida()
        )

        with patch("scripts.cargar_configuracion._DIRECTORIO_CONFIG", directorio_config):
            with self.assertRaisesRegex(ConfiguracionError, "Faltan claves"):
                cargar_configuracion()

    def test_configuracion_cargada_es_compatible_con_filtrador(self) -> None:
        datos = configuracion_valida()
        self.escribir_json(self.ruta, datos)
        ofertas = [
            {
                "company": "Empresa Demo",
                "title": "Helpdesk",
                "location": "Madrid",
                "modality": "Híbrido",
                "description": "Soporte Windows",
                "published": datetime.now(timezone.utc).isoformat(),
            }
        ]

        configuracion = cargar_configuracion(self.ruta)
        resultado = filtrar_ofertas(ofertas, configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)


if __name__ == "__main__":
    unittest.main()
