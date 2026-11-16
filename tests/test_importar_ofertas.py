"""Pruebas para la carga y validación de ofertas JSON."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas


class CargarOfertasTests(unittest.TestCase):
    """Comprueba los casos principales del importador."""

    def setUp(self) -> None:
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.directorio_temporal.cleanup)
        self.ruta = Path(self.directorio_temporal.name) / "ofertas.json"

    def escribir_json(self, contenido: str) -> None:
        self.ruta.write_text(contenido, encoding="utf-8")

    def test_json_valido_devuelve_ofertas(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Técnico IT",
            "location": "Madrid",
            "url": "https://example.com/empleo",
        }
        self.escribir_json(json.dumps([oferta]))

        self.assertEqual(cargar_ofertas(self.ruta), [oferta])

    def test_archivo_inexistente(self) -> None:
        with self.assertRaises(FileNotFoundError):
            cargar_ofertas(self.ruta)

    def test_json_mal_formado(self) -> None:
        self.escribir_json("[{ contenido no válido]")

        with self.assertRaisesRegex(ErrorDatosOfertas, "JSON válido"):
            cargar_ofertas(self.ruta)

    def test_campo_obligatorio_ausente(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Técnico IT",
            "location": "Madrid",
        }
        self.escribir_json(json.dumps([oferta]))

        with self.assertRaisesRegex(ErrorDatosOfertas, "url"):
            cargar_ofertas(self.ruta)

    def test_url_invalida(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Técnico IT",
            "location": "Madrid",
            "url": "ftp://example.com/empleo",
        }
        self.escribir_json(json.dumps([oferta]))

        with self.assertRaisesRegex(ErrorDatosOfertas, "HTTP o HTTPS"):
            cargar_ofertas(self.ruta)


if __name__ == "__main__":
    unittest.main()
