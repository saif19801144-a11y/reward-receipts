"""Local-only, read-only SPL receipt viewer. Run with python app.py."""

import argparse
import json
from decimal import Decimal, localcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from providers import COIN_IDS, fetch_transaction, historical_price
from solana_receipt import build_receipt

ROOT = Path(__file__).resolve().parent
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SYMBOLS = {"usd-coin": "USDC", "tether": "USDT", "solana": "WSOL"}
ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}


class UnreportableReceipt(ValueError):
    """The selected transaction cannot establish a public SPL balance change."""


def base58_field(value, size, label):
    if not isinstance(value, str) or not size <= len(value) <= (size * 138 // 100 + 1):
        raise ValueError(label)
    number = 0
    for digit in value:
        if digit not in ALPHABET:
            raise ValueError(label)
        number = number * 58 + ALPHABET.index(digit)
    leading_zeroes = len(value) - len(value.lstrip("1"))
    if leading_zeroes + (number.bit_length() + 7) // 8 != size:
        raise ValueError(label)
    return value


def prepare_receipt(signature, owner, read_tx=fetch_transaction, read_price=historical_price):
    signature = base58_field(signature, 64, "تحقق من معرّف المعاملة على Solana.")
    owner = base58_field(owner, 32, "تحقق من عنوان المالك على Solana.")
    tx = read_tx(signature)
    if tx is None:
        raise LookupError("لم يجد مزوّد Solana معاملة نهائية بهذا المعرّف.")
    try:
        receipt = build_receipt(tx, signature, owner)
    except ValueError as error:
        metadata = tx.get("meta")
        if isinstance(metadata, dict) and metadata.get("err") is not None:
            raise UnreportableReceipt("فشلت المعاملة على الشبكة، فلا يمكن توثيق استلام منها.") from error
        raise UnreportableReceipt("بيانات المعاملة لا تكفي لحساب تغيّر الرصيد بدقة.") from error
    for token in receipt["tokens"]:
        asset = COIN_IDS.get(token["mint"])
        token.update(symbol=SYMBOLS.get(asset), quote=None, estimated_usd=None)
        if not asset:
            token["price_state"] = "unsupported"
            continue
        if receipt["block_time"] is None:
            token["price_state"] = "no_time"
            continue
        try:
            quote = read_price(token["mint"], receipt["block_time"])
        except RuntimeError:
            token["price_state"] = "provider_error"
            continue
        if quote is None:
            token["price_state"] = "no_observation"
            continue
        amount, price = Decimal(token["amount"]), Decimal(quote["usd"])
        with localcontext() as context:
            context.prec = max(28, len(amount.as_tuple().digits) + len(price.as_tuple().digits))
            token["estimated_usd"] = format(amount * price, "f")
        token.update(quote=quote, price_state="available")
    return receipt


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, content, media="application/json"):
        if media == "application/json":
            content = json.dumps(content, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", media + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            filename, media = ASSETS[path]
            self.reply(200, (ROOT / filename).read_bytes(), media)
        elif path == "/api/example":
            sample = ROOT / "examples" / "receipt.json"
            if sample.is_file():
                self.reply(200, json.loads(sample.read_text(encoding="utf-8")))
            else:
                self.reply(404, {"error": "المثال المحفوظ غير متاح."})
        else:
            self.reply(404, {"error": "مسار غير موجود."})

    def do_POST(self):
        if self.path != "/api/receipt":
            return self.reply(404, {"error": "مسار غير موجود."})
        host = self.headers.get("Host", "")
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if host not in allowed or self.headers.get("Origin", f"http://{host}") != f"http://{host}":
            return self.reply(403, {"error": "الطلب متاح من التطبيق المحلي فقط."})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "يتطلب الطلب بيانات JSON."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                return self.reply(400, {"error": "حجم الطلب غير صالح."})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                return self.reply(400, {"error": "الطلب غير صالح."})
            data = prepare_receipt(payload.get("signature"), payload.get("owner"))
        except UnreportableReceipt as error:
            return self.reply(422, {"error": str(error)})
        except ValueError as error:
            return self.reply(400, {"error": str(error)})
        except LookupError as error:
            return self.reply(404, {"error": str(error)})
        except RuntimeError:
            return self.reply(502, {"error": "تعذّر التحقق عبر مزوّد بيانات Solana. أعد المحاولة لاحقًا."})
        self.reply(200, data)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Reward Receipts: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
