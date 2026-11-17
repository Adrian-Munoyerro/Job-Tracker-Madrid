"""Pruebas del comando de ejecución controlada de InfoJobs, sin red."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
from unittest.mock import patch

from scripts.ejecutar_infojobs import MAX_ITEMS, RUN_INPUT, main
from scripts.fuentes.infojobs import normalizar_ofertas_infojobs


def registro_infojobs() -> dict[str, object]:
    """Crea una oferta sintética válida para probar el flujo de normalización."""
    return {
        "author": {"name": "Empresa Demo"},
        "title": "Administrador de sistemas junior",
        "city": "Madrid",
        "province": {"value": "Madrid"},
        "link": "https://example.com/jobs/1",
        "id": "job-1",
        "published": "2026-11-10T09:00:00Z",
    }


class EjecutarInfoJobsCliTests(unittest.TestCase):
    """Comprueba confirmación, argumentos y presentación resumida."""

    def test_configuracion_de_entrada_es_exacta(self) -> None:
        self.assertEqual(
            RUN_INPUT,
            {
                "query": "administrador de sistemas junior",
                "maxItems": 5,
                "sortBy": "recent",
                "sinceDate": "last-7-days",
                "province": "madrid",
                "categories": ["it-telecom"],
                "city": "",
                "radius": 0,
                "teleworking": [],
                "contractTypes": [],
                "workDays": [],
                "studies": [],
                "experienceMin": [],
                "salaryMin": 0,
                "salaryPeriod": "year",
            },
        )
        self.assertEqual(MAX_ITEMS, 5)

    def test_sin_confirmacion_no_contacta_con_apify(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.ejecutar_infojobs.ejecutar_actor_infojobs") as ejecutar,
            redirect_stdout(salida),
            redirect_stderr(errores),
        ):
            codigo = main([])

        self.assertEqual(codigo, 2)
        self.assertIn("no se inició ninguna ejecución", salida.getvalue())
        self.assertEqual(errores.getvalue(), "")
        ejecutar.assert_not_called()

    def test_cli_pasa_la_configuracion_y_el_limite_de_cinco(self) -> None:
        resultado = {"run_id": "run-123", "dataset_id": "ds-123", "status": "SUCCEEDED", "records": []}
        with (
            patch("scripts.ejecutar_infojobs.ejecutar_actor_infojobs", return_value=resultado) as ejecutar,
            redirect_stdout(StringIO()),
        ):
            codigo = main(["--confirm-run"])

        self.assertEqual(codigo, 0)
        ejecutar.assert_called_once_with(RUN_INPUT, max_items=5)

    def test_respuesta_vacia_se_muestra_claramente(self) -> None:
        resultado = {"run_id": "run-123", "dataset_id": "ds-123", "status": "SUCCEEDED", "records": []}
        salida = StringIO()
        with (
            patch("scripts.ejecutar_infojobs.ejecutar_actor_infojobs", return_value=resultado),
            redirect_stdout(salida),
        ):
            codigo = main(["--confirm-run"])

        self.assertEqual(codigo, 0)
        self.assertIn("Resultados recuperados: 0", salida.getvalue())
        self.assertIn("cero resultados", salida.getvalue())

    def test_normaliza_con_run_id_y_fecha_de_captura_utc(self) -> None:
        resultado = {
            "run_id": "run-456",
            "dataset_id": "ds-456",
            "status": "SUCCEEDED",
            "records": [registro_infojobs()],
        }
        with (
            patch("scripts.ejecutar_infojobs.ejecutar_actor_infojobs", return_value=resultado),
            patch(
                "scripts.ejecutar_infojobs.normalizar_ofertas_infojobs",
                wraps=normalizar_ofertas_infojobs,
            ) as normalizar,
            redirect_stdout(StringIO()),
        ):
            codigo = main(["--confirm-run"])

        self.assertEqual(codigo, 0)
        registros, metadatos = normalizar.call_args.args
        self.assertEqual(registros, resultado["records"])
        self.assertEqual(metadatos["run_id"], "run-456")
        fecha = datetime.fromisoformat(metadatos["captured_at"].replace("Z", "+00:00"))
        self.assertIsNotNone(fecha.tzinfo)
        self.assertEqual(fecha.utcoffset().total_seconds(), 0)


if __name__ == "__main__":
    unittest.main()
