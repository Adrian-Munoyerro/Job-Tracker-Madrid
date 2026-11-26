"""Pruebas de registro y adaptadores de fuentes sin llamadas externas."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.fuentes.adaptador_infojobs import AdaptadorInfoJobs
from scripts.fuentes.adaptador_tecnoempleo import AdaptadorTecnoempleo
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente
from scripts.fuentes.entrada_json import AdaptadorEntradaJson
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import (
    DefinicionFuente,
    ErrorRegistroFuentes,
    MAX_CONECTORES_EXTERNOS,
    REGISTRO_FUENTES,
    RegistroFuentes,
)


PERFIL_BUSQUEDA_PRUEBA = {
    "location": "Madrid",
    "keywords": ["soporte N1", "helpdesk", "CAU", "Active Directory", "administrador de sistemas"],
    "max_results_per_source": 10,
}


class RegistroFuentesTests(unittest.TestCase):
    @staticmethod
    def definicion(fuente_id: str) -> DefinicionFuente:
        return DefinicionFuente(
            fuente_id, fuente_id, lambda: object(), es_externa=True  # type: ignore[arg-type]
        )

    def test_registro_inicial_contiene_solo_fuentes_implementadas(self) -> None:
        self.assertEqual(
            REGISTRO_FUENTES.ids,
            ("json", "infojobs", "tecnoempleo", "linkedin", "indeed", "spain_jobs"),
        )
        infojobs = REGISTRO_FUENTES.obtener("infojobs")
        self.assertTrue(infojobs.requiere_confirmacion)
        self.assertTrue(infojobs.puede_tener_coste)
        tecnoempleo = REGISTRO_FUENTES.obtener("tecnoempleo")
        self.assertTrue(tecnoempleo.es_externa)
        self.assertTrue(tecnoempleo.requiere_confirmacion)
        self.assertTrue(tecnoempleo.puede_tener_coste)
        linkedin = REGISTRO_FUENTES.obtener("linkedin")
        self.assertTrue(linkedin.es_externa)
        self.assertTrue(linkedin.requiere_confirmacion)
        self.assertTrue(linkedin.puede_tener_coste)
        indeed = REGISTRO_FUENTES.obtener("indeed")
        self.assertTrue(indeed.es_externa)
        self.assertTrue(indeed.requiere_confirmacion)
        self.assertTrue(indeed.puede_tener_coste)
        spain_jobs = REGISTRO_FUENTES.obtener("spain_jobs")
        self.assertTrue(spain_jobs.es_externa)
        self.assertTrue(spain_jobs.requiere_confirmacion)
        self.assertTrue(spain_jobs.puede_tener_coste)
        self.assertFalse(REGISTRO_FUENTES.obtener("json").es_externa)

    def test_limite_de_cinco_fuentes(self) -> None:
        registro = RegistroFuentes(
            self.definicion(f"fuente-{indice}") for indice in range(MAX_CONECTORES_EXTERNOS)
        )
        self.assertEqual(len(registro.ids), MAX_CONECTORES_EXTERNOS)
        with self.assertRaisesRegex(ErrorRegistroFuentes, "máximo"):
            RegistroFuentes(
                self.definicion(f"fuente-{indice}")
                for indice in range(MAX_CONECTORES_EXTERNOS + 1)
            )

    def test_entrada_json_no_consume_cupo_de_conectores_externos(self) -> None:
        definiciones = [DefinicionFuente("json", "JSON", lambda: object())]
        definiciones.extend(
            self.definicion(f"externa-{indice}")
            for indice in range(MAX_CONECTORES_EXTERNOS)
        )
        registro = RegistroFuentes(definiciones)
        seleccion = registro.validar_seleccion(registro.ids)
        self.assertEqual(len(seleccion), 6)
        with self.assertRaisesRegex(ErrorRegistroFuentes, "conectores externos"):
            RegistroFuentes(
                definiciones + [self.definicion("externa-extra")]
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
            patch("scripts.fuentes.adaptador_infojobs.cargar_perfil_busqueda", return_value=PERFIL_BUSQUEDA_PRUEBA),
            patch("scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs", return_value=ofertas) as normalizar,
        ):
            recibidas = AdaptadorInfoJobs().ejecutar(contexto)

        ejecutar.assert_called_once()
        self.assertEqual(ejecutar.call_args.kwargs["max_items"], 10)
        self.assertEqual(ejecutar.call_args.args[0]["maxItems"], 10)
        self.assertEqual(ejecutar.call_args.args[0]["province"], "madrid")
        normalizar.assert_called_once()
        self.assertEqual(normalizar.call_args.args[0], ejecucion["records"])
        self.assertEqual(normalizar.call_args.args[1]["run_id"], "run-mock")
        self.assertTrue(normalizar.call_args.args[1]["captured_at"].endswith("Z"))
        self.assertEqual(recibidas, ofertas)
        self.assertEqual(eventos[0][0], "infojobs")
        self.assertEqual(eventos[0][1], {
            "run_id": "run-mock", "status": "SUCCEEDED", "records_count": 1
        })

    def test_limite_explicito_del_contexto_llega_al_input_y_al_ejecutor(self) -> None:
        ejecucion = {"run_id": "run-limit", "status": "SUCCEEDED", "records": []}
        with (
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=ejecucion) as ejecutar,
            patch("scripts.fuentes.adaptador_infojobs.cargar_perfil_busqueda", return_value=PERFIL_BUSQUEDA_PRUEBA),
            patch("scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs", return_value=[]),
        ):
            AdaptadorInfoJobs().ejecutar(ContextoFuente(confirm_run=True, max_results_per_source=5))
        self.assertEqual(ejecutar.call_args.args[0]["maxItems"], 5)
        self.assertEqual(ejecutar.call_args.kwargs["max_items"], 5)


class AdaptadorTecnoempleoTests(unittest.TestCase):
    @staticmethod
    def cargar_fixture() -> list[dict[str, object]]:
        ruta = Path(__file__).parent / "fixtures" / "tecnoempleo.json"
        return [json.loads(ruta.read_text(encoding="utf-8"))]

    def test_exige_confirmacion_antes_de_leer_configuracion_o_ejecutar(self) -> None:
        with (
            patch("scripts.fuentes.adaptador_tecnoempleo.cargar_configuracion_tecnoempleo") as cargar,
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as ejecutar,
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "--confirm-run"):
                AdaptadorTecnoempleo().ejecutar(ContextoFuente())
        cargar.assert_not_called()
        ejecutar.assert_not_called()

    def test_configura_limite_normaliza_y_notifica_la_ejecucion(self) -> None:
        from scripts.fuentes.configuracion_tecnoempleo import cargar_configuracion_tecnoempleo

        config = cargar_configuracion_tecnoempleo(
            Path(__file__).resolve().parents[1] / "config" / "tecnoempleo.example.json"
        )
        ejecucion = {
            "run_id": "run-tecno-mock", "dataset_id": "dataset-tecno-mock",
            "status": "SUCCEEDED", "records": self.cargar_fixture(),
        }
        eventos: list[tuple[str, dict[str, object]]] = []
        contexto = ContextoFuente(
            confirm_run=True,
            notificar_ejecucion=lambda fuente, metadata: eventos.append((fuente, dict(metadata))),
        )
        with (
            patch("scripts.fuentes.adaptador_tecnoempleo.cargar_configuracion_tecnoempleo", return_value=config),
            patch("scripts.fuentes.adaptador_tecnoempleo.cargar_perfil_busqueda", return_value=PERFIL_BUSQUEDA_PRUEBA),
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo", return_value=ejecucion) as ejecutar,
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar_infojobs,
        ):
            ofertas = AdaptadorTecnoempleo().ejecutar(contexto)

        ejecutar.assert_called_once_with(
            {
                "professionalSkill": "Soporte Técnico",
                "includeDetails": True,
                "descriptionMaxLength": 3000,
                "startUrls": [
                    "https://www.tecnoempleo.com/busqueda-empleo.php?te=soporte+N1&prov=Madrid",
                    "https://www.tecnoempleo.com/busqueda-empleo.php?te=helpdesk&prov=Madrid",
                    "https://www.tecnoempleo.com/busqueda-empleo.php?te=CAU&prov=Madrid",
                    "https://www.tecnoempleo.com/busqueda-empleo.php?te=Active+Directory&prov=Madrid",
                    "https://www.tecnoempleo.com/busqueda-empleo.php?te=administrador+de+sistemas&prov=Madrid",
                ],
                "maxResults": 10,
            },
            max_items=10,
        )
        ejecutar_infojobs.assert_not_called()
        self.assertEqual(ofertas[0]["source"], "tecnoempleo")
        self.assertEqual(ofertas[0]["source_run_id"], "run-tecno-mock")
        self.assertEqual(eventos[0][0], "tecnoempleo")
        self.assertEqual(eventos[0][1]["records_count"], 1)
        self.assertTrue(ofertas[0]["captured_at"].endswith("Z"))

    def test_fallo_de_ejecucion_se_convierte_en_error_de_fuente(self) -> None:
        from scripts.fuentes.apify import ApifyRunError

        with (
            patch("scripts.fuentes.adaptador_tecnoempleo.cargar_configuracion_tecnoempleo", return_value={
                "professionalSkill": "Soporte Técnico", "includeDetails": True,
                "descriptionMaxLength": 3000,
            }),
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo", side_effect=ApifyRunError("Permisos insuficientes (HTTP 403).")),
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "Permisos insuficientes"):
                AdaptadorTecnoempleo().ejecutar(ContextoFuente(confirm_run=True))

    def test_orquestador_ejecuta_tecnoempleo_seleccionado_sin_activar_infojobs(self) -> None:
        ejecucion = {
            "run_id": "run-tecno-mock", "status": "SUCCEEDED",
            "records": self.cargar_fixture(),
        }
        with (
            patch("scripts.fuentes.adaptador_tecnoempleo.cargar_configuracion_tecnoempleo", return_value={
                "professionalSkill": "Soporte Técnico", "includeDetails": True,
                "descriptionMaxLength": 3000,
            }),
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo", return_value=ejecucion),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar_infojobs,
        ):
            resultado = orquestar_fuentes(
                ("tecnoempleo",), ContextoFuente(confirm_run=True)
            )
        self.assertEqual([fuente.fuente_id for fuente in resultado.fuentes], ["tecnoempleo"])
        self.assertEqual(len(resultado.ofertas), 1)
        ejecutar_infojobs.assert_not_called()

    def test_orquestador_rechaza_tecnoempleo_sin_confirmacion(self) -> None:
        with patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as ejecutar:
            with self.assertRaisesRegex(ValueError, "--confirm-run"):
                orquestar_fuentes(("tecnoempleo",), ContextoFuente())
        ejecutar.assert_not_called()


class AdaptadorLinkedInTests(unittest.TestCase):
    def test_fallo_al_cargar_perfil_incluye_fase_sin_mensaje_original(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn
        from scripts.perfil_busqueda import PerfilBusquedaError

        with (
            patch(
                "scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda",
                side_effect=PerfilBusquedaError("detalle privado"),
            ),
        ):
            with self.assertRaises(ErrorAdaptadorFuente) as error:
                AdaptadorLinkedIn().ejecutar(ContextoFuente(confirm_run=True))
        self.assertEqual(error.exception.diagnostico.fase, "profile_load")
        self.assertNotIn("detalle privado", str(error.exception))

    def test_fallo_al_cargar_configuracion_especifica_incluye_fase(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn
        from scripts.fuentes.configuracion_linkedin import ConfiguracionLinkedInError

        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda", return_value={
                "location": "Madrid", "keywords": ["soporte"], "max_results_per_source": 1,
            }),
            patch(
                "scripts.fuentes.adaptador_linkedin.cargar_configuracion_linkedin",
                side_effect=ConfiguracionLinkedInError("dato local privado"),
            ),
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin") as ejecutar,
        ):
            with self.assertRaises(ErrorAdaptadorFuente) as error:
                AdaptadorLinkedIn().ejecutar(ContextoFuente(confirm_run=True))
        self.assertEqual(error.exception.diagnostico.fase, "source_config")
        self.assertNotIn("dato local privado", str(error.exception))
        ejecutar.assert_not_called()

    def test_fallo_al_normalizar_conserva_run_id_en_diagnostico(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn

        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda", return_value={
                "location": "Madrid", "keywords": ["soporte"], "max_results_per_source": 1,
            }),
            patch("scripts.fuentes.adaptador_linkedin.cargar_configuracion_linkedin", return_value={
                "datePosted": "r604800",
            }),
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin", return_value={
                "run_id": "linkedin-run-123", "status": "SUCCEEDED", "records": [{"id": "bad"}],
            }),
        ):
            with self.assertRaises(ErrorAdaptadorFuente) as error:
                AdaptadorLinkedIn().ejecutar(ContextoFuente(confirm_run=True))
        self.assertEqual(error.exception.diagnostico.fase, "result_normalization")
        self.assertEqual(error.exception.diagnostico.run_id, "linkedin-run-123")

    def test_requiere_confirmacion_antes_de_cargar_o_ejecutar(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn

        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda") as perfil,
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin") as ejecutar,
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "--confirm-run"):
                AdaptadorLinkedIn().ejecutar(ContextoFuente())
        perfil.assert_not_called()
        ejecutar.assert_not_called()

    def test_traduce_perfil_y_ejecuta_solo_linkedin(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn
        from scripts.fuentes.configuracion_linkedin import cargar_configuracion_linkedin

        perfil = PERFIL_BUSQUEDA_PRUEBA
        opciones = cargar_configuracion_linkedin()
        ejecucion = {"run_id": "li-run", "status": "SUCCEEDED", "records": []}
        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda", return_value=perfil),
            patch("scripts.fuentes.adaptador_linkedin.cargar_configuracion_linkedin", return_value=opciones),
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin", return_value=ejecucion) as ejecutar,
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as otro_actor,
        ):
            recibidas = AdaptadorLinkedIn().ejecutar(ContextoFuente(confirm_run=True))
        ejecutar.assert_called_once()
        self.assertEqual(ejecutar.call_args.kwargs["max_items"], 10)
        self.assertEqual(ejecutar.call_args.args[0], {
            "keywords": perfil["keywords"][0],
            "location": "Madrid",
            "datePosted": "pastWeek",
            "limitPerSource": 10,
            "autoConvertToAiSearch": True,
        })
        self.assertIsInstance(ejecutar.call_args.args[0]["keywords"], str)
        self.assertTrue(ejecutar.call_args.args[0]["keywords"].strip())
        self.assertEqual(recibidas, [])
        otro_actor.assert_not_called()

    def test_fallo_apify_se_convierte_en_error_de_fuente_sanitizado(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn
        from scripts.fuentes.apify import ApifyRunError

        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda", return_value={
                "location": "Madrid", "keywords": ["soporte"], "max_results_per_source": 10,
            }),
            patch("scripts.fuentes.adaptador_linkedin.cargar_configuracion_linkedin", return_value={
                "datePosted": "r604800", "autoConvertToAiSearch": True,
            }),
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin", side_effect=ApifyRunError("Permisos insuficientes (HTTP 403).")),
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "Permisos insuficientes"):
                AdaptadorLinkedIn().ejecutar(ContextoFuente(confirm_run=True))

    def test_orquestador_linkedin_no_ejecuta_los_otros_actores(self) -> None:
        from scripts.fuentes.adaptador_linkedin import AdaptadorLinkedIn

        with (
            patch("scripts.fuentes.adaptador_linkedin.cargar_perfil_busqueda", return_value={
                "location": "Madrid", "keywords": ["soporte"], "max_results_per_source": 10,
            }),
            patch("scripts.fuentes.adaptador_linkedin.cargar_configuracion_linkedin", return_value={
                "datePosted": "r604800",
            }),
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin", return_value={
                "run_id": "mock-run", "status": "SUCCEEDED", "records": [],
            }) as linkedin,
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as infojobs,
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as tecno,
        ):
            resultado = orquestar_fuentes(("linkedin",), ContextoFuente(confirm_run=True))
        self.assertEqual([item.fuente_id for item in resultado.fuentes], ["linkedin"])
        linkedin.assert_called_once()
        infojobs.assert_not_called()
        tecno.assert_not_called()


if __name__ == "__main__":
    unittest.main()
