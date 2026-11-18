"""Pruebas de registro y adaptadores de fuentes sin llamadas externas."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.fuentes.adaptador_infojobs import AdaptadorInfoJobs
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente
from scripts.fuentes.entrada_json import AdaptadorEntradaJson
from scripts.fuentes.registro import (
    DefinicionFuente,
    ErrorRegistroFuentes,
    MAX_FUENTES,
    REGISTRO_FUENTES,
    RegistroFuentes,
)


class RegistroFuentesTests(unittest.TestCase):
    @staticmethod
    def definicion(fuente_id: str) -> DefinicionFuente:
        return DefinicionFuente(fuente_id, fuente_id, lambda: object())  # type: ignore[arg-type]

    def test_registro_inicial_contiene_solo_fuentes_implementadas(self) -> None:
        self.assertEqual(REGISTRO_FUENTES.ids, ("json", "infojobs"))
        infojobs = REGISTRO_FUENTES.obtener("infojobs")
        self.assertTrue(infojobs.requiere_confirmacion)
        self.assertTrue(infojobs.puede_tener_coste)

    def test_limite_de_cinco_fuentes(self) -> None:
        registro = RegistroFuentes(
            self.definicion(f"fuente-{indice}") for indice in range(MAX_FUENTES)
        )
        self.assertEqual(len(registro.ids), MAX_FUENTES)
        with self.assertRaisesRegex(ErrorRegistroFuentes, "máximo"):
            RegistroFuentes(
                self.definicion(f"fuente-{indice}") for indice in range(MAX_FUENTES + 1)
            )

    def test_rechaza_ids_duplicados_en_el_registro(self) -> None:
        with self.assertRaisesRegex(ErrorRegistroFuentes, "únicos"):
            RegistroFuentes((self.definicion("json"), self.definicion("json")))

    def test_seleccion_rechaza_fuentes_desconocidas_y_duplicadas(self) -> None:
        with self.assertRaisesRegex(ErrorRegistroFuentes, "desconocida"):
            REGISTRO_FUENTES.validar_seleccion(("desconocida",))
        with self.assertRaisesRegex(ErrorRegistroFuentes, "duplicadas"):
            REGISTRO_FUENTES.validar_seleccion(("json", "json"))


class AdaptadorEntradaJsonTests(unittest.TestCase):
    def test_reutiliza_el_importador_y_entrega_ofertas_comunes(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "ofertas.json"
            ofertas = [{
                "company": "Empresa de prueba",
                "title": "Helpdesk",
                "location": "Madrid",
                "url": "https://example.invalid/job/1",
                "source": "JsonPrueba",
                "source_id": "j-1",
            }]
            ruta.write_text(json.dumps(ofertas), encoding="utf-8")

            recibidas = AdaptadorEntradaJson().ejecutar(ContextoFuente(ruta_ofertas=ruta))

        self.assertEqual(recibidas, ofertas)

    def test_error_de_archivo_se_muestra_sin_exponer_la_ruta(self) -> None:
        with self.assertRaises(ErrorAdaptadorFuente) as contexto:
            AdaptadorEntradaJson().ejecutar(
                ContextoFuente(ruta_ofertas=Path("carpeta-privada") / "falta.json")
            )
        self.assertIn("No se encontró", str(contexto.exception))
        self.assertNotIn("carpeta-privada", str(contexto.exception))


class AdaptadorInfoJobsTests(unittest.TestCase):
    def test_exige_confirmacion_antes_de_llamar_al_ejecutor(self) -> None:
        with patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar:
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "--confirm-run"):
                AdaptadorInfoJobs().ejecutar(ContextoFuente())
        ejecutar.assert_not_called()

    def test_reutiliza_ejecutor_normalizador_y_notifica_run_antes_de_normalizar(self) -> None:
        ejecucion = {
            "run_id": "run-mock",
            "status": "SUCCEEDED",
            "records": [{"registro": "ficticio"}],
        }
        ofertas = [{
            "company": "Empresa de prueba",
            "title": "Helpdesk",
            "location": "Madrid",
            "url": "https://example.invalid/job/1",
        }]
        eventos: list[tuple[str, object]] = []
        contexto = ContextoFuente(
            confirm_run=True,
            notificar_ejecucion=lambda fuente, metadata: eventos.append((fuente, dict(metadata))),
        )
        with (
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=ejecucion) as ejecutar,
            patch("scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs", return_value=ofertas) as normalizar,
        ):
            recibidas = AdaptadorInfoJobs().ejecutar(contexto)

        ejecutar.assert_called_once()
        self.assertEqual(ejecutar.call_args.kwargs["max_items"], 5)
        normalizar.assert_called_once()
        self.assertEqual(normalizar.call_args.args[0], ejecucion["records"])
        self.assertEqual(normalizar.call_args.args[1]["run_id"], "run-mock")
        self.assertTrue(normalizar.call_args.args[1]["captured_at"].endswith("Z"))
        self.assertEqual(recibidas, ofertas)
        self.assertEqual(eventos[0][0], "infojobs")
        self.assertEqual(eventos[0][1], {
            "run_id": "run-mock", "status": "SUCCEEDED", "records_count": 1
        })


if __name__ == "__main__":
    unittest.main()
