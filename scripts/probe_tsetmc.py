import asyncio
import json
import time
from pathlib import Path

import httpx

BASE_URL = "https://cdn.tsetmc.com/api"

OUTPUT_DIR = Path("/tmp/tsetmc_probe")

HEADERS = {
    "User-Agent": "Mozilla/5.0 ArmanSarmaye/1.0",
    "Referer": "https://www.tsetmc.com/",
    "Accept": "application/json",
}

MARKET_WATCH_PARAMS: dict[str, str | int] = {
    "market": 0,
    "paperTypes[0]": 1,
    "paperTypes[1]": 4,
    "industrialGroup": "",
    "showTraded": "false",
    "withBestLimits": "false",
    "hEven": 0,
    "RefID": 0,
}

ENDPOINTS = {
    "market_watch": (
        "/ClosingPrice/GetMarketWatch",
        MARKET_WATCH_PARAMS,
    ),
    "static_data": (
        "/StaticData/GetStaticData",
        {},
    ),
    "bourse_overview": (
        "/MarketData/GetMarketOverview/1",
        {},
    ),
    "fara_overview": (
        "/MarketData/GetMarketOverview/2",
        {},
    ),
}


async def probe_endpoint(
    client: httpx.AsyncClient,
    name: str,
    path: str,
    params: dict[str, str | int],
) -> None:

    print(f"\n{'=' * 60}")
    print(f"Testing: {name}")
    print(f"Endpoint: {path}")

    start = time.perf_counter()

    try:
        response = await client.get(
            BASE_URL + path,
            params=params,
        )

        elapsed = time.perf_counter() - start

        print(f"URL: {response.url}")
        print(f"HTTP status: {response.status_code}")
        print(f"Duration: {elapsed:.2f}s")
        print(
            "Content-Type:",
            response.headers.get("content-type"),
        )
        print(f"Response size: {len(response.content)} bytes")

        output_file = OUTPUT_DIR / f"{name}.json"

        output_file.write_bytes(response.content)

        print(f"Saved to: {output_file}")

        if response.status_code != 200:
            print("FAILED: Unexpected HTTP status")
            print(response.text[:500])
            return

        try:
            data = response.json()

        except ValueError:
            print("FAILED: Response is not valid JSON")
            print(response.text[:500])
            return

        if isinstance(data, dict):
            print("Top-level keys:", list(data.keys()))

            for key, value in data.items():
                if isinstance(value, list):
                    print(f"{key}: {len(value)} items")

                    if value:
                        print("First item:")
                        print(
                            json.dumps(
                                value[0],
                                ensure_ascii=False,
                                indent=2,
                            )[:3000]
                        )

                elif isinstance(value, dict):
                    print(f"{key} keys:", list(value.keys()))

                else:
                    print(f"{key}: {value}")

        else:
            print("Response type:", type(data).__name__)

        print("SUCCESS: HTTP and JSON verification")

    except httpx.RequestError as exc:
        print(f"FAILED: {type(exc).__name__}")
        print(f"Error: {exc}")
        print(f"Details: {exc!r}")


async def main() -> None:

    await asyncio.to_thread(
        OUTPUT_DIR.mkdir,
        parents=True,
        exist_ok=True,
    )

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(
            15,
            connect=5,
            pool=5,
        ),
        headers=HEADERS,
    ) as client:
        for name, (path, params) in ENDPOINTS.items():
            await probe_endpoint(
                client,
                name,
                path,
                params,
            )


if __name__ == "__main__":
    asyncio.run(main())
