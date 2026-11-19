"""Pruebas de la integración del flujo con almacenamiento persistente."""

import copy
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.main import main
from scripts.ejecutar_infojobs import MAX_ITEMS, RUN_INPUT
from scripts.fuentes.apify import ApifyRunError
from scripts.fuentes.infojobs import InfoJobsDataError, normalizar_ofertas_infojobs
from scripts.exportar_excel import ExportacionExcelError
from scripts.persistir_ofertas import PersistenciaError
from scripts.servicios.busqueda import ResultadoBusqueda


PERFIL_BUSQUEDA_PRUEBA = {
    "location": "Madrid",
    "keywords": ["soporte N1", "helpdesk", "CAU", "Active Directory", "administrador de sistemas"],
    "max_results_per_source": 10,
}


def oferta(
    titulo: str = "Helpdesk",
    empresa: str = "Empresa Demo",
    ubicacion: str = "Madrid",
    url: str = "https://example.com/jobs/1",
    source: str = "portal-a",
    source_id: str = "1",
    modality: str = "Híbrido",
    description: str = "Soporte Windows",
) -> dict[str, str]:
    """Crea una oferta de prueba sin usar datos reales."""
    return {
        "company": empresa,
        "title": titulo,
        "location": ubicacion,
        "url": url,
        "source": source,
        "source_id": source_id,
        "modality": modality,
        "description": description,
        "published": datetime.now(timezone.utc).isoformat(),
    }


def configuracion(titulos: list[str] | None = None) -> dict[str, object]:
    """Devuelve preferencias de prueba para el filtrador."""
    return {
        "locations": ["Madrid"],
        "job_titles": titulos if titulos is not None else ["Helpdesk"],
        "technologies": ["Windows"],
        "modalities": ["Híbrido"],
        "minimum_score": 3,
        "max_experience_years": 2,
        "max_publication_age_days": None,
    }


class MainPersistenciaTests(unittest.TestCase):
    """Verifica qué ofertas se filtran en ejecuciones sucesivas."""

    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        registro = patch("scripts.servicios.busqueda.registrar_ejecucion")
        self.registrar_historial = registro.start()
        self.addCleanup(registro.stop)
        self.directorio = Path(self.temporal.name)
        self.ruta_ofertas = self.directorio / "ofertas.json"
        self.ruta_configuracion = self.directorio / "config.json"
        self.ruta_almacenamiento = self.directorio / "data" / "ofertas_detectadas.json"

    def escribir_json(self, ruta: Path, datos: object) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    def ejecutar(self, ofertas: list[dict[str, str]], config: object | None = None):
        self.escribir_json(self.ruta_ofertas, ofertas)
        self.escribir_json(
            self.ruta_configuracion,
            config if config is not None else configuracion(),
        )
        argumentos = ["--ofertas", str(self.ruta_ofertas)]
        argumentos.extend(["--configuracion", str(self.ruta_configuracion)])

        salida, errores = StringIO(), StringIO()
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio):
            with redirect_stdout(salida), redirect_stderr(errores):
                codigo = main(argumentos, ruta_almacenamiento=self.ruta_almacenamiento)
        return codigo, salida.getvalue(), errores.getvalue()

    def leer_almacenamiento(self) -> dict[str, object]:
        return json.loads(self.ruta_almacenamiento.read_text(encoding="utf-8"))

    @staticmethod
    def registro_infojobs(experiencia: str = "Al menos 1 año") -> dict[str, object]:
        return {
            "author": {"name": "Empresa Demo"},
            "title": "Helpdesk",
            "city": "Madrid",
            "province": {"value": "Madrid"},
            "link": "https://example.com/jobs/infojobs-1",
            "id": "infojobs-1",
            "published": "2026-11-17T09:00:00Z",
            "experienceMin": {"value": experiencia},
        }

    def estado_persistencia(self, nuevas: list[dict[str, object]]) -> dict[str, object]:
        momento = "2026-11-18T10:00:00+00:00"
        nuevas_con_metadatos = [
            {**oferta, "first_seen_at": momento, "last_seen_at": momento}
            for oferta in nuevas
        ]
        return {
            "nuevas_ofertas": nuevas,
            "ofertas_actualizadas": [],
            "nuevas_ofertas_con_metadatos": nuevas_con_metadatos,
            "ofertas_actualizadas_con_metadatos": [],
            "total_almacenado": len(nuevas),
            "posibles_duplicados": [],
            "ruta_almacenamiento": self.ruta_almacenamiento,
        }

    def ejecutar_apify_mock(self, respuesta: dict[str, object], *extras: str):
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.adaptador_infojobs.cargar_perfil_busqueda", return_value=PERFIL_BUSQUEDA_PRUEBA),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=respuesta) as ejecutar,
            patch("scripts.servicios.busqueda.persistir_ofertas", side_effect=lambda ofertas, ruta: self.estado_persistencia(ofertas)) as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(
                ["--source", "apify-infojobs", "--confirm-run", *extras],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )
        return codigo, salida.getvalue(), errores.getvalue(), ejecutar, persistir

    def test_fuente_json_sigue_siendola_predeterminada(self) -> None:
        codigo, salida, errores = self.ejecutar([oferta()])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Ofertas importadas: 1", salida)
        self.assertNotIn("Fuente: Apify", salida)

    def test_sin_argumentos_excel_no_invoca_el_exportador(self) -> None:
        self.escribir_json(self.ruta_ofertas, [oferta()])
        self.escribir_json(self.ruta_configuracion, configuracion())
        with (
            patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio),
            patch("scripts.servicios.busqueda.exportar_ofertas_excel") as exportador,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(
                ["--ofertas", str(self.ruta_ofertas), "--configuracion", str(self.ruta_configuracion)],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )
        self.assertEqual(codigo, 0)
        exportador.assert_not_called()

    def test_argumentos_excel_incompletos_se_rechazan_antes_del_procesamiento(self) -> None:
        for argumento, ruta in (
            ("--excel-original", self.directorio / "original.xlsx"),
            ("--excel-salida", self.directorio / "salida.xlsx"),
        ):
            with self.subTest(argumento=argumento):
                errores = StringIO()
                with (
                    patch("scripts.fuentes.entrada_json.cargar_ofertas") as cargar,
                    patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar,
                    patch("scripts.servicios.busqueda.persistir_ofertas") as persistir,
                    redirect_stderr(errores),
                ):
                    codigo = main([argumento, str(ruta)])
                self.assertEqual(codigo, 2)
                self.assertIn("deben proporcionarse juntos", errores.getvalue())
                cargar.assert_not_called()
                ejecutar.assert_not_called()
                persistir.assert_not_called()

    def test_exportacion_recibe_nuevas_actualizadas_y_todas_las_categorias(self) -> None:
        nueva = oferta(url="https://example.com/new")
        nueva_con_fechas = {
            **nueva,
            "first_seen_at": "2026-11-18T10:00:00+00:00",
            "last_seen_at": "2026-11-18T10:00:00+00:00",
        }
        actualizada = oferta(
            titulo="IT Support",
            url="https://example.com/updated",
            source_id="2",
        )
        actualizada_con_fechas = {
            **actualizada,
            "first_seen_at": "2026-11-10T10:00:00+00:00",
            "last_seen_at": "2026-11-18T10:00:00+00:00",
        }
        estado = self.estado_persistencia([nueva])
        estado.update(
            {
                "ofertas_actualizadas": [actualizada],
                "ofertas_actualizadas_con_metadatos": [actualizada_con_fechas],
                "total_almacenado": 2,
            }
        )
        resultado_consola = {"relevantes": [], "pendientes_revision": [], "descartadas": []}
        resultado_excel = {
            "relevantes": [{"oferta": nueva_con_fechas, "puntuacion": 5, "motivos": ["nueva"]}],
            "pendientes_revision": [
                {"oferta": actualizada_con_fechas, "puntuacion": 2, "motivos": ["revisar"]}
            ],
            "descartadas": [],
        }
        original = self.directorio / "original.xlsx"
        salida_excel = self.directorio / "salida.xlsx"
        self.escribir_json(self.ruta_ofertas, [nueva])
        self.escribir_json(self.ruta_configuracion, configuracion())

        with (
            patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio),
            patch("scripts.servicios.busqueda.persistir_ofertas", return_value=estado),
            patch(
                "scripts.servicios.busqueda.filtrar_ofertas",
                side_effect=(resultado_consola, resultado_excel),
            ) as filtrar,
            patch("scripts.servicios.busqueda.exportar_ofertas_excel", return_value={
                "ruta_salida": salida_excel,
                "nuevas": 1,
                "actualizadas": 1,
                "total_exportadas": 2,
            }) as exportador,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(
                [
                    "--ofertas", str(self.ruta_ofertas),
                    "--configuracion", str(self.ruta_configuracion),
                    "--excel-original", str(original),
                    "--excel-salida", str(salida_excel),
                ],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )

        self.assertEqual(codigo, 0)
        self.assertEqual(filtrar.call_count, 2)
        self.assertEqual(filtrar.call_args_list[0].args[0], [nueva])
        self.assertEqual(
            filtrar.call_args_list[1].args[0],
            [nueva_con_fechas, actualizada_con_fechas],
        )
        self.assertEqual(set(exportador.call_args.args[2]), {
            "relevantes", "pendientes_revision", "descartadas"
        })
        self.assertEqual(exportador.call_args.args[2], resultado_excel)
        self.assertEqual(exportador.call_args.args[0], original)
        self.assertEqual(exportador.call_args.args[1], salida_excel)

    def test_error_excel_informa_que_json_ya_se_persistio(self) -> None:
        nueva = oferta()
        estado = self.estado_persistencia([nueva])
        self.escribir_json(self.ruta_ofertas, [nueva])
        self.escribir_json(self.ruta_configuracion, configuracion())
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.persistir_ofertas", return_value=estado) as persistir,
            patch("scripts.servicios.busqueda.exportar_ofertas_excel", side_effect=ExportacionExcelError("fallo de prueba")),
            redirect_stdout(salida),
            redirect_stderr(errores),
        ):
            codigo = main(
                [
                    "--ofertas", str(self.ruta_ofertas),
                    "--configuracion", str(self.ruta_configuracion),
                    "--excel-original", str(self.directorio / "original.xlsx"),
                    "--excel-salida", str(self.directorio / "salida.xlsx"),
                ],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )
        self.assertEqual(codigo, 1)
        persistir.assert_called_once()
        self.assertIn("ya se guardaron en el almacenamiento JSON", errores.getvalue())
        self.assertIn("fallo de prueba", errores.getvalue())

    def test_primera_ejecucion_persiste_tambien_oferta_irrelevante(self) -> None:
        ofertas = [
            oferta(url="https://a.example/1"),
            oferta(
                url="https://b.example/2",
                source="portal-b",
                source_id="2",
            ),
            oferta(
                titulo="Diseñador gráfico",
                empresa="Otra Empresa",
                ubicacion="Barcelona",
                url="https://c.example/3",
                source="portal-c",
                source_id="3",
                modality="Presencial",
                description="Diseño gráfico",
            ),
        ]

        codigo, salida, errores = self.ejecutar(ofertas)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Ofertas importadas: 3", salida)
        self.assertIn("Nuevas ofertas: 3", salida)
        self.assertIn("Ofertas actualizadas: 0", salida)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Total almacenado: 3", salida)
        self.assertIn("Relevantes: 2", salida)
        self.assertIn("Descartadas: 1", salida)
        self.assertEqual(len(self.leer_almacenamiento()["offers"]), 3)

    def test_segunda_ejecucion_igual_no_presenta_ofertas_como_nuevas(self) -> None:
        lote = [oferta(), oferta(url="https://b.example/2", source="portal-b", source_id="2")]
        self.ejecutar(lote)

        codigo, salida, errores = self.ejecutar(lote)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 0", salida)
        self.assertIn("Ofertas actualizadas: 2", salida)
        self.assertIn("Relevantes: 0", salida)
        self.assertIn("Descartadas: 0", salida)

    def test_lote_mezclado_filtra_solo_la_oferta_nueva(self) -> None:
        conocida = oferta()
        self.ejecutar([conocida])
        nueva = oferta(
            titulo="IT Support",
            url="https://example.com/jobs/2",
            source_id="2",
        )

        codigo, salida, errores = self.ejecutar([conocida, nueva])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 1", salida)
        self.assertIn("Ofertas actualizadas: 1", salida)
        self.assertIn("Relevantes: 1", salida)
        self.assertIn("IT Support", salida)
        self.assertNotIn("1. Helpdesk", salida)

    def test_duplicados_entre_fuentes_se_filtran_una_sola_vez(self) -> None:
        primera = oferta()
        misma_url_otra_fuente = oferta(source="portal-b", source_id="202")

        codigo, salida, errores = self.ejecutar([primera, misma_url_otra_fuente])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 1", salida)
        self.assertIn("Relevantes: 1", salida)
        almacen = self.leer_almacenamiento()
        self.assertEqual(len(almacen["offers"]), 1)
        self.assertEqual(len(almacen["offers"][0]["detecciones"]), 2)

    def test_posibles_duplicados_se_guardan_por_separado_y_se_filtran(self) -> None:
        primera = oferta()
        posible = oferta(
            source="portal-b",
            source_id="202",
            url="https://portal-b.example/jobs/2",
        )

        codigo, salida, errores = self.ejecutar([primera, posible])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Nuevas ofertas: 2", salida)
        self.assertIn("Relevantes: 2", salida)
        self.assertEqual(len(self.leer_almacenamiento()["offers"]), 2)

    def test_usa_configuracion_personalizada(self) -> None:
        config_personalizada = {
            "locations": [],
            "job_titles": ["Otro puesto"],
            "technologies": [],
            "modalities": [],
            "minimum_score": 3,
            "max_experience_years": 2,
            "max_publication_age_days": None,
        }
        codigo, salida, errores = self.ejecutar([oferta()], config_personalizada)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Relevantes: 0", salida)
        self.assertIn("Descartadas: 1", salida)
        self.assertIn("Sin coincidencias con las preferencias", salida)

    def test_almacenamiento_corrupto_falla_sin_filtrar_ni_sobrescribir(self) -> None:
        self.ruta_almacenamiento.parent.mkdir(parents=True)
        contenido_corrupto = b"{ corrupto"
        self.ruta_almacenamiento.write_bytes(contenido_corrupto)

        codigo, salida, errores = self.ejecutar([oferta()])

        self.assertEqual(codigo, 1)
        self.assertIn("Fuente json: exito; ofertas=1", salida)
        self.assertNotIn("Relevantes:", salida)
        self.assertIn("JSON inválido", errores)
        self.assertEqual(self.ruta_almacenamiento.read_bytes(), contenido_corrupto)

    def test_no_repite_ofertas_antiguas_en_ejecuciones_posteriores(self) -> None:
        antigua = oferta()
        self.ejecutar([antigua])
        primera_repeticion = self.ejecutar([antigua])[1]
        segunda_repeticion = self.ejecutar([antigua])[1]

        self.assertIn("Nuevas ofertas: 0", primera_repeticion)
        self.assertIn("Relevantes: 0", primera_repeticion)
        self.assertIn("Nuevas ofertas: 0", segunda_repeticion)
        self.assertIn("Relevantes: 0", segunda_repeticion)

    def test_rutas_predeterminadas_sin_usar_almacenamiento_real(self) -> None:
        oferta_muestra = oferta()
        with (
            patch("scripts.fuentes.entrada_json.cargar_ofertas", return_value=[oferta_muestra]) as importar,
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()) as config,
            patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio),
        ):
            salida, errores = StringIO(), StringIO()
            with redirect_stdout(salida), redirect_stderr(errores):
                codigo = main([], ruta_almacenamiento=self.ruta_almacenamiento)

        ruta_entrada_predeterminada = (
            Path(__file__).resolve().parent.parent
            / "entrada"
            / "ofertas_demo.json"
        )
        importar.assert_called_once_with(ruta_entrada_predeterminada)
        config.assert_called_once_with(None)
        self.assertEqual(codigo, 0, errores.getvalue())
        self.assertTrue(self.ruta_almacenamiento.exists())

    def test_no_modifica_las_ofertas_originales(self) -> None:
        ofertas = [oferta(), oferta(source="portal-b", source_id="2", url="https://b.example/2")]
        copia = copy.deepcopy(ofertas)
        self.escribir_json(self.ruta_configuracion, configuracion())
        with patch("scripts.fuentes.entrada_json.cargar_ofertas", return_value=ofertas):
            with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio):
                salida, errores = StringIO(), StringIO()
                with redirect_stdout(salida), redirect_stderr(errores):
                    codigo = main(
                        ["--configuracion", str(self.ruta_configuracion)],
                        ruta_almacenamiento=self.ruta_almacenamiento,
                    )

        self.assertEqual(codigo, 0, errores.getvalue())
        self.assertEqual(ofertas, copia)

    def test_apify_sin_confirmacion_no_inicia_cliente_ni_ejecucion(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar,
            patch("scripts.servicios.busqueda.cargar_configuracion") as cargar_config,
            patch("scripts.servicios.busqueda.persistir_ofertas") as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(["--source", "apify-infojobs"])

        self.assertEqual(codigo, 2)
        self.assertIn("--confirm-run", errores.getvalue())
        ejecutar.assert_not_called()
        cargar_config.assert_not_called()
        persistir.assert_not_called()

    def test_multi_fuente_persiste_una_vez_el_lote_agregado(self) -> None:
        json_offer = oferta(url="https://json.example/jobs/1", source="JsonDemo", source_id="j-1")
        infojobs_offer = oferta(url="https://infojobs.example/jobs/2", source="InfoJobs", source_id="i-2")
        respuesta = {
            "run_id": "run-multi",
            "dataset_id": "dataset-multi",
            "status": "SUCCEEDED",
            "records": [{"fake": "record"}],
        }
        self.escribir_json(self.ruta_configuracion, configuracion())
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.entrada_json.cargar_ofertas", return_value=[json_offer]),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=respuesta),
            patch(
                "scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs",
                return_value=[infojobs_offer],
            ),
            patch(
                "scripts.servicios.busqueda.persistir_ofertas",
                side_effect=lambda ofertas, ruta: self.estado_persistencia(ofertas),
            ) as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(
                [
                    "--fuentes", "json,infojobs", "--confirm-run",
                    "--ofertas", str(self.ruta_ofertas),
                ],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )

        self.assertEqual(codigo, 0, errores.getvalue())
        persistir.assert_called_once()
        self.assertEqual(persistir.call_args.args[0], [json_offer, infojobs_offer])
        self.assertIn("Fuente json: exito", salida.getvalue())
        self.assertIn("Fuente infojobs: exito", salida.getvalue())
        self.assertIn("Ofertas importadas: 2", salida.getvalue())

    def test_fuente_fallida_no_impide_procesar_la_exitosa_y_devuelve_error(self) -> None:
        json_offer = oferta(url="https://json.example/jobs/1", source="JsonDemo", source_id="j-1")
        self.escribir_json(self.ruta_configuracion, configuracion())
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.entrada_json.cargar_ofertas", return_value=[json_offer]),
            patch(
                "scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs",
                side_effect=ApifyRunError("HTTP 403"),
            ),
            patch("scripts.servicios.busqueda.persistir_ofertas", side_effect=lambda ofertas, ruta: self.estado_persistencia(ofertas)) as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(
                ["--fuentes", "json,infojobs", "--confirm-run", "--ofertas", str(self.ruta_ofertas)],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )

        self.assertEqual(codigo, 1)
        persistir.assert_called_once_with([json_offer], self.ruta_almacenamiento)
        self.assertIn("Fuente json: exito", salida.getvalue())
        self.assertIn("Fuente infojobs: error", errores.getvalue())
        self.assertIn("HTTP 403", errores.getvalue())
        self.assertIn("Relevantes:", salida.getvalue())

    def test_si_todas_fallan_no_persiste_ni_filtra_ni_exporta(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch(
                "scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs",
                side_effect=ApifyRunError("HTTP 404"),
            ),
            patch("scripts.servicios.busqueda.persistir_ofertas") as persistir,
            patch("scripts.servicios.busqueda.filtrar_ofertas") as filtrar,
            patch("scripts.servicios.busqueda.exportar_ofertas_excel") as exportar,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(
                ["--fuentes", "infojobs", "--confirm-run"],
                ruta_almacenamiento=self.ruta_almacenamiento,
            )

        self.assertEqual(codigo, 1)
        persistir.assert_not_called()
        filtrar.assert_not_called()
        exportar.assert_not_called()
        self.assertIn("Fuente infojobs: error", errores.getvalue())
        self.assertIn("Todas las fuentes seleccionadas fallaron", errores.getvalue())
        self.assertEqual(salida.getvalue(), "")

    def test_confirmacion_de_infojobs_se_valida_antes_de_iniciar_json(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion") as cargar_config,
            patch("scripts.fuentes.entrada_json.cargar_ofertas") as cargar_json,
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(["--fuentes", "json,infojobs"])

        self.assertEqual(codigo, 2)
        self.assertIn("--confirm-run", errores.getvalue())
        cargar_config.assert_not_called()
        cargar_json.assert_not_called()
        ejecutar.assert_not_called()

    def test_rechaza_argumentos_fuente_ambiguos_o_ruta_json_no_aplicable(self) -> None:
        for argumentos in (
            ["--source", "json", "--fuentes", "json"],
            ["--fuentes", "infojobs", "--confirm-run", "--ofertas", str(self.ruta_ofertas)],
        ):
            with self.subTest(argumentos=argumentos):
                salida, errores = StringIO(), StringIO()
                with (
                    patch("scripts.servicios.busqueda.cargar_configuracion") as cargar_config,
                    patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as ejecutar,
                    redirect_stdout(salida), redirect_stderr(errores),
                ):
                    codigo = main(argumentos)
                self.assertEqual(codigo, 2)
                cargar_config.assert_not_called()
                ejecutar.assert_not_called()

    def test_apify_normaliza_persiste_y_filtra_con_el_limite_de_experiencia(self) -> None:
        registros = [self.registro_infojobs("Más de 5 años")]
        respuesta = {
            "run_id": "run-prueba-1",
            "dataset_id": "dataset-prueba-1",
            "status": "SUCCEEDED",
            "records": registros,
        }
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.adaptador_infojobs.cargar_perfil_busqueda", return_value=PERFIL_BUSQUEDA_PRUEBA),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=respuesta) as ejecutar,
            patch("scripts.servicios.busqueda.persistir_ofertas", side_effect=lambda ofertas, ruta: self.estado_persistencia(ofertas)) as persistir,
            patch("scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs", wraps=normalizar_ofertas_infojobs) as normalizar,
        ):
            salida, errores = StringIO(), StringIO()
            with redirect_stdout(salida), redirect_stderr(errores):
                codigo = main(
                    ["--source", "apify-infojobs", "--confirm-run"],
                    ruta_almacenamiento=self.ruta_almacenamiento,
                )

        self.assertEqual(codigo, 0, errores.getvalue())
        entrada_perfil = RUN_INPUT | {
            "query": "soporte N1", "maxItems": 10, "province": "madrid"
        }
        ejecutar.assert_called_once_with(entrada_perfil, max_items=10)
        self.assertEqual(RUN_INPUT["maxItems"], 5)
        normalizar.assert_called_once()
        argumentos_normalizador = normalizar.call_args.args
        metadatos = argumentos_normalizador[1]
        self.assertEqual(metadatos["run_id"], "run-prueba-1")
        self.assertTrue(metadatos["captured_at"].endswith("Z"))
        persistir.assert_called_once()
        ofertas_normalizadas = persistir.call_args.args[0]
        self.assertEqual(len(ofertas_normalizadas), 1)
        self.assertEqual(ofertas_normalizadas[0]["source_run_id"], "run-prueba-1")
        self.assertEqual(persistir.call_args.args[1], self.ruta_almacenamiento)
        self.assertIn("Fuente: Apify (InfoJobs)", salida.getvalue())
        self.assertIn("Run ID de Apify: run-prueba-1", salida.getvalue())
        self.assertIn("Estado de ejecución: SUCCEEDED", salida.getvalue())
        self.assertIn("procesamiento todavía está pendiente", salida.getvalue())
        self.assertIn("Registros recuperados: 1", salida.getvalue())
        self.assertIn("Ofertas normalizadas: 1", salida.getvalue())
        self.assertIn("Descartadas: 1", salida.getvalue())
        self.assertIn("experiencia", salida.getvalue().casefold())

    def test_apify_fallido_no_se_presenta_como_exitoso_ni_expone_secretos(self) -> None:
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", side_effect=ApifyRunError("HTTP 403")),
            patch("scripts.servicios.busqueda.persistir_ofertas") as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(["--source", "apify-infojobs", "--confirm-run"])

        self.assertEqual(codigo, 1)
        self.assertEqual(salida.getvalue(), "")
        self.assertIn("HTTP 403", errores.getvalue())
        self.assertNotIn("token", errores.getvalue().casefold())
        self.assertNotIn("SUCCEEDED", salida.getvalue())
        persistir.assert_not_called()

    def test_apify_sin_resultados_se_persiste_y_se_informa(self) -> None:
        respuesta = {
            "run_id": "run-vacio",
            "dataset_id": "dataset-vacio",
            "status": "SUCCEEDED",
            "records": [],
        }
        codigo, salida, errores, ejecutar, persistir = self.ejecutar_apify_mock(respuesta)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Registros recuperados: 0", salida)
        self.assertIn("Ofertas normalizadas: 0", salida)
        self.assertIn("cero resultados", salida)
        entrada_perfil = RUN_INPUT | {
            "query": "soporte N1", "maxItems": 10, "province": "madrid"
        }
        ejecutar.assert_called_once_with(entrada_perfil, max_items=10)
        self.assertEqual(persistir.call_args.args[0], [])

    def test_run_id_y_estado_siguen_visibles_si_falla_la_persistencia(self) -> None:
        respuesta = {
            "run_id": "run-persistencia-fallida",
            "dataset_id": "dataset-1",
            "status": "SUCCEEDED",
            "records": [],
        }
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=respuesta),
            patch("scripts.servicios.busqueda.persistir_ofertas", side_effect=PersistenciaError("Error de escritura")),
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(["--source", "apify-infojobs", "--confirm-run"])

        self.assertEqual(codigo, 1)
        self.assertIn("Run ID de Apify: run-persistencia-fallida", salida.getvalue())
        self.assertIn("Estado de ejecución: SUCCEEDED", salida.getvalue())
        self.assertIn("procesamiento todavía está pendiente", salida.getvalue())
        self.assertNotIn("Relevantes:", salida.getvalue())
        self.assertIn("Error al procesar ofertas", errores.getvalue())

    def test_run_id_sigue_visible_si_falla_la_normalizacion(self) -> None:
        respuesta = {
            "run_id": "run-normalizacion-fallida",
            "dataset_id": "dataset-1",
            "status": "SUCCEEDED",
            "records": [{}],
        }
        salida, errores = StringIO(), StringIO()
        with (
            patch("scripts.servicios.busqueda.cargar_configuracion", return_value=configuracion()),
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs", return_value=respuesta),
            patch("scripts.fuentes.adaptador_infojobs.normalizar_ofertas_infojobs", side_effect=InfoJobsDataError("Registro inválido")),
            patch("scripts.servicios.busqueda.persistir_ofertas") as persistir,
            redirect_stdout(salida), redirect_stderr(errores),
        ):
            codigo = main(["--source", "apify-infojobs", "--confirm-run"])

        self.assertEqual(codigo, 1)
        self.assertIn("Run ID de Apify: run-normalizacion-fallida", salida.getvalue())
        self.assertIn("Estado de ejecución: SUCCEEDED", salida.getvalue())
        self.assertIn("pendiente", salida.getvalue())
        persistir.assert_not_called()


    def test_cli_pasa_rutas_personalizadas_al_servicio(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(estado="exito", codigo_salida=0),
            ) as servicio,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main([
                "--ofertas", "entrada.json",
                "--configuracion", "preferencias.json",
                "--almacenamiento", "historial.json",
            ])

        self.assertEqual(codigo, 0)
        self.assertEqual(servicio.call_args.kwargs["ruta_ofertas"], Path("entrada.json"))
        self.assertEqual(servicio.call_args.kwargs["ruta_configuracion"], Path("preferencias.json"))
        self.assertEqual(servicio.call_args.kwargs["ruta_almacenamiento"], Path("historial.json"))

    def test_fallo_del_historial_se_informa_sin_cambiar_el_resultado(self) -> None:
        self.registrar_historial.side_effect = OSError("detalle interno")
        codigo, _, errores = self.ejecutar([oferta()])
        self.assertEqual(codigo, 0)
        self.assertIn("No se pudo registrar esta ejecución", errores)
        self.assertNotIn("detalle interno", errores)


class MainLinkedInSelectionTests(unittest.TestCase):
    def test_cli_puede_seleccionar_linkedin_y_no_lo_confirma_implicitamente(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(
                    estado="error", codigo_salida=2,
                    error="LinkedIn requiere confirmación explícita con --confirm-run.",
                ),
            ) as servicio,
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin") as ejecutar_actor,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "linkedin"])
        self.assertEqual(codigo, 2)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("linkedin",))
        self.assertFalse(servicio.call_args.kwargs["confirm_run"])
        ejecutar_actor.assert_not_called()

    def test_cli_reenvia_confirmacion_explicita_para_linkedin(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(estado="exito", codigo_salida=0),
            ) as servicio,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "linkedin", "--confirm-run"])
        self.assertEqual(codigo, 0)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("linkedin",))
        self.assertTrue(servicio.call_args.kwargs["confirm_run"])


class MainIndeedSelectionTests(unittest.TestCase):
    def test_indeed_se_selecciona_por_registro_y_requiere_confirmacion(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(
                    estado="error", codigo_salida=2,
                    error="Indeed requiere confirmación explícita con --confirm-run.",
                ),
            ) as servicio,
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed") as ejecutar_actor,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "indeed"])
        self.assertEqual(codigo, 2)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("indeed",))
        self.assertFalse(servicio.call_args.kwargs["confirm_run"])
        ejecutar_actor.assert_not_called()

    def test_indeed_confirmado_se_reenvia_al_servicio(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(estado="exito", codigo_salida=0),
            ) as servicio,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "indeed", "--confirm-run"])
        self.assertEqual(codigo, 0)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("indeed",))
        self.assertTrue(servicio.call_args.kwargs["confirm_run"])


class MainSpainJobsSelectionTests(unittest.TestCase):
    def test_cli_selecciona_spain_jobs_sin_ejecutar_si_falta_confirmacion(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(
                    estado="error", codigo_salida=2,
                    error="Spain Jobs Scraper requiere confirmación explícita con --confirm-run.",
                ),
            ) as servicio,
            patch("scripts.fuentes.adaptador_spain_jobs.ejecutar_actor_spain_jobs") as ejecutar,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "spain_jobs"])
        self.assertEqual(codigo, 2)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("spain_jobs",))
        self.assertFalse(servicio.call_args.kwargs["confirm_run"])
        ejecutar.assert_not_called()

    def test_cli_reenvia_confirmacion_explicita(self) -> None:
        with (
            patch(
                "scripts.main.ejecutar_busqueda",
                return_value=ResultadoBusqueda(estado="exito", codigo_salida=0),
            ) as servicio,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            codigo = main(["--fuentes", "spain_jobs", "--confirm-run"])
        self.assertEqual(codigo, 0)
        self.assertEqual(servicio.call_args.kwargs["fuentes"], ("spain_jobs",))
        self.assertTrue(servicio.call_args.kwargs["confirm_run"])


if __name__ == "__main__":
    unittest.main()
