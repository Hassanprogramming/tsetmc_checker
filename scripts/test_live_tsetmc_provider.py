import asyncio
import time
from collections import Counter

from market.infrastructure.providers.tsetmc import (
    TSETMCProvider,
)


async def main() -> None:

    provider = TSETMCProvider()

    start = time.perf_counter()

    rows = await provider.fetch_market_watch()

    elapsed = time.perf_counter() - start

    print("\n" + "=" * 70)
    print("LIVE TSETMC PROVIDER TEST")
    print("=" * 70)

    print(
        "Execution time:",
        f"{elapsed:.2f} seconds",
    )

    print(
        "Total instruments:",
        len(rows),
    )

    print(
        "Instruments with trades:",
        sum(row.trade_count > 0 for row in rows),
    )

    print(
        "Trading dates:",
        {row.trade_date for row in rows},
    )

    print(
        "Security types:",
        dict(Counter(row.security_type_code for row in rows)),
    )

    print("\nSAMPLE MARKET DATA")

    for row in rows[:10]:
        print(
            f"{row.symbol} | "
            f"Last: {row.last_price} | "
            f"Close: {row.close_price} | "
            f"Volume: {row.volume} | "
            f"Date: {row.trade_date}"
        )

    print("\nLIVE PROVIDER TEST COMPLETED")


if __name__ == "__main__":
    asyncio.run(main())
