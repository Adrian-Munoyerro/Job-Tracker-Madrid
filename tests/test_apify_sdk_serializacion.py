"""Comprueba la serialización de opciones del SDK sin usar la red."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch

from apify_client import ApifyClient
from apify_client._resource_clients import actor as actor_module


class ActorCallSerializationTests(unittest.TestCase):
    def test_call_omite_max_total_charge_none_y_serializa_max_items(self) -> None:
        cliente = ApifyClient("token-ficticio-no-utilizado")
        actor = cliente.actor("actor-id-ficticio")
        cliente._http_client.call = Mock(return_value=object())
        cliente._client_registry.run_client = Mock(
            return_value=SimpleNamespace(wait_for_finish=Mock(return_value="resultado"))
        )
        run_ficticio = SimpleNamespace(data=SimpleNamespace(id="run-ficticio"))

        with (
            patch.object(actor_module, "response_to_dict", return_value={}),
            patch.object(actor_module.RunResponse, "model_validate", return_value=run_ficticio),
        ):
            resultado = actor.call(
                run_input={"test": True},
                max_items=1,
                max_total_charge_usd=None,
                run_timeout=timedelta(minutes=4),
                wait_duration=timedelta(minutes=5),
                logger=None,
            )

        self.assertEqual(resultado, "resultado")
        cliente._http_client.call.assert_called_once()
        llamada_http = cliente._http_client.call.call_args.kwargs
        self.assertEqual(llamada_http["method"], "POST")
        self.assertEqual(llamada_http["params"]["maxItems"], 1)
        self.assertNotIn("maxTotalChargeUsd", llamada_http["params"])

    def test_call_serializa_el_limite_monetario_explicito(self) -> None:
        cliente = ApifyClient("token-ficticio-no-utilizado")
        actor = cliente.actor("actor-id-ficticio")
        cliente._http_client.call = Mock(return_value=object())
        cliente._client_registry.run_client = Mock(
            return_value=SimpleNamespace(wait_for_finish=Mock(return_value="resultado"))
        )
        run_ficticio = SimpleNamespace(data=SimpleNamespace(id="run-ficticio"))

        with (
            patch.object(actor_module, "response_to_dict", return_value={}),
            patch.object(actor_module.RunResponse, "model_validate", return_value=run_ficticio),
        ):
            actor.call(
                run_input={"test": True},
                max_items=1,
                max_total_charge_usd=Decimal("0.003"),
                run_timeout=timedelta(minutes=4),
                wait_duration=timedelta(minutes=5),
                logger=None,
            )

        cliente._http_client.call.assert_called_once()
        params = cliente._http_client.call.call_args.kwargs["params"]
        self.assertEqual(params["maxItems"], 1)
        self.assertEqual(params["maxTotalChargeUsd"], Decimal("0.003"))
        url = cliente._http_client._build_url_with_params(
            "https://example.invalid/runs",
            params=cliente._http_client._parse_params(params),
        )
        self.assertEqual(parse_qs(urlsplit(url).query)["maxTotalChargeUsd"], ["0.003"])


if __name__ == "__main__":
    unittest.main()
