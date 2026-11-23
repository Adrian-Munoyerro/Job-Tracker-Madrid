"""Pruebas del orquestador multi-fuente con adaptadores controlados."""

import unittest
from unittest.mock import patch

from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente
from scripts.fuentes.diagnosticos import diagnosticar_excepcion
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import DefinicionFuente, ErrorRegistroFuentes, RegistroFuentes


def oferta_prueba(source_id: str) -> dict[str, str]:
    return {
        "company": "Empresa ficticia",
        "title": "Helpdesk",
        "location": "Madrid",
        "url": f"https://example.invalid/job/{source_id}",
        "source": "Fuente de prueba",
        "source_id": source_id,
    }


class AdaptadorFalso:
    def __init__(self, resultado=None, error: Exception | None = None) -> None:
        self.resultado = resultado if resultado is not None else []
        self.error = error
        self.llamadas = 0

    def ejecutar(self, contexto: ContextoFuente):
        self.llamadas += 1
        if self.error:
            raise self.error
        return self.resultado


class OrquestadorFuentesTests(unittest.TestCase):
    def test_notifica_diagnostico_estructurado_al_fallar_una_fuente(self) -> None:
        error_original = RuntimeError("token=privado; cabecera Authorization=privada")
        error_original.status_code = 502  # type: ignore[attr-defined]
        diagnostico = diagnosticar_excepcion(
            error_original, "actor_call", run_id="run-safe-123"
        )
        adapter = AdaptadorFalso(
            error=ErrorAdaptadorFuente("Error controlado", diagnostico=diagnostico)
        )
        recibidos = []
        registro = RegistroFuentes((DefinicionFuente("linkedin", "LinkedIn", lambda: adapter),))

        resultado = orquestar_fuentes(
            ("linkedin",), ContextoFuente(notificar_error=lambda fuente, dato: recibidos.append((fuente, dato))), registro
        )

        self.assertEqual(resultado.fuentes[0].estado, "error")
        self.assertEqual(recibidos, [("linkedin", diagnostico)])

    def test_ejecuta_unicamente_las_fuentes_seleccionadas_en_orden(self) -> None:
        creados: list[str] = []
        adapters = {key: AdaptadorFalso([oferta_prueba(key)]) for key in ("a", "b", "c")}

        def fabrica(key: str):
            def crear():
                creados.append(key)
                return adapters[key]
            return crear

        registro = RegistroFuentes(
            DefinicionFuente(key, key, fabrica(key)) for key in adapters
        )
        resultado = orquestar_fuentes(("c", "a"), ContextoFuente(), registro)

        self.assertEqual(creados, ["c", "a"])
        self.assertEqual([r.fuente_id for r in resultado.fuentes], ["c", "a"])
        self.assertEqual([o["source_id"] for o in resultado.ofertas], ["c", "a"])
        self.assertFalse(resultado.tiene_errores)

    def test_una_fuente_fallida_no_impide_agregar_las_ofertas_de_otra(self) -> None:
        fallida = AdaptadorFalso(error=ErrorAdaptadorFuente("Fallo controlado"))
        correcta = AdaptadorFalso([oferta_prueba("ok")])
        registro = RegistroFuentes((
            DefinicionFuente("fallida", "Fuente fallida", lambda: fallida),
            DefinicionFuente("correcta", "Fuente correcta", lambda: correcta),
        ))

        resultado = orquestar_fuentes(("fallida", "correcta"), ContextoFuente(), registro)

        self.assertEqual(resultado.ofertas, [oferta_prueba("ok")])
        self.assertEqual([r.estado for r in resultado.fuentes], ["error", "exito"])
        self.assertEqual(resultado.fuentes[0].error, "Fallo controlado")
        self.assertTrue(resultado.tiene_errores)
        self.assertEqual(resultado.fuentes_exitosas, 1)

    def test_error_no_controlado_se_sanitiza(self) -> None:
        adapter = AdaptadorFalso(error=RuntimeError("respuesta privada token=secreto"))
        registro = RegistroFuentes((DefinicionFuente("a", "A", lambda: adapter),))

        resultado = orquestar_fuentes(("a",), ContextoFuente(), registro)

        self.assertEqual(resultado.fuentes[0].estado, "error")
        self.assertEqual(resultado.fuentes[0].error, "Error interno al ejecutar el adaptador.")
        self.assertNotIn("secreto", resultado.fuentes[0].error or "")

    def test_fallo_de_todas_las_fuentes_no_devuelve_ofertas(self) -> None:
        primero = AdaptadorFalso(error=ErrorAdaptadorFuente("Error A"))
        segundo = AdaptadorFalso(error=ErrorAdaptadorFuente("Error B"))
        registro = RegistroFuentes((
            DefinicionFuente("a", "A", lambda: primero),
            DefinicionFuente("b", "B", lambda: segundo),
        ))

        resultado = orquestar_fuentes(("a", "b"), ContextoFuente(), registro)

        self.assertEqual(resultado.ofertas, [])
        self.assertEqual(resultado.fuentes_exitosas, 0)
        self.assertTrue(resultado.tiene_errores)

    def test_confirma_todas_las_fuentes_potencialmente_facturables_antes_de_crearlas(self) -> None:
        creada: list[bool] = []
        registro = RegistroFuentes((
            DefinicionFuente("json", "JSON", lambda: AdaptadorFalso()),
            DefinicionFuente(
                "pago", "Fuente de pago", lambda: creada.append(True),
                requiere_confirmacion=True, puede_tener_coste=True,
            ),
        ))

        with self.assertRaisesRegex(ErrorRegistroFuentes, "--confirm-run"):
            orquestar_fuentes(("json", "pago"), ContextoFuente(), registro)
        self.assertEqual(creada, [])

    def test_resultados_incluyen_conteos_y_duracion_por_fuente(self) -> None:
        adapter = AdaptadorFalso([oferta_prueba("1"), oferta_prueba("2")])
        registro = RegistroFuentes((DefinicionFuente("a", "A", lambda: adapter),))
        with patch("scripts.fuentes.orquestador.perf_counter", side_effect=(1.0, 1.35)):
            resultado = orquestar_fuentes(("a",), ContextoFuente(), registro)

        self.assertEqual(resultado.fuentes[0].cantidad, 2)
        self.assertAlmostEqual(resultado.fuentes[0].duracion_segundos, 0.35)

    def test_adaptador_con_salida_no_valida_se_marca_como_error(self) -> None:
        adapter = AdaptadorFalso(resultado={"not": "a list"})
        registro = RegistroFuentes((DefinicionFuente("a", "A", lambda: adapter),))

        resultado = orquestar_fuentes(("a",), ContextoFuente(), registro)

        self.assertEqual(resultado.fuentes[0].estado, "error")
        self.assertEqual(resultado.fuentes[0].cantidad, 0)
        self.assertIn("formato no válido", resultado.fuentes[0].error or "")


if __name__ == "__main__":
    unittest.main()
