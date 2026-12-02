"""Read-only adapters for finalized Solana mainnet transactions and CoinGecko prices."""

import http.client
import json
import os
from decimal import Decimal
from urllib.parse import urlencode

# The mint, not its displayed symbol, identifies a supported asset.
# https://solana.com/developers/docs/payments/how-payments-work
# https://solana.com/developers/docs/tokens/basics/sync-native
COIN_IDS = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "usd-coin",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "tether",
    "So11111111111111111111111111111111111111112": "solana",
    "9pan9bMn5HatX4EJdBwg9VgCa7Uz5HL8N1m5D3NdXejP": "solana",
}
MAX_QUOTE_AGE = 2 * 60 * 60
_MAX_BYTES = 4 * 1024 * 1024
_RPC_HOST = "api.mainnet-beta.solana.com"
_DEMO_HOST = "api.coingecko.com"
_PRO_HOST = "pro-api.coingecko.com"


def _json_request(host, method, path, *, headers=None, payload=None):
    # HTTPSConnection contacts just this origin and never follows redirects.
    if host not in (_RPC_HOST, _DEMO_HOST, _PRO_HOST):
        raise ValueError("Unknown data provider")
    connection = http.client.HTTPSConnection(host, timeout=15)
    try:
        # CoinGecko may return 403 for unidentified clients, even on public data.
        request_headers = {"User-Agent": "RewardReceipts/1.0", "Accept": "application/json"}
        request_headers.update(headers or {})
        connection.request(method, path, body=payload, headers=request_headers)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"{host} returned HTTP {response.status}")
        raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise RuntimeError(f"{host} exceeded the response size limit")
        result = json.loads(raw, parse_float=float if host == _RPC_HOST else Decimal)
    except (OSError, http.client.HTTPException):
        raise RuntimeError(f"Could not read a response from {host}") from None
    except (ValueError, UnicodeError):
        raise RuntimeError(f"Invalid request header or JSON response from {host}") from None
    finally:
        connection.close()
    if not isinstance(result, dict):
        raise RuntimeError(f"{host} returned an unexpected JSON structure")  # noqa: TRY004 -- remote service error
    return result


def fetch_transaction(signature):
    """Return the finalized jsonParsed RPC result, or None for a missing result."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getTransaction",
        "params": [
            signature,
            {"encoding": "jsonParsed", "commitment": "finalized", "maxSupportedTransactionVersion": 0},
        ],
    }
    response = _json_request(
        _RPC_HOST, "POST", "/", headers={"Content-Type": "application/json"},
        payload=json.dumps(body).encode("utf-8"),
    )
    if "error" in response:
        error = response["error"]
        code = error.get("code") if isinstance(error, dict) else None
        detail = f" (code {code})" if type(code) is int else ""
        raise RuntimeError(f"Solana RPC getTransaction failed{detail}")
    if "result" not in response:
        raise RuntimeError("Solana RPC returned no result field")
    result = response["result"]
    if result is None:
        return None
    if not isinstance(result, dict):
        raise RuntimeError("Solana RPC returned an invalid transaction")  # noqa: TRY004 -- remote service error
    transaction = result.get("transaction")
    signatures = transaction.get("signatures") if isinstance(transaction, dict) else None
    if not isinstance(signatures, list) or not signatures or signatures[0] != signature:
        raise RuntimeError("Solana RPC returned a transaction with a different or missing signature")
    return result


def historical_price(mint, block_time):
    """Return the last USD observation at or before the block, within two hours.

    Source is the global CoinGecko asset chart, not a particular Solana pool.
    Unsupported mints, unavailable times or an empty window return None.
    """
    coin_id = COIN_IDS.get(mint)
    if coin_id is None or block_time is None:
        return None
    if type(block_time) is not int or block_time < 0:
        raise ValueError("block_time must be a nonnegative Unix timestamp in seconds")
    pro_key = os.environ.get("COINGECKO_PRO_API_KEY")
    demo_key = os.environ.get("COINGECKO_DEMO_API_KEY")
    host = _PRO_HOST if pro_key else _DEMO_HOST
    headers = {}
    if pro_key:
        headers["x-cg-pro-api-key"] = pro_key
    elif demo_key:
        headers["x-cg-demo-api-key"] = demo_key
    start = max(0, block_time - MAX_QUOTE_AGE)
    query = urlencode({"vs_currency": "usd", "from": start, "to": block_time, "precision": "full"})
    response = _json_request(
        host, "GET", f"/api/v3/coins/{coin_id}/market_chart/range?{query}", headers=headers,
    )
    prices = response.get("prices")
    if not isinstance(prices, list):
        raise RuntimeError("CoinGecko returned no historical prices array")  # noqa: TRY004 -- remote service error
    latest_ms = -1
    result = None
    for point in prices:
        if not isinstance(point, list) or len(point) != 2:
            raise RuntimeError("CoinGecko returned a malformed price observation")
        time_ms, price = point
        if type(time_ms) is not int or type(price) not in (Decimal, int):
            raise RuntimeError("CoinGecko returned a malformed price observation")
        price = Decimal(price)
        if not price.is_finite() or price < 0:
            raise RuntimeError("CoinGecko returned an invalid USD price")
        if start * 1000 <= time_ms <= block_time * 1000 and time_ms > latest_ms:
            latest_ms = time_ms
            result = {"usd": str(price), "timestamp": time_ms // 1000}
    return result
