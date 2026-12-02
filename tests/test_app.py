import json
import unittest
from pathlib import Path

from app import UnreportableReceipt, base58_field, prepare_receipt

OWNER = "1" * 32
SIG = "1" * 64
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def tx(mint=USDC, block_time=1000):
    return {
        "transaction": {"signatures": [SIG]}, "slot": 42, "blockTime": block_time,
        "meta": {"err": None, "preTokenBalances": [], "postTokenBalances": [{
            "owner": OWNER, "mint": mint, "accountIndex": 1,
            "uiTokenAmount": {"amount": "9007199254740993111", "decimals": 6},
        }]},
    }


class ApplicationTests(unittest.TestCase):
    def test_base58_rejects_wrong_decoded_sizes_and_alphabet(self):
        for invalid in (SIG[:-1], SIG + "1", "z" * 88, "0" * 88, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                base58_field(invalid, 64, "signature")
        self.assertEqual(base58_field(OWNER, 32, "owner"), OWNER)

    def test_exact_nonpegged_estimate_and_zero_price(self):
        for price, total in [
            ("0.9781234567890123456789", "8810152871034.6759785839425321826155180579"),
            ("0", "0.000000"),
        ]:
            with self.subTest(price=price):
                item = prepare_receipt(SIG, OWNER, lambda _: tx(),
                                       lambda *_, usd=price: {"usd": usd, "timestamp": 921})["tokens"][0]
                self.assertEqual(item["estimated_usd"], total)
                self.assertEqual(item["quote"]["timestamp"], 921)

    def test_provider_outage_preserves_amount(self):
        def unavailable(*_):
            raise RuntimeError("offline")
        item = prepare_receipt(SIG, OWNER, lambda _: tx(), unavailable)["tokens"][0]
        self.assertEqual(item["price_state"], "provider_error")
        self.assertIsNone(item["estimated_usd"])
        self.assertEqual(item["amount"], "9007199254740.993111")

    def test_unknown_and_missing_time_do_not_query_prices(self):
        for options, reason in [({"mint": OWNER}, "unsupported"), ({"block_time": None}, "no_time")]:
            with self.subTest(reason=reason):
                item = prepare_receipt(SIG, OWNER, lambda _, args=options: tx(**args),
                                       lambda *_: self.fail("Unnecessary price query"))["tokens"][0]
                self.assertEqual(item["price_state"], reason)
                self.assertIsNone(item["quote"])

    def test_invalid_request_never_triggers_network(self):
        with self.assertRaises(ValueError):
            prepare_receipt(SIG, "not an address", lambda _: self.fail("network"))

    def test_missing_transaction_and_missing_history(self):
        with self.assertRaises(LookupError):
            prepare_receipt(SIG, OWNER, lambda _: None)
        item = prepare_receipt(SIG, OWNER, lambda _: tx(), lambda *_: None)["tokens"][0]
        self.assertEqual(item["price_state"], "no_observation")

    def test_failed_chain_execution_is_distinct_from_bad_input(self):
        failed = tx()
        failed["meta"]["err"] = {"InstructionError": [0, "Custom"]}
        with self.assertRaises(UnreportableReceipt):
            prepare_receipt(SIG, OWNER, lambda _: failed)

    def test_public_documentation_example(self):
        folder = Path(__file__).resolve().parents[1] / "examples"
        source, chain, cached = (
            json.loads((folder / name).read_bytes())
            for name in ("source.json", "mainnet-transaction.json", "receipt.json")
        )
        token, = cached["tokens"]
        self.assertLessEqual(0, source["block_time"] - token["quote"]["timestamp"])
        self.assertLessEqual(source["block_time"] - token["quote"]["timestamp"], 7200)
        result = prepare_receipt(source["signature"], source["owner"], lambda _: chain["result"],
                                 lambda *_: token["quote"])
        self.assertEqual(result, cached)
        self.assertEqual((token["mint"], token["amount"]), (source["mint"], source["amount"]))
