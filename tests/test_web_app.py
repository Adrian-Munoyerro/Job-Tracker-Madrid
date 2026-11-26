"""Pruebas de la capa web sin levantar NiceGUI ni contactar fuentes externas."""

import asyncio
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from scripts.web import app as web_app
from scripts.historial_ejecuciones import consultar_ejecuciones, registrar_ejecucion
from scripts.fuentes.diagnosticos import diagnosticar_excepcion


def resultado_busqueda(
    estado="exito", *, imported=None, error=None, error_historial=None,
    fuentes=None, run_id=None,
):
    return SimpleNamespace(
        estado=estado,
        codigo_salida=0 if estado == "exito" else 1,
        error=error,
        error_historial=error_historial,
        ofertas_importadas=imported or [],
        nuevas_ofertas=[{"title": "nueva"}],
        ofertas_actualizadas=[],
        resultados_fuentes=fuentes or [],
        metadatos_ejecucion={"infojobs": {"run_id": run_id}} if run_id else {},
    )


class ComponenteUiFalso:
    """Componente mínimo para probar el renderizado sin levantar NiceGUI."""

    def __init__(self, texto="", value=None, **kwargs):
        self.text = str(texto)
        self.value = value
        self.kwargs = kwargs
        self.class_calls = []
        self.slots = []
        self.callback_click = kwargs.get("on_click")
        self.callback_cambio = None
        self.disabled = False
        self.visible = True
        self.answer = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def __await__(self):
        async def esperar():
            return self.answer
        return esperar().__await__()

    def classes(self, *args, **kwargs):
        self.class_calls.append((args, kwargs))
        return self

    def props(self, *_args, **_kwargs):
        return self

    def set_text(self, texto):
        self.text = texto
        return self

    def set_value(self, value):
        self.value = value
        return self

    def set_visibility(self, visible):
        self.visible = visible

    def clear(self):
        self.slots.clear()

    def on_value_change(self, callback):
        self.callback_cambio = callback
        return self

    def on_click(self, callback):
        self.callback_click = callback
        return self

    def disable(self):
        self.disabled = True

    def enable(self):
        self.disabled = False

    def submit(self, answer):
        self.answer = answer


@contextmanager
def pagina_historial_falsa(ejecuciones):
    """Renderiza Historial con componentes simulados y sin consultar almacenamiento real."""
    etiquetas = []
    botones = []

    def componente(*args, **kwargs):
        texto = args[0] if args else ""
        return ComponenteUiFalso(texto, **kwargs)

    def crear_etiqueta(*args, **kwargs):
        item = componente(*args, **kwargs)
        etiquetas.append(item)
        return item

    def crear_boton(*args, **kwargs):
        item = componente(*args, **kwargs)
        botones.append(item)
        return item

    with (
        patch.object(web_app, "construir_modelo_historial", return_value={"executions": ejecuciones}),
        patch.object(web_app.ui, "element", side_effect=componente),
        patch.object(web_app.ui, "row", side_effect=componente),
        patch.object(web_app.ui, "column", side_effect=componente),
        patch.object(web_app.ui, "label", side_effect=crear_etiqueta),
        patch.object(web_app.ui, "button", side_effect=crear_boton),
    ):
        web_app._render_historial()
        yield {"labels": etiquetas, "buttons": botones}


@contextmanager
def pagina_fuentes_falsa(*, rutas_excel=None, respuesta_busqueda=None):
    """Renderiza Fuentes con todos los accesos de escritura/ejecución simulados."""
    controles = {
        "elementos": [], "labels": [], "checkboxes": [], "botones": [],
        "inputs": [], "spinners": [], "selects": [],
    }

    def guardar(lista, componente):
        lista.append(componente)
        return componente

    def crear_componente(*args, **kwargs):
        texto = args[0] if args else ""
        return ComponenteUiFalso(texto, **kwargs)

    def crear_label(*args, **kwargs):
        return guardar(controles["labels"], crear_componente(*args, **kwargs))

    def crear_checkbox(*args, **kwargs):
        return guardar(controles["checkboxes"], crear_componente(*args, **kwargs))

    def crear_boton(*args, **kwargs):
        return guardar(controles["botones"], crear_componente(*args, **kwargs))

    def crear_input(*args, **kwargs):
        return guardar(controles["inputs"], crear_componente(*args, **kwargs))

    def crear_select(*args, **kwargs):
        return guardar(controles["selects"], crear_componente(*args, **kwargs))

    respuesta = respuesta_busqueda or {"estado": "error", "mensaje": "resultado simulado"}
    with ExitStack() as stack:
        for nombre in ("element", "row", "column", "card"):
            stack.enter_context(
                patch.object(
                    web_app.ui, nombre,
                    side_effect=lambda *_args, **_kwargs: guardar(controles["elementos"], ComponenteUiFalso()),
                )
            )
        stack.enter_context(patch.object(web_app.ui, "label", side_effect=crear_label))
        stack.enter_context(patch.object(web_app.ui, "checkbox", side_effect=crear_checkbox))
        stack.enter_context(patch.object(web_app.ui, "button", side_effect=crear_boton))
        stack.enter_context(patch.object(web_app.ui, "input", side_effect=crear_input))
        stack.enter_context(patch.object(web_app.ui, "select", side_effect=crear_select))
        stack.enter_context(
            patch.object(
                web_app.ui, "spinner",
                side_effect=lambda *_args, **_kwargs: guardar(controles["spinners"], ComponenteUiFalso()),
            )
        )
        dialog = ComponenteUiFalso()
        stack.enter_context(patch.object(web_app.ui, "dialog", return_value=dialog))
        stack.enter_context(patch.object(web_app.ui, "notify"))
        stack.enter_context(patch.object(web_app.ui.navigate, "to"))
        stack.enter_context(
            patch.object(
                web_app, "cargar_perfil_busqueda",
                return_value={"location": "Madrid", "keywords": ["término privado"], "max_results_per_source": 4},
            )
        )
        guardar_limite = stack.enter_context(patch.object(web_app, "guardar_limite_resultados"))
        stack.enter_context(
            patch.object(
                web_app, "cargar_configuracion_excel",
                return_value=rutas_excel or {"original": None, "salida": None},
            )
        )
        guardar_excel = stack.enter_context(patch.object(web_app, "guardar_configuracion_excel"))
        ejecutar = stack.enter_context(
            patch.object(web_app, "ejecutar_busqueda_desde_ui", new_callable=AsyncMock, return_value=respuesta)
        )
        stack.enter_context(patch.object(web_app, "_notificar_resultado_busqueda"))
        stack.enter_context(patch.object(
            web_app, "obtener_estado_credencial_apify",
            return_value=SimpleNamespace(
                configurada=False, origen=None, almacen_seguro_disponible=True
            ),
        ))
        guardar_token = stack.enter_context(patch.object(web_app, "guardar_token_apify"))
        eliminar_token = stack.enter_context(patch.object(web_app, "eliminar_token_apify"))

        async def io_bound_simulado(funcion, *args):
            return funcion(*args)

        stack.enter_context(patch.object(web_app.run, "io_bound", side_effect=io_bound_simulado))
        web_app._render_fuentes()
        botones = {boton.text: boton for boton in controles["botones"]}
        entradas = {entrada.text: entrada for entrada in controles["inputs"]}
        checkboxes = dict(zip(web_app.REGISTRO_FUENTES.ids, controles["checkboxes"]))
        estados = [
            etiqueta for etiqueta in controles["labels"]
            if any("sources-selection-state" in str(classes) for classes, _ in etiqueta.class_calls)
        ]
        estado_general = next(
            etiqueta for etiqueta in controles["labels"]
            if any("sources-search-status" in str(classes) for classes, _ in etiqueta.class_calls)
        )
        resumen = next(
            etiqueta for etiqueta in controles["labels"]
            if any("sources-selection-summary" in str(classes) for classes, _ in etiqueta.class_calls)
        )
        yield {
            **controles, "dialog": dialog, "botones_por_texto": botones,
            "inputs_por_texto": entradas, "checkboxes_por_id": checkboxes,
            "estados_seleccion": estados, "estado_general": estado_general,
            "resumen": resumen, "guardar_excel": guardar_excel, "ejecutar": ejecutar,
            "guardar_token": guardar_token, "eliminar_token": eliminar_token,
            "guardar_limite": guardar_limite,
            "selector_limite": controles["selects"][0],
        }


class WebDataTests(unittest.TestCase):
    def test_demo_requiere_una_opcion_explicita_y_es_identificable(self):
        modelo = web_app.construir_modelo_dashboard(demo=True)
        self.assertTrue(modelo["is_demo"])
        self.assertIn("ficticios", modelo["notice"])

    def test_duracion_de_ejecucion_demo_ausente_y_duracion_numerica(self):
        modelo = web_app.construir_modelo_dashboard(demo=True)
        # Los ejemplos no declaran tiempos reales ni necesitan incluir duration.
        self.assertNotIn("duration", modelo["runs"][0])
        self.assertEqual(
            web_app._formatear_duracion(modelo["runs"][0].get("duration")),
            "Duración no disponible",
        )
        self.assertEqual(web_app._formatear_duracion(2.345), "2.3 s")

    def test_duracion_nula_se_muestra_como_no_disponible(self):
        self.assertEqual(web_app._formatear_duracion(None), "Duración no disponible")

    def test_dashboard_real_usa_datos_consultados_y_clasificacion_actual(self):
        ofertas = [{"title": "Helpdesk", "company": "Empresa", "location": "Madrid", "source": "json"}]
        clasificacion = {
            "relevantes": [{"oferta": ofertas[0], "puntuacion": 5, "motivos": []}],
            "pendientes_revision": [],
            "descartadas": [],
        }
        with (
            patch.object(web_app, "consultar_ofertas", return_value=ofertas),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value=clasificacion),
        ):
            modelo = web_app.construir_modelo_dashboard()
        metricas = {item["label"]: item["value"] for item in modelo["metrics"]}
        self.assertEqual(metricas["Ofertas detectadas"], "1")
        self.assertEqual(metricas["Ofertas relevantes"], "1")
        self.assertEqual(modelo["offers"][0]["score"], 5)
        self.assertFalse(modelo["is_demo"])

    def test_dashboard_conserva_ofertas_fuentes_y_ultimas_ejecuciones(self):
        oferta = {
            "source_id": "oferta-1", "title": "Técnico de soporte",
            "company": "Empresa de prueba", "location": "Madrid",
            "modality": "Híbrido", "source": "infojobs",
        }
        ejecucion = {
            "execution_id": "run-1", "started_at": "2026-11-24T10:00:00+00:00",
            "status": "success", "offers_obtained": 2, "duration_seconds": 3.5,
            "selected_sources": ["infojobs"],
            "source_results": [{
                "name": "InfoJobs", "status": "success", "offer_count": 2,
                "duration_seconds": 3.0, "error": None,
            }],
        }
        clasificacion = {
            "relevantes": [{"oferta": oferta, "puntuacion": 6, "motivos": []}],
            "pendientes_revision": [], "descartadas": [],
        }
        with (
            patch.object(web_app, "consultar_ofertas", return_value=[oferta]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[ejecucion]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value=clasificacion),
        ):
            modelo = web_app.construir_modelo_dashboard()

        self.assertEqual(modelo["offers"][0]["title"], oferta["title"])
        self.assertEqual(modelo["offers"][0]["score"], 6)
        self.assertEqual(modelo["offers"][0]["source"], "infojobs")
        self.assertEqual(
            {fuente["name"] for fuente in modelo["sources"]},
            {fuente.nombre for fuente in web_app.obtener_fuentes_disponibles()},
        )
        self.assertEqual(len(modelo["runs"]), 1)
        self.assertEqual(modelo["runs"][0]["source"], "infojobs")
        self.assertEqual(modelo["runs"][0]["state"], "success")
        self.assertEqual(modelo["runs"][0]["count"], 2)
        self.assertEqual(modelo["runs"][0]["sources"][0]["name"], "InfoJobs")

    def test_columnas_dashboard_conservan_datos_y_orden(self):
        columnas = web_app._columnas_ofertas()
        self.assertEqual(
            [columna["field"] for columna in columnas],
            ["title", "company", "location", "modality", "source", "score"],
        )
        self.assertEqual(len(columnas), 6)
        self.assertTrue(all("label" in columna for columna in columnas))

    def test_dashboard_conserva_enlaces_y_acciones_de_navegacion(self):
        ofertas = [{"id": "1", "title": "Puesto"}]
        modelo = {
            "is_demo": False, "notice": "Datos locales", "metrics": [],
            "offers": ofertas, "sources": [], "runs": [],
        }
        with (
            patch.object(web_app, "construir_modelo_dashboard", return_value=modelo),
            patch.object(web_app, "_mostrar_tabla") as mostrar_tabla,
            patch.object(web_app, "_sidebar"),
            patch.object(web_app.ui, "add_head_html"),
            patch.object(web_app.ui, "element", return_value=MagicMock()),
            patch.object(web_app.ui, "row", return_value=MagicMock()),
            patch.object(web_app.ui, "column", return_value=MagicMock()),
            patch.object(web_app.ui, "label", return_value=MagicMock()),
            patch.object(web_app.ui, "link", return_value=MagicMock()) as link,
            patch.object(web_app.ui, "button", return_value=MagicMock()) as button,
        ):
            web_app._page_frame("dashboard", "Dashboard", "Resumen", lambda: None)
            web_app._render_dashboard()

        mostrar_tabla.assert_called_once_with(ofertas)
        self.assertEqual({llamada.args[1] for llamada in link.call_args_list}, {"/ofertas", "/fuentes"})
        callbacks = {llamada.args[0]: llamada.kwargs["on_click"] for llamada in button.call_args_list}
        self.assertEqual(set(callbacks), {"Vista demo", "Configurar fuentes"})
        self.assertTrue(all(callable(callback) for callback in callbacks.values()))

    def test_estados_dashboard_tienen_clases_visuales_estables(self):
        self.assertEqual(web_app._clase_estado_dashboard("SUCCEEDED"), "dashboard-status-success")
        self.assertEqual(web_app._clase_estado_dashboard("partial"), "dashboard-status-partial")
        self.assertEqual(web_app._clase_estado_dashboard("failed"), "dashboard-status-failed")
        self.assertEqual(web_app._clase_estado_dashboard("Implementada"), "dashboard-status-neutral")

    def test_ficha_de_oferta_conserva_seleccion_enlace_y_intenciones(self):
        class Elemento:
            def __init__(self, value=""):
                self.value = value

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def classes(self, *_args, **_kwargs):
                return self

            def props(self, *_args, **_kwargs):
                return self

            def clear(self):
                return self

            def set_text(self, *_args):
                return self

            def on_value_change(self, *_args):
                return self

            def on_click(self, *_args):
                return self

            def disable(self):
                return self

            def enable(self):
                return self

            def add_slot(self, *_args):
                return self

        class Tabla(Elemento):
            def __init__(self, **kwargs):
                super().__init__()
                self.kwargs = kwargs
                self.slots = []

            def add_slot(self, nombre, contenido):
                self.slots.append((nombre, contenido))
                return self

        oferta = {
            "id": "portal:42", "title": "Técnico de soporte", "company": "Empresa ficticia",
            "location": "Madrid", "modality": "Híbrido", "source": "portal",
            "salary": "—", "experience": "No indicada", "score": 5,
            "classification": "Relevante", "classification_key": "relevantes",
            "personal_decision": "interesante", "personal_decision_label": "Interesante",
            "application_status": "preparando", "application_status_label": "Preparando candidatura",
            "application_status_intent": "set", "notes": "nota ficticia", "notes_intent": "preserve",
            "requirements": "Windows y soporte a usuarios", "url": "https://jobs.example/42",
            "safe_url": "https://jobs.example/42", "first_seen_at": "2026-11-24T10:00:00+00:00",
            "last_seen_at": "2026-11-25T10:00:00+00:00", "offer": {"source_id": "42"},
        }
        tabla_creada = []
        etiquetas = []
        enlaces = []
        selects = []

        def crear_tabla(**kwargs):
            tabla = Tabla(**kwargs)
            tabla_creada.append(tabla)
            return tabla

        def crear_label(texto="", **_kwargs):
            etiquetas.append(str(texto))
            return Elemento()

        def crear_link(*args, **kwargs):
            enlaces.append((args, kwargs))
            return Elemento()

        def crear_select(*args, **kwargs):
            selects.append((args, kwargs))
            return Elemento(kwargs.get("value", ""))

        with (
            patch.object(web_app, "consultar_ofertas", return_value=[oferta["offer"]]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "construir_filas_explorador", return_value=[oferta]),
            patch.object(web_app.ui, "element", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "row", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "column", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "input", side_effect=lambda *_args, **kwargs: Elemento(kwargs.get("value", ""))),
            patch.object(web_app.ui, "select", side_effect=crear_select),
            patch.object(web_app.ui, "textarea", side_effect=lambda *_args, **kwargs: Elemento(kwargs.get("value", ""))),
            patch.object(web_app.ui, "button", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "label", side_effect=crear_label),
            patch.object(web_app.ui, "link", side_effect=crear_link),
            patch.object(web_app.ui, "table", side_effect=crear_tabla),
            patch.object(web_app.ui, "separator", side_effect=lambda *_args, **_kwargs: Elemento()),
        ):
            web_app._render_ofertas()
            tabla_creada[0].kwargs["on_select"](
                SimpleNamespace(selection=[{"id": oferta["id"]}])
            )

        self.assertEqual(tabla_creada[0].kwargs["selection"], "single")
        self.assertEqual(
            [columna["field"] for columna in tabla_creada[0].kwargs["columns"]],
            [
                "title", "company", "location", "modality", "source", "salary",
                "experience", "score", "classification", "personal_decision_label", "safe_url",
            ],
        )
        self.assertEqual(tabla_creada[0].kwargs["rows"][0]["safe_url"], oferta["safe_url"])
        self.assertTrue(any(nombre == "body-cell-action" for nombre, _ in tabla_creada[0].slots))
        self.assertTrue(any("Windows y soporte a usuarios" in etiqueta for etiqueta in etiquetas))
        self.assertTrue(any("Primera detección" in etiqueta for etiqueta in etiquetas))
        self.assertEqual(enlaces[-1][0][1], oferta["safe_url"])
        self.assertTrue(enlaces[-1][1]["new_tab"])
        intents = [kwargs for args, kwargs in selects if kwargs.get("label") == "Intención para Excel"]
        self.assertEqual([control["value"] for control in intents], ["set", "preserve"])
        self.assertTrue(all(set(control["options"]) == {"preserve", "set", "clear"} for control in intents))
        self.assertIn("borrar la", " ".join(etiquetas))

    def test_explorador_muestra_estado_vacio_sin_ofertas_almacenadas(self):
        class Elemento:
            def __init__(self, value=""):
                self.value = value

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def classes(self, *_args, **_kwargs):
                return self

            def props(self, *_args, **_kwargs):
                return self

            def clear(self):
                return self

            def set_text(self, *_args):
                return self

            def on_value_change(self, *_args):
                return self

            def on_click(self, *_args):
                return self

        etiquetas = []

        def crear_label(texto="", **_kwargs):
            etiquetas.append(str(texto))
            return Elemento()

        with (
            patch.object(web_app, "consultar_ofertas", return_value=[]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app.ui, "element", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "row", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "column", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "input", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "select", side_effect=lambda *_args, **kwargs: Elemento(kwargs.get("value", ""))),
            patch.object(web_app.ui, "button", side_effect=lambda *_args, **_kwargs: Elemento()),
            patch.object(web_app.ui, "label", side_effect=crear_label),
            patch.object(web_app.ui, "table") as crear_tabla,
        ):
            web_app._render_ofertas()

        self.assertTrue(any("Todavía no hay ofertas almacenadas" in texto for texto in etiquetas))
        crear_tabla.assert_not_called()

    def test_dashboard_vacio_no_inventa_estadisticas(self):
        with (
            patch.object(web_app, "consultar_ofertas", return_value=[]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
        ):
            modelo = web_app.construir_modelo_dashboard()
        metricas = {item["label"]: item["value"] for item in modelo["metrics"]}
        self.assertEqual(metricas["Ofertas detectadas"], "0")
        self.assertEqual(metricas["Ofertas relevantes"], "0")
        self.assertEqual(modelo["offers"], [])
        self.assertEqual(modelo["runs"], [])

    def test_dashboard_cuenta_solo_decisiones_interesantes(self):
        ofertas = [
            {"source": "portal", "source_id": "1", "url": "https://jobs.test/1"},
            {"source": "portal", "source_id": "2", "url": "https://jobs.test/2"},
        ]
        with (
            patch.object(web_app, "consultar_ofertas", return_value=ofertas),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {
                "source:portal:1": {"decision": "interesante", "notes": "", "url_key": None},
                "source:portal:2": {"decision": "descartada", "notes": "", "url_key": None},
            }}),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value={"relevantes": [], "pendientes_revision": [], "descartadas": []}),
        ):
            modelo = web_app.construir_modelo_dashboard()
        interesantes = next(metrica for metrica in modelo["metrics"] if metrica["label"] == "Interesantes para ti")
        self.assertEqual(interesantes["value"], "1")

    def test_fuentes_visibles_salen_del_registro_real_y_marcan_coste(self):
        fuentes = web_app.obtener_fuentes_disponibles()
        por_id = {fuente.fuente_id: fuente for fuente in fuentes}
        self.assertEqual(set(por_id), set(web_app.REGISTRO_FUENTES.ids))
        self.assertFalse(por_id["json"].puede_tener_coste)
        self.assertTrue(por_id["infojobs"].puede_tener_coste)
        self.assertTrue(por_id["tecnoempleo"].puede_tener_coste)
        self.assertTrue(por_id["tecnoempleo"].requiere_confirmacion)
        self.assertTrue(por_id["linkedin"].puede_tener_coste)
        self.assertTrue(por_id["linkedin"].requiere_confirmacion)
        self.assertTrue(por_id["indeed"].puede_tener_coste)
        self.assertTrue(por_id["indeed"].requiere_confirmacion)
        self.assertTrue(por_id["spain_jobs"].puede_tener_coste)
        self.assertTrue(por_id["spain_jobs"].requiere_confirmacion)
        self.assertTrue(all(fuente.descripcion for fuente in fuentes))
        self.assertEqual(len(fuentes), 6)  # Cinco conectores externos más JSON local.

    def test_navegacion_incluye_las_secciones_funcionales(self):
        self.assertEqual(
            [(item["key"], item["path"]) for item in web_app.NAVIGATION],
            [("dashboard", "/"), ("ofertas", "/ofertas"), ("fuentes", "/fuentes"), ("historial", "/historial")],
        )

    def test_registro_de_paginas_no_inicia_servidor(self):
        rutas = {}

        def registrar(ruta, **kwargs):
            def decorador(funcion):
                rutas[ruta] = funcion
                return funcion
            return decorador

        with (
            patch.object(web_app.ui, "page", side_effect=registrar),
            patch.object(web_app.ui, "add_head_html"),
            patch.object(web_app.ui, "run") as iniciar,
        ):
            web_app.build_ui()
        self.assertEqual(set(rutas), {"/", "/demo", "/ofertas", "/fuentes", "/historial"})
        iniciar.assert_not_called()

    def test_modelo_historial_muestra_ejecuciones_persistidas_en_orden_reciente(self):
        ejecuciones = [
            {"execution_id": "old", "started_at": "2026-01-01T10:00:00+00:00", "selected_sources": ["json"]},
            {"execution_id": "new", "started_at": "2026-01-02T10:00:00+00:00", "selected_sources": ["json", "infojobs"]},
        ]
        with patch.object(web_app, "consultar_ejecuciones", return_value=ejecuciones):
            modelo = web_app.construir_modelo_historial()
        self.assertEqual([item["execution_id"] for item in modelo["executions"]], ["new", "old"])

    def test_historial_web_se_recupera_desde_archivo_tras_reinicio(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "history.json"
            registro = {
                "execution_id": "persisted", "started_at": "2026-01-01T10:00:00+00:00",
                "finished_at": "2026-01-01T10:00:01+00:00", "duration_seconds": 1,
                "selected_sources": ["json"], "status": "success", "offers_obtained": 0,
                "new_offers": 0, "updated_offers": 0, "confirmed_duplicates": 0,
                "possible_duplicate_groups": 0,
                "source_results": [{"source_id": "json", "name": "JSON", "status": "exito",
                                    "offer_count": 0, "duration_seconds": 1, "error": None}],
                "excel_export": None,
            }
            registrar_ejecucion(registro, ruta)
            with patch.object(web_app, "consultar_ejecuciones", side_effect=lambda: consultar_ejecuciones(ruta)):
                modelo = web_app.construir_modelo_historial()
            self.assertEqual(modelo["executions"][0]["execution_id"], "persisted")

    def test_historial_vacio_muestra_estado_claro(self):
        with pagina_historial_falsa([]) as ui_falsa:
            textos = [item.text for item in ui_falsa["labels"]]
        self.assertIn("Todavía no hay ejecuciones registradas.", textos)
        self.assertTrue(any("Cuando completes una búsqueda" in texto for texto in textos))

    def test_historial_presenta_orden_estados_y_campos_opcionales(self):
        ejecuciones = [
            {"execution_id": "reciente", "started_at": "2026-11-25T12:30:00Z", "status": "partial",
             "selected_sources": ["json", "infojobs"], "offers_obtained": 3, "duration_seconds": 2.5,
             "source_results": [
                 {"source_id": "json", "name": "JSON local", "status": "exito", "offer_count": 3,
                  "duration_seconds": 1.0, "error": None},
                 {"source_id": "infojobs", "name": "InfoJobs", "status": "error", "offer_count": 0,
                  "duration_seconds": 1.5, "error": "Error controlado durante la ejecución de la fuente."},
             ]},
            {"execution_id": "antigua", "started_at": "2026-11-20T10:15:00+00:00", "status": "failed"},
        ]
        with pagina_historial_falsa(ejecuciones) as ui_falsa:
            textos = [item.text for item in ui_falsa["labels"]]
            self.assertEqual(len(ui_falsa["buttons"]), 2)
            ui_falsa["buttons"][0].callback_click()
            textos_detalle = [item.text for item in ui_falsa["labels"]]

        self.assertLess(textos.index("25/11/2026 · 12:30 UTC"), textos.index("20/11/2026 · 10:15 UTC"))
        self.assertIn("Parcial", textos)
        self.assertIn("Fallida", textos)
        self.assertTrue(any("Finalización: Fecha no disponible" in texto for texto in textos_detalle))
        self.assertIn("No disponible", textos_detalle)
        self.assertIn("JSON local", textos_detalle)
        self.assertIn("InfoJobs", textos_detalle)
        self.assertIn("Correcta", textos_detalle)
        self.assertIn("Error", textos_detalle)
        self.assertIn("Error controlado durante la ejecución de la fuente.", textos_detalle)
        self.assertIn("Resumen de ejecución", textos_detalle)

    def test_formato_fecha_historial_no_inventa_zona_horaria(self):
        self.assertEqual(
            web_app._formatear_fecha_historial("2026-11-25T12:30:00"),
            "25/11/2026 · 12:30 (sin zona horaria)",
        )
        self.assertEqual(web_app._formatear_fecha_historial(None), "Fecha no disponible")


class WebSourcesUITests(unittest.IsolatedAsyncioTestCase):
    async def test_credencial_se_guarda_y_el_campo_se_limpia_sin_mostrar_el_token(self):
        token = "token-ficticio-que-no-se-muestra"
        with pagina_fuentes_falsa() as controles:
            entrada = controles["inputs_por_texto"]["Token de Apify"]
            entrada.value = token
            await controles["botones_por_texto"]["Guardar / sustituir token"].callback_click()

            controles["guardar_token"].assert_called_once_with(token)
            self.assertEqual(entrada.value, "")
            self.assertFalse(any(token in etiqueta.text for etiqueta in controles["labels"]))

    async def test_accion_elimina_credencial_del_almacen_sin_exponerla(self):
        with pagina_fuentes_falsa() as controles:
            await controles["botones_por_texto"]["Eliminar del almacén"].callback_click()
            controles["eliminar_token"].assert_called_once_with()

    def test_fuentes_distingue_json_externos_y_refleja_seleccion_y_deseleccion(self):
        with pagina_fuentes_falsa() as controles:
            ids = web_app.REGISTRO_FUENTES.ids
            checkbox_json = controles["checkboxes_por_id"]["json"]
            checkbox_infojobs = controles["checkboxes_por_id"]["infojobs"]
            self.assertEqual(len(controles["checkboxes"]), 6)
            self.assertTrue(any("JSON LOCAL" == item.text for item in controles["labels"]))
            self.assertEqual(
                sum("ACTOR EXTERNO" == item.text for item in controles["labels"]), 5
            )
            clases_tarjetas = [
                str(args) for elemento in controles["elementos"]
                for args, _ in elemento.class_calls
            ]
            self.assertTrue(any("sources-card-local" in clases for clases in clases_tarjetas))
            self.assertTrue(any("sources-card-external" in clases for clases in clases_tarjetas))

            checkbox_json.value = True
            checkbox_json.callback_cambio(None)
            self.assertEqual(controles["estados_seleccion"][0].text, "Seleccionada")
            self.assertIn("1 local", controles["resumen"].text)
            checkbox_infojobs.value = True
            checkbox_infojobs.callback_cambio(None)
            self.assertIn("1 externas", controles["resumen"].text)
            self.assertIn("1 local", controles["resumen"].text)
            checkbox_json.value = False
            checkbox_json.callback_cambio(None)
            self.assertEqual(controles["estados_seleccion"][0].text, "No seleccionada")
            self.assertEqual(controles["resumen"].text.split(" · ")[0], "1 seleccionadas")
            self.assertEqual(ids[0], "json")

    async def test_no_hay_fuentes_seleccionadas_muestra_aviso_y_no_inicia(self):
        with pagina_fuentes_falsa() as controles:
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()
            self.assertIn("Selecciona al menos una fuente", controles["estado_general"].text)
            self.assertTrue(
                any(
                    "sources-status-error" in str(kwargs.get("add", ""))
                    for _, kwargs in controles["estado_general"].class_calls
                )
            )
            controles["ejecutar"].assert_not_awaited()

    async def test_confirmacion_enumera_seleccion_y_cancelar_no_llama_al_servicio(self):
        with pagina_fuentes_falsa() as controles:
            for fuente_id in ("json", "tecnoempleo"):
                checkbox = controles["checkboxes_por_id"][fuente_id]
                checkbox.value = True
                checkbox.callback_cambio(None)
            controles["botones_por_texto"]["Cancelar"].callback_click()
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()

            texto_labels = " ".join(label.text for label in controles["labels"])
            self.assertIn("JSON local", texto_labels)
            self.assertIn("Tecnoempleo mediante Apify", texto_labels)
            self.assertIn("Límite: 5 ofertas por fuente", texto_labels)
            self.assertIn("máximo teórico conjunto: 5 ofertas", texto_labels)
            self.assertIn("JSON local no cuenta como Actor externo", texto_labels)
            self.assertIn("Búsqueda cancelada", controles["estado_general"].text)
            controles["ejecutar"].assert_not_awaited()

    async def test_confirmar_pasa_solo_fuentes_seleccionadas_y_muestra_carga_y_exito(self):
        resultado = SimpleNamespace(
            estado="exito", nuevas_ofertas=[{"title": "ficticia"}],
            ofertas_actualizadas=[], ruta_almacenamiento=None,
            resultados_fuentes=[SimpleNamespace(
                fuente_id="json", nombre="JSON local", estado="exito", cantidad=1,
                duracion_segundos=0.2, error=None,
            )],
            error=None, error_historial=None,
        )
        with pagina_fuentes_falsa(respuesta_busqueda={"resultado": resultado}) as controles:
            checkbox = controles["checkboxes_por_id"]["json"]
            checkbox.value = True
            checkbox.callback_cambio(None)

            async def ejecutar_simulado(fuentes, **kwargs):
                self.assertTrue(controles["botones_por_texto"]["Iniciar búsqueda"].disabled)
                self.assertTrue(controles["spinners"][0].visible)
                self.assertIn("Ejecutando fuentes", controles["estado_general"].text)
                self.assertEqual(fuentes, ["json"])
                self.assertFalse(kwargs["confirm_run"])
                self.assertEqual(kwargs["max_results_per_source"], 5)
                return {"resultado": resultado}

            controles["ejecutar"].side_effect = ejecutar_simulado
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()

            self.assertIn("Búsqueda exito", controles["estado_general"].text)
            self.assertTrue(
                any(
                    "sources-status-success" in str(kwargs.get("add", ""))
                    for _, kwargs in controles["estado_general"].class_calls
                )
            )
            self.assertFalse(controles["spinners"][0].visible)
            self.assertFalse(controles["botones_por_texto"]["Iniciar búsqueda"].disabled)

    async def test_selector_limite_persistente_acepta_cinco_y_diez(self):
        with pagina_fuentes_falsa() as controles:
            selector = controles["selector_limite"]
            self.assertEqual(selector.value, "5 ofertas")
            self.assertEqual(selector.kwargs["options"], ["5 ofertas", "10 ofertas"])
            selector.value = "10 ofertas"
            await selector.callback_cambio(SimpleNamespace(value="10 ofertas"))
            self.assertEqual(controles["guardar_limite"].call_args_list[0].args, (5,))
            self.assertEqual(controles["guardar_limite"].call_args_list[1].args, (10,))
            self.assertEqual(selector.value, "10 ofertas")
            selector.value = "5 ofertas"
            await selector.callback_cambio(SimpleNamespace(value="5 ofertas"))
            self.assertEqual(controles["guardar_limite"].call_args.args, (5,))

    async def test_confirmacion_calcula_total_solo_con_conectores_externos(self):
        with pagina_fuentes_falsa() as controles:
            for fuente_id in ("json", "linkedin", "indeed"):
                checkbox = controles["checkboxes_por_id"][fuente_id]
                checkbox.value = True
                checkbox.callback_cambio(None)
            controles["botones_por_texto"]["Confirmar y ejecutar"].callback_click()
            controles["ejecutar"].return_value = {"estado": "error", "mensaje": "simulado"}
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()
            confirmacion = next(
                etiqueta.text for etiqueta in controles["labels"]
                if "Conectores externos:" in etiqueta.text
            )
            self.assertIn("LinkedIn mediante Apify", confirmacion)
            self.assertIn("Indeed mediante Apify", confirmacion)
            self.assertIn("máximo teórico conjunto: 10 ofertas", confirmacion)
            self.assertIn("JSON local no cuenta", confirmacion)
            controles["ejecutar"].assert_awaited_once()

    async def test_limite_seleccionado_en_fuentes_se_usa_en_busqueda_siguiente(self):
        with pagina_fuentes_falsa() as controles:
            selector = controles["selector_limite"]
            selector.value = "10 ofertas"
            await selector.callback_cambio(SimpleNamespace(value="10 ofertas"))
            json_checkbox = controles["checkboxes_por_id"]["json"]
            json_checkbox.value = True
            controles["ejecutar"].return_value = {"estado": "error", "mensaje": "simulado"}
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()
            self.assertEqual(
                controles["ejecutar"].call_args.kwargs["max_results_per_source"], 10
            )

    async def test_fallo_de_inicio_muestra_estado_de_error_sin_motor_real(self):
        with pagina_fuentes_falsa(respuesta_busqueda={"estado": "error", "mensaje": "Fallo simulado"}) as controles:
            checkbox = controles["checkboxes_por_id"]["json"]
            checkbox.value = True
            checkbox.callback_cambio(None)
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()

            self.assertEqual(controles["estado_general"].text, "Fallo simulado")
            self.assertTrue(
                any(
                    "sources-status-error" in str(kwargs.get("add", ""))
                    for _, kwargs in controles["estado_general"].class_calls
                )
            )
            controles["ejecutar"].assert_awaited_once()

    async def test_resultado_parcial_se_presenta_con_estado_diferenciado(self):
        resultado = SimpleNamespace(
            estado="parcial", nuevas_ofertas=[], ofertas_actualizadas=[],
            ruta_almacenamiento=None,
            resultados_fuentes=[SimpleNamespace(
                fuente_id="json", nombre="JSON local", estado="error", cantidad=0,
                duracion_segundos=0.1, error="fallo simulado",
            )],
            error="Una fuente falló", error_historial=None,
        )
        with pagina_fuentes_falsa(respuesta_busqueda={"resultado": resultado}) as controles:
            checkbox = controles["checkboxes_por_id"]["json"]
            checkbox.value = True
            checkbox.callback_cambio(None)
            await controles["botones_por_texto"]["Iniciar búsqueda"].callback_click()

            self.assertIn("Búsqueda parcial", controles["estado_general"].text)
            self.assertTrue(
                any(
                    "sources-status-partial" in str(kwargs.get("add", ""))
                    for _, kwargs in controles["estado_general"].class_calls
                )
            )
            self.assertTrue(any(
                "sources-result-error" in str(args) + str(kwargs)
                for item in controles["labels"]
                for args, kwargs in item.class_calls
            ))

    def test_configuracion_excel_preserva_rutas_y_no_las_repite_en_textos(self):
        original = Path("C:/Temp/original-ficticio.xlsx")
        trabajo = Path("C:/Temp/trabajo-ficticio.xlsx")
        with pagina_fuentes_falsa(
            rutas_excel={"original": original, "salida": trabajo}
        ) as controles:
            salida = controles["inputs_por_texto"]["Archivo de trabajo (salida)"]
            fuente = controles["inputs_por_texto"]["Archivo original (solo lectura)"]
            self.assertEqual(salida.value, str(trabajo))
            self.assertEqual(fuente.value, str(original))
            textos_publicos = " ".join(label.text for label in controles["labels"])
            self.assertNotIn(str(original), textos_publicos)
            self.assertNotIn(str(trabajo), textos_publicos)
            self.assertTrue(
                any("sources-excel-state-configured" in str(args) for item in controles["labels"] for args, _ in item.class_calls)
            )

            salida.value = "C:/Temp/nueva-salida.xlsx"
            fuente.value = "C:/Temp/nueva-base.xlsx"
            controles["guardar_excel"].return_value = {
                "original": Path(fuente.value), "salida": Path(salida.value),
            }
            controles["botones_por_texto"]["Guardar configuración Excel"].callback_click()
            controles["guardar_excel"].assert_called_once_with(
                "C:/Temp/nueva-base.xlsx", "C:/Temp/nueva-salida.xlsx"
            )
            self.assertEqual(
                next(
                    label for label in controles["labels"]
                    if any("sources-excel-state" in str(args) for args, _ in label.class_calls)
                ).text,
                "Configurado",
            )


class WebSearchTests(unittest.IsolatedAsyncioTestCase):
    async def _inline_io(self, callback):
        return callback()

    async def test_fuente_json_seleccionada_lanza_servicio_sin_confirmacion(self):
        runner = Mock(return_value=resultado_busqueda(imported=[{"title": "x"}]))
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "exito")
        runner.assert_called_once()
        argumentos = runner.call_args.kwargs
        self.assertEqual(argumentos["fuentes"], ("json",))
        self.assertFalse(argumentos["confirm_run"])

    async def test_limite_ui_se_transmite_al_servicio(self):
        runner = Mock(return_value=resultado_busqueda(imported=[]))
        await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False, max_results_per_source=10,
            runner=runner, io_bound=self._inline_io,
        )
        self.assertEqual(runner.call_args.kwargs["max_results_per_source"], 10)

    async def test_sin_fuentes_seleccionadas_no_llama_al_servicio(self):
        runner = Mock()
        response = await web_app.ejecutar_busqueda_desde_ui(
            [], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "error")
        runner.assert_not_called()

    async def test_infojobs_sin_confirmacion_no_llama_al_servicio(self):
        runner = Mock()
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["infojobs"], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "cancelada")
        runner.assert_not_called()

    async def test_infojobs_confirmado_se_pasa_al_servicio(self):
        runner = Mock(return_value=resultado_busqueda("exito", run_id="run-test"))
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["infojobs"], confirm_run=True, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "exito")
        self.assertEqual(runner.call_args.kwargs["fuentes"], ("infojobs",))
        self.assertTrue(runner.call_args.kwargs["confirm_run"])

    async def test_pasa_callback_de_error_al_servicio(self):
        runner = Mock(return_value=resultado_busqueda("error", error="fallo"))
        callback = Mock()
        await web_app.ejecutar_busqueda_desde_ui(
            ["linkedin"], confirm_run=True, runner=runner,
            io_bound=self._inline_io, on_error=callback,
        )
        self.assertIs(runner.call_args.kwargs["notificar_error"], callback)

    async def test_diagnostico_seguro_se_escribe_en_stderr_y_se_vacia(self):
        class ErrorHTTP(Exception):
            status_code = 403

        error_original = ErrorHTTP("body=privado token=secreto")
        error_original.headers = {"Authorization": "secreto"}  # type: ignore[attr-defined]
        diagnostico = diagnosticar_excepcion(
            error_original, "actor_call", estado_actor="FAILED", run_id="run-safe-123"
        )
        salida = io.StringIO()
        with redirect_stderr(salida):
            web_app._registrar_diagnostico_terminal("linkedin", diagnostico)
        texto = salida.getvalue()
        self.assertIn("fuente=linkedin", texto)
        self.assertIn("fase=actor_call", texto)
        self.assertIn("tipo=ErrorHTTP", texto)
        self.assertIn("http=403", texto)
        self.assertIn("estado=FAILED", texto)
        self.assertIn("run_id=run-safe-123", texto)
        self.assertNotIn("privado", texto)
        self.assertNotIn("secreto", texto)
        self.assertNotIn("Authorization", texto)

    async def test_informa_resultado_parcial_y_fallo_completo(self):
        parcial = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda("parcial", error="una fuente falló")),
            io_bound=self._inline_io,
        )
        completo = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda("error", error="fallo total")),
            io_bound=self._inline_io,
        )
        self.assertEqual(parcial["estado"], "parcial")
        self.assertEqual(completo["estado"], "error")

    def test_error_total_solo_muestra_notificacion_negativa(self):
        resultado = resultado_busqueda("error", error="fallo total")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with("fallo total", type="negative")
        navegar.assert_not_called()

    def test_resultado_parcial_muestra_advertencia_sin_exito_completo(self):
        resultado = resultado_busqueda("parcial")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "Búsqueda parcial: algunas fuentes fallaron; se conservaron los resultados válidos.",
            type="warning",
        )
        navegar.assert_called_once_with("/")

    def test_exito_muestra_notificacion_positiva(self):
        resultado = resultado_busqueda("exito")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "Búsqueda terminada. El dashboard consultará el almacenamiento actualizado.",
            type="positive",
        )
        navegar.assert_called_once_with("/")

    def test_fallo_al_guardar_historial_no_muestra_exito(self):
        resultado = resultado_busqueda(
            "exito", error_historial="No se pudo guardar el historial."
        )
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "No se pudo guardar el historial.", type="warning"
        )
        navegar.assert_not_called()

    def test_fallo_historial_en_resultado_parcial_conserva_aviso(self):
        resultado = resultado_busqueda(
            "parcial", error_historial="No se pudo guardar el historial."
        )
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "No se pudo guardar el historial.", type="warning"
        )
        navegar.assert_not_called()

    async def test_tras_busqueda_el_dashboard_vuelve_a_consultar_el_almacen(self):
        oferta = {"title": "Puesto actualizado", "company": "Empresa", "location": "Madrid"}
        resultado = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda(imported=[oferta])),
            io_bound=self._inline_io,
        )
        self.assertEqual(resultado["estado"], "exito")
        clasificacion = {
            "relevantes": [{"oferta": oferta, "puntuacion": 4, "motivos": []}],
            "pendientes_revision": [], "descartadas": [],
        }
        with (
            patch.object(web_app, "consultar_ofertas", return_value=[oferta]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value=clasificacion),
        ):
            modelo = web_app.construir_modelo_dashboard()
        self.assertEqual(modelo["offers"][0]["title"], "Puesto actualizado")
        self.assertEqual(modelo["metrics"][0]["value"], "1")

    async def test_una_busqueda_concurrente_se_rechaza(self):
        runner = Mock()
        web_app._BUSQUEDA_LOCK.acquire()
        try:
            response = await web_app.ejecutar_busqueda_desde_ui(
                ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
            )
        finally:
            web_app._BUSQUEDA_LOCK.release()
        self.assertEqual(response["estado"], "ocupada")
        runner.assert_not_called()

    async def test_busqueda_no_imprime_en_consola(self):
        runner = Mock(return_value=resultado_busqueda())
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            await web_app.ejecutar_busqueda_desde_ui(
                ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
            )
        self.assertEqual(buffer.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
