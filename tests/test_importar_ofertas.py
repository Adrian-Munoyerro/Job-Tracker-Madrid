"""Pruebas unitarias para la carga, validación y CLI de ofertas JSON."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.importar_ofertas import ErrorDatosOfertas, cargar_ofertas, main


CAMPOS_OBLIGATORIOS = ("company", "title", "location", "url")


def crear_oferta(url: str = "https://example.com/empleo") -> dict[str, str]:
    """Devuelve una oferta válida que las pruebas pueden modificar."""
    return {
        "company": "Empresa Demo",
        "title": "Técnico IT",
        "location": "Madrid",
        "url": url,
    }


class CargarOfertasTests(unittest.TestCase):
    """Comprueba la lectura y validación del archivo."""

    def setUp(self) -> None:
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.directorio_temporal.cleanup)
        self.ruta = Path(self.directorio_temporal.name) / "ofertas.json"

    def escribir_json(self, contenido: str) -> None:
        self.ruta.write_text(contenido, encoding="utf-8")

    def escribir_datos(self, datos: object) -> None:
        self.escribir_json(json.dumps(datos))

    def test_json_valido_devuelve_ofertas(self) -> None:
        oferta = crear_oferta()
        self.escribir_datos([oferta])

        self.assertEqual(cargar_ofertas(self.ruta), [oferta])

    def test_archivo_inexistente(self) -> None:
        with self.assertRaises(FileNotFoundError):
            cargar_ofertas(self.ruta)

    def test_json_mal_formado(self) -> None:
        self.escribir_json("[{ contenido no válido]")

        with self.assertRaisesRegex(ErrorDatosOfertas, "JSON válido"):
            cargar_ofertas(self.ruta)

    def test_raiz_json_debe_ser_una_lista(self) -> None:
        self.escribir_datos({"company": "Empresa Demo"})

        with self.assertRaisesRegex(ErrorDatosOfertas, "lista"):
            cargar_ofertas(self.ruta)

    def test_elementos_deben_ser_diccionarios(self) -> None:
        self.escribir_datos(["no es una oferta"])

        with self.assertRaisesRegex(ErrorDatosOfertas, "objeto JSON"):
            cargar_ofertas(self.ruta)

    def test_cada_campo_obligatorio_es_necesario(self) -> None:
        for campo in CAMPOS_OBLIGATORIOS:
            with self.subTest(campo=campo):
                oferta = crear_oferta()
                del oferta[campo]
                self.escribir_datos([oferta])

                with self.assertRaisesRegex(ErrorDatosOfertas, campo):
                    cargar_ofertas(self.ruta)

    def test_cada_campo_obligatorio_debe_ser_no_vacio(self) -> None:
        for campo in CAMPOS_OBLIGATORIOS:
            with self.subTest(campo=campo):
                oferta = crear_oferta()
                oferta[campo] = "   "
                self.escribir_datos([oferta])

                with self.assertRaisesRegex(ErrorDatosOfertas, campo):
                    cargar_ofertas(self.ruta)

    def test_cada_campo_obligatorio_debe_ser_textual(self) -> None:
        for campo in CAMPOS_OBLIGATORIOS:
            with self.subTest(campo=campo):
                oferta = crear_oferta()
                oferta[campo] = 123  # type: ignore[assignment]
                self.escribir_datos([oferta])

                with self.assertRaisesRegex(ErrorDatosOfertas, campo):
                    cargar_ofertas(self.ruta)

    def test_url_http_valida(self) -> None:
        oferta = crear_oferta("http://example.com/empleo")
        self.escribir_datos([oferta])

        self.assertEqual(cargar_ofertas(self.ruta), [oferta])

    def test_url_https_valida(self) -> None:
        oferta = crear_oferta("https://example.com/empleo")
        self.escribir_datos([oferta])

        self.assertEqual(cargar_ofertas(self.ruta), [oferta])

    def test_url_sin_hostname_es_invalida(self) -> None:
        for url in ("https:///empleo", "https://:443/empleo", "https://?x=1"):
            with self.subTest(url=url):
                self.escribir_datos([crear_oferta(url)])

                with self.assertRaisesRegex(ErrorDatosOfertas, "hostname"):
                    cargar_ofertas(self.ruta)

    def test_url_con_espacios_es_invalida(self) -> None:
        self.escribir_datos([crear_oferta("https://example.com/mi empleo")])

        with self.assertRaisesRegex(ErrorDatosOfertas, "sin espacios"):
            cargar_ofertas(self.ruta)

    def test_url_con_protocolo_no_permitido_es_invalida(self) -> None:
        self.escribir_datos([crear_oferta("ftp://example.com/empleo")])

        with self.assertRaisesRegex(ErrorDatosOfertas, "HTTP o HTTPS"):
            cargar_ofertas(self.ruta)

    def test_url_con_puerto_mal_formado_es_invalida(self) -> None:
        for url in ("https://example.com:abc/empleo", "https://example.com:70000/empleo"):
            with self.subTest(url=url):
                self.escribir_datos([crear_oferta(url)])

                with self.assertRaisesRegex(ErrorDatosOfertas, "URL HTTP o HTTPS válida"):
                    cargar_ofertas(self.ruta)


class PruebasCliTests(unittest.TestCase):
    """Comprueba las rutas, la salida y los códigos de la interfaz CLI."""

    def ejecutar_cli(self, argumentos: list[str]) -> tuple[int, str, str]:
        """Ejecuta main con argumentos y captura su salida estándar y de error."""
        salida = StringIO()
        errores = StringIO()
        with patch("sys.argv", ["importar_ofertas.py", *argumentos]):
            with redirect_stdout(salida), redirect_stderr(errores):
                try:
                    codigo = main()
                except SystemExit as error:
                    codigo = error.code
        return codigo, salida.getvalue(), errores.getvalue()

    def test_ruta_predeterminada_y_codigo_exitoso(self) -> None:
        with patch("scripts.importar_ofertas.cargar_ofertas", return_value=[]) as cargar:
            codigo, salida, _ = self.ejecutar_cli([])

        ruta_predeterminada = (
            Path(__file__).resolve().parent.parent
            / "entrada"
            / "ofertas_demo.json"
        )
        cargar.assert_called_once_with(ruta_predeterminada)
        self.assertEqual(codigo, 0)
        self.assertIn("Ofertas importadas: 0", salida)

    def test_ruta_personalizada_y_codigo_exitoso(self) -> None:
        ruta_personalizada = "datos/ofertas.json"
        with patch("scripts.importar_ofertas.cargar_ofertas", return_value=[]) as cargar:
            codigo, _, _ = self.ejecutar_cli([ruta_personalizada])

        cargar.assert_called_once_with(Path(ruta_personalizada))
        self.assertEqual(codigo, 0)

    def test_archivo_inexistente_devuelve_codigo_de_error(self) -> None:
        ruta_inexistente = Path(tempfile.gettempdir()) / "no-existe-job-tracker.json"
        salida, errores = StringIO(), StringIO()
        with patch("sys.argv", ["importar_ofertas.py", str(ruta_inexistente)]):
            with redirect_stdout(salida), redirect_stderr(errores):
                with self.assertRaises(SystemExit) as resultado:
                    main()

        self.assertEqual(resultado.exception.code, 1)
        self.assertIn("No se encontró el archivo", errores.getvalue())


if __name__ == "__main__":
    unittest.main()
