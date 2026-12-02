import unittest

from solana_receipt import build_receipt


def balance(index, owner, amount, mint="mint", decimals=6):
    return {
        "accountIndex": index,
        "owner": owner,
        "mint": mint,
        "uiTokenAmount": {"amount": str(amount), "decimals": decimals},
    }


def transaction(pre, post):
    return {
        "slot": 0,
        "blockTime": None,
        "transaction": {"signatures": ["primary", "secondary"]},
        "meta": {"err": None, "preTokenBalances": pre, "postTokenBalances": post},
    }


class ReceiptTests(unittest.TestCase):
    def test_open_close_and_aggregate_by_owner_before_filtering(self):
        tx = transaction(
            [balance(1, "us", 5_000_000), balance(2, "them", 8_000_000)],
            [balance(2, "them", 6_750_000), balance(3, "us", 6_250_000)],
        )
        self.assertEqual(build_receipt(tx, "primary", "us"), {
            "signature": "primary", "owner": "us", "slot": 0, "block_time": None,
            "tokens": [{"mint": "mint", "amount": "1.25", "decimals": 6}],
        })

    def test_net_zero_internal_and_negative_mints_are_excluded(self):
        tx = transaction(
            [balance(1, "us", 100), balance(3, "us", 250, "second")],
            [balance(2, "us", 100), balance(3, "us", 200, "second")],
        )
        self.assertEqual(build_receipt(tx, "primary", "us")["tokens"], [])

    def test_ownership_changes_affect_each_side_independently(self):
        tx = transaction(
            [balance(1, "them", 40, decimals=0), balance(2, "us", 25, decimals=0)],
            [balance(1, "us", 35, decimals=0), balance(2, "them", 25, decimals=0)],
        )
        self.assertEqual(build_receipt(tx, "primary", "us")["tokens"], [
            {"mint": "mint", "amount": "10", "decimals": 0},
        ])

    def test_raw_amount_ignores_float_and_keeps_precision(self):
        row = balance(1, "us", 2**64 - 1, decimals=18)
        row["uiTokenAmount"]["uiAmount"] = 0.0
        tiny = balance(2, "us", 1, "tiny", 30)
        tx = transaction([], [tiny, row])
        self.assertEqual(build_receipt(tx, "primary", "us")["tokens"], [
            {"mint": "mint", "amount": "18.446744073709551615", "decimals": 18},
            {"mint": "tiny", "amount": "0." + "0" * 29 + "1", "decimals": 30},
        ])

    def test_absent_or_failed_metadata_and_wrong_primary_signature(self):
        tx = transaction([], [])
        for bad in (
            None, {}, dict(tx, meta=None), dict(tx, slot=True), dict(tx, blockTime="0"),
            dict(tx, transaction={"signatures": ["other", "primary"]}),
            dict(tx, meta={"err": None}),
            dict(tx, meta={"preTokenBalances": [], "postTokenBalances": []}),
            dict(tx, meta=dict(tx["meta"], err={"InstructionError": [1, "error"]})),
        ):
            with self.subTest(tx=bad), self.assertRaises(ValueError):
                build_receipt(bad, "primary", "us")

    def test_malformed_rows_rejected(self):
        base = balance(1, "us", 10)
        for bad in (
            dict(base, owner=None), dict(base, mint=""), dict(base, accountIndex=True),
            dict(base, accountIndex=256), dict(base, uiTokenAmount=None),
            dict(base, programId="unrecognized"),
            dict(base, uiTokenAmount={"amount": "1e2", "decimals": 0}),
            dict(base, uiTokenAmount={"amount": str(2**64), "decimals": 0}),
            dict(base, uiTokenAmount={"amount": "0", "decimals": -1}),
        ):
            with self.subTest(row=bad), self.assertRaises(ValueError):
                build_receipt(transaction([bad], [base]), "primary", "us")

    def test_duplicate_index_and_conflicting_precision(self):
        base = balance(1, "us", 10)
        for pre, post in (
            ([base, balance(1, "them", 10, "other")], []),
            ([], [base, base]), ([base], [balance(1, "us", 10, decimals=7)]),
        ):
            with self.subTest(pre=pre, post=post), self.assertRaises(ValueError):
                build_receipt(transaction(pre, post), "primary", "us")


if __name__ == "__main__":
    unittest.main()
