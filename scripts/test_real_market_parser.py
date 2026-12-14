import json
from collections import Counter
from pathlib import Path
from typing import Any

from market.infrastructure.providers.tsetmc import (
    parse_market_watch,
)

BASE_DIR = Path("/tmp/tsetmc_probe")


def load_json(filename: str) -> dict[str, Any]:
    data = json.loads((BASE_DIR / filename).read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {filename}")

    return data


def main() -> None:

    payload = (BASE_DIR / "market_watch.json").read_text(encoding="utf-8")

    static = load_json("static_data.json")

    bourse = load_json("bourse_overview.json")

    fara = load_json("fara_overview.json")

    static["trade_dates"] = {
        "1": bourse["marketOverview"]["marketActivityDEven"],
        "2": fara["marketOverview"]["marketActivityDEven"],
    }

    rows = parse_market_watch(
        payload,
        metadata=static,
    )

    print("\n" + "=" * 70)
    print("REAL MARKET PARSER RESULTS")
    print("=" * 70)

    print(
        "Accepted instruments:",
        len(rows),
    )

    print(
        "Nonzero last prices:",
        sum(row.last_price > 0 for row in rows),
    )

    print(
        "Nonzero closing prices:",
        sum(row.close_price > 0 for row in rows),
    )

    print(
        "Instruments with trades:",
        sum(row.trade_count > 0 for row in rows),
    )

    print(
        "Instruments with ISIN:",
        sum(bool(row.isin) for row in rows),
    )

    print(
        "Trading dates:",
        {row.trade_date for row in rows},
    )

    print("\nSECURITY TYPES")

    security_types = Counter(row.security_type_code for row in rows)

    for code, count in security_types.items():
        print(f"{code}: {count}")

    print("\nSAMPLE INSTRUMENTS")

    for row in rows[:10]:
        print(
            {
                "ins_code": row.ins_code,
                "symbol": row.symbol,
                "name": row.name,
                "isin": row.isin,
                "industry": row.industry_name,
                "security_type": row.security_type_name,
                "last_price": row.last_price,
                "close_price": row.close_price,
                "volume": row.volume,
                "value": row.value,
                "trade_count": row.trade_count,
                "trade_date": row.trade_date,
            }
        )


if __name__ == "__main__":
    main()
