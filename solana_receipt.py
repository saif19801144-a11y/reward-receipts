"""Calculate exact, positive owner balance changes from Solana RPC token metadata."""
# ruff: noqa: TRY004 -- Malformed RPC field values share one public ValueError contract.

from collections import Counter

TOKEN_PROGRAMS = (
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
)
U64_MAX = 2**64 - 1


def _uint(value, maximum, field):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"Invalid {field}")
    return value


def _text(value, field):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"Missing or invalid {field}")
    return value


def _owner_totals(rows, owner, decimals_by_mint, field):
    if not isinstance(rows, list):
        raise ValueError(f"Missing or invalid {field}")
    seen = set()
    totals = Counter()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"Invalid token balance in {field}")
        index = _uint(row.get("accountIndex"), 255, "token account index")
        if index in seen:
            raise ValueError(f"Duplicate account index {index} in {field}")
        seen.add(index)
        mint = _text(row.get("mint"), "token mint")
        account_owner = _text(row.get("owner"), "token account owner")
        if "programId" in row and row["programId"] not in TOKEN_PROGRAMS:
            raise ValueError("Unrecognized SPL Token program")
        quantity = row.get("uiTokenAmount")
        if not isinstance(quantity, dict):
            raise ValueError("Missing token amount")
        decimals = _uint(quantity.get("decimals"), 255, "token decimals")
        if decimals_by_mint.setdefault(mint, decimals) != decimals:
            raise ValueError(f"Conflicting decimals for {mint}")
        raw = quantity.get("amount")
        if not isinstance(raw, str) or not (1 <= len(raw) <= 20 and raw.isascii() and raw.isdecimal()):
            raise ValueError("Invalid raw token amount")
        amount = _uint(int(raw), U64_MAX, "raw token amount")
        if account_owner == owner:
            totals[mint] += amount
    return totals


def _decimal_amount(amount, decimals):
    if not decimals:
        return str(amount)
    digits = str(amount).zfill(decimals + 1)
    return (digits[:-decimals] + "." + digits[-decimals:]).rstrip("0").rstrip(".")


def build_receipt(tx: dict, signature: str, owner: str) -> dict:
    """Use recorded pre/post ownership; the caller establishes the RPC's provenance."""
    _text(signature, "requested signature")
    _text(owner, "requested owner")
    if not isinstance(tx, dict) or not isinstance(tx.get("transaction"), dict):
        raise ValueError("Missing transaction")
    signatures = tx["transaction"].get("signatures")
    if not isinstance(signatures, list) or not signatures or signatures[0] != signature:
        raise ValueError("Primary transaction signature does not match the request")
    slot = _uint(tx.get("slot"), U64_MAX, "slot")
    block_time = tx.get("blockTime")
    if block_time is not None and type(block_time) is not int:
        raise ValueError("Invalid block time")
    meta = tx.get("meta")
    if not isinstance(meta, dict) or "err" not in meta:
        raise ValueError("Missing transaction execution status")
    if meta["err"] is not None:
        raise ValueError("Transaction failed on chain")

    # Account creation, closure and authority changes can change which side owns a row.
    decimals_by_mint = {}
    pre = _owner_totals(meta.get("preTokenBalances"), owner, decimals_by_mint, "preTokenBalances")
    post = _owner_totals(meta.get("postTokenBalances"), owner, decimals_by_mint, "postTokenBalances")
    net_gains = post - pre  # Counter subtraction retains positive quantities only.
    tokens = [
        {
            "mint": mint,
            "amount": _decimal_amount(net_gains[mint], decimals_by_mint[mint]),
            "decimals": decimals_by_mint[mint],
        }
        for mint in sorted(net_gains)
    ]
    return {
        "signature": signature,
        "owner": owner,
        "slot": slot,
        "block_time": block_time,
        "tokens": tokens,
    }
