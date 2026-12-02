import json
import os
import unittest
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import providers

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WHEN = 1796200000


class TransactionTests(unittest.TestCase):
    @patch("providers._json_request")
    def test_requests_finalized_versioned_transaction(self, request):
        tx = {"transaction": {"signatures": ["signature"]}, "slot": 42}
        request.return_value = {"result": tx}
        self.assertEqual(providers.fetch_transaction("signature"), tx)
        args, kwargs = request.call_args
        self.assertEqual(args, ("api.mainnet-beta.solana.com", "POST", "/"))
        body = json.loads(kwargs["payload"])
        self.assertEqual(body["method"], "getTransaction")
        self.assertEqual(body["params"], ["signature", {
            "encoding": "jsonParsed", "commitment": "finalized", "maxSupportedTransactionVersion": 0,
        }])

    @patch("providers._json_request")
    def test_missing_distinct_from_errors(self, request):
        request.return_value = {"result": None}
        self.assertIsNone(providers.fetch_transaction("signature"))
        for invalid in ({}, {"error": {"code": -1}}, {"result": []},
                        {"result": {"transaction": {"signatures": ["different"]}}}):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                request.return_value = invalid
                providers.fetch_transaction("signature")


class PriceTests(unittest.TestCase):
    def test_missing_time_and_unknown_mint_make_no_request(self):
        with patch("providers._json_request") as request:
            self.assertIsNone(providers.historical_price("USDC", WHEN))
            self.assertIsNone(providers.historical_price(USDC, None))
            request.assert_not_called()

    @patch("providers._json_request")
    def test_latest_nonfuture_sample_at_millisecond_resolution(self, request):
        ms = WHEN * 1000
        request.return_value = {"prices": [
            [ms + 1, 4], [ms - 500, Decimal("0.99876543210987654321")],
            [ms - 6000, 2], [ms - 7200001, 3],
        ]}
        result = providers.historical_price(USDC, WHEN)
        self.assertEqual(result, {"usd": "0.99876543210987654321", "timestamp": WHEN - 1})

    @patch("providers._json_request")
    def test_window_edges_missing_and_observed_zero(self, request):
        for stamp, expected in [
            (WHEN * 1000, {"usd": "0", "timestamp": WHEN}),
            ((WHEN - 7200) * 1000, {"usd": "0", "timestamp": WHEN - 7200}),
            ((WHEN - 7200) * 1000 - 1, None),
            (WHEN * 1000 + 1, None),
        ]:
            with self.subTest(stamp=stamp):
                request.return_value = {"prices": [[stamp, 0]]}
                self.assertEqual(providers.historical_price(USDC, WHEN), expected)
        request.return_value = {"prices": []}
        self.assertIsNone(providers.historical_price(USDC, WHEN))

    @patch("providers._json_request")
    def test_known_mint_and_api_tier_endpoints(self, request):
        request.return_value = {"prices": []}
        for env, host, headers in [
            ({}, "api.coingecko.com", {}),
            ({"COINGECKO_DEMO_API_KEY": "demo"}, "api.coingecko.com",
             {"x-cg-demo-api-key": "demo"}),
            ({"COINGECKO_DEMO_API_KEY": "demo", "COINGECKO_PRO_API_KEY": "pro"},
             "pro-api.coingecko.com", {"x-cg-pro-api-key": "pro"}),
        ]:
            with self.subTest(host=host, configured=tuple(env)), patch.dict(os.environ, env, clear=True):
                providers.historical_price(USDC, WHEN)
                args, kwargs = request.call_args
                self.assertEqual(args[:2], (host, "GET"))
                url = urlsplit(args[2])
                self.assertEqual(url.path, "/api/v3/coins/usd-coin/market_chart/range")
                self.assertEqual(parse_qs(url.query), {"from": [str(WHEN - 7200)], "to": [str(WHEN)],
                                                        "vs_currency": ["usd"], "precision": ["full"]})
                self.assertEqual(kwargs["headers"], headers)

    @patch("providers._json_request")
    def test_malformed_quote_is_provider_failure(self, request):
        for bad in ({}, {"prices": [None]}, {"prices": [[WHEN * 1000, -1]]},
                    {"prices": [[WHEN * 1000, True]]}, {"prices": [[True, 1]]}):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                request.return_value = bad
                providers.historical_price(USDC, WHEN)


class TransportTests(unittest.TestCase):
    @patch("providers.http.client.HTTPSConnection")
    def test_redirect_is_never_followed_and_error_body_is_private(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 302
        response.reason = "sensitive value"
        with self.assertRaisesRegex(RuntimeError, r"^api.coingecko.com returned HTTP 302$"):
            providers._json_request("api.coingecko.com", "GET", "/", headers={"x-cg-demo-api-key": "demo"})
        connect.assert_called_once_with("api.coingecko.com", timeout=15)
        response.read.assert_not_called()
        connect.return_value.close.assert_called_once()

    @patch("providers.http.client.HTTPSConnection")
    def test_decimal_decode_and_transport_failure(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"prices": [[123, 0.989123456789012345678]]}'
        result = providers._json_request("api.coingecko.com", "GET", "/")
        self.assertEqual(result["prices"][0][1], Decimal("0.989123456789012345678"))
        headers = connect.return_value.request.call_args.kwargs["headers"]
        self.assertEqual(headers["User-Agent"], "RewardReceipts/1.0")
        self.assertEqual(headers["Accept"], "application/json")
        connect.return_value.request.side_effect = OSError("private context")
        with self.assertRaisesRegex(RuntimeError, r"^Could not read a response from api.coingecko.com$"):
            providers._json_request("api.coingecko.com", "GET", "/")


if __name__ == "__main__":
    unittest.main()
