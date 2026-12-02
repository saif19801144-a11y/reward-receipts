# إيصال · Reward Receipts

An Arabic, read-only viewer for people paid in tokens on Solana. Paste a transaction signature and a recipient's public **owner** address. The receipt shows the exact positive net change for each SPL mint and, when available, its estimated USD value near the time of the transfer. Open **عرض مثال عام** to inspect a saved public transaction offline. This example belongs to a third party.

## Run locally

From this directory, run the following with Python 3.10 or later. The app uses the Python standard library.

```sh
python app.py
```

Open <http://127.0.0.1:8765/>. In Windows PowerShell, `py -3 app.py` also works. The server listens only on the local machine. Live checks send the public signature to Solana and the supported asset ID and time window to CoinGecko. No wallet connection, signing, or account is needed.

The public API works within the provider's rate and history limits. Optional CoinGecko API keys can be set in the process environment using the names in [.env.example](.env.example). The server sends each key only to its corresponding provider host.

## How Solana is used

The tool requests a finalized transaction from the [Solana mainnet RPC](https://solana.com/docs/rpc/http/gettransaction), checks its first signature and execution result, and sums integer token balances by program-recorded owner and mint before and after execution. This handles transfers between an owner's accounts, newly created token accounts and changes of token account ownership. Duplicate indexes, contradictory precision and missing token ownership cause an error. Native SOL changes, fees and rent fall outside the SPL balance calculation.

A swap, a mint or a change of authority can also increase a balance. To record a reward, match the receipt to the sponsor's award notice and payment reference. An increase alone does not identify the payer or establish why it was paid.

Quantities describe public base units adjusted by mint decimals. Token-2022 extensions can use a display multiplier or confidential balances, so a wallet's displayed quantity can differ.

## How CoinGecko API is used

Prices come from the [CoinGecko historical market chart](https://docs.coingecko.com/reference/coins-id-market-chart-range). The server maps known Solana mints for USDC, USDT and wrapped SOL to their CoinGecko asset IDs. It chooses the latest USD observation at or before the block timestamp within a two-hour window. It shows the observation time and uses decimal arithmetic for the estimate. Unknown mints, missing timestamps, empty windows and provider outages each have their own display state. A stablecoin can trade away from one dollar.

This is a global market reference. It does not measure the proceeds of an actual sale or the amount a particular pool could deliver.

## Verify

```sh
python -B -m unittest discover -s tests -v
```

The saved example's public identifiers and source are in [examples/source.json](examples/source.json). Its recorded chain response is in [examples/mainnet-transaction.json](examples/mainnet-transaction.json). Re-entering the two public identifiers in the form repeats the lookup live, subject to provider availability.

## Screenshots

The [15-second demo](media/demo.webm) follows a public 0.05 USDC transfer from lookup to receipt. English captions accompany the Arabic interface.

![Arabic transaction lookup form](media/lookup.png)

![Public transaction receipt with amount and historical USD price](media/receipt.png)
