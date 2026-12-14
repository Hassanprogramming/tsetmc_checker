import json
from collections import Counter
from pathlib import Path
from typing import Any

BASE_DIR = Path("/tmp/tsetmc_probe")


def load_json(filename: str) -> dict[str, Any]:
    data = json.loads((BASE_DIR / filename).read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {filename}")

    return data


market = load_json("market_watch.json")
static = load_json("static_data.json")
bourse = load_json("bourse_overview.json")
fara = load_json("fara_overview.json")

rows = market["marketwatch"]


def section(title: str) -> None:
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


# 1. Total records

section("TOTAL MARKET RECORDS")

print("Total instruments:", len(rows))


# 2. Market flow distribution

section("MARKET FLOW DISTRIBUTION")

flows = Counter(row.get("flow") for row in rows)

for flow, count in flows.most_common():
    print(f"Flow {flow}: {count}")


# 3. Security type distribution

section("SECURITY TYPE DISTRIBUTION")

security_types = Counter(row.get("yVal") for row in rows)

for security_type, count in security_types.most_common():
    print(f"yVal {security_type}: {count}")


# 4. Combined flow and security types

section("FLOW AND SECURITY TYPE DISTRIBUTION")

combinations = Counter((row.get("flow"), row.get("yVal")) for row in rows)

for (flow, security_type), count in combinations.most_common():
    print(f"Flow={flow}, yVal={security_type}: {count}")


# 5. Trade dates

section("TRADE DATE DISTRIBUTION")

dates = Counter(row.get("dEven") for row in rows)

for trade_date, count in dates.most_common():
    print(f"dEven={trade_date}: {count}")

print(
    "Bourse trading date:",
    bourse["marketOverview"]["marketActivityDEven"],
)

print(
    "Fara Bourse trading date:",
    fara["marketOverview"]["marketActivityDEven"],
)


# 6. Financial field comparison

section("FINANCIAL FIELD COMPARISON")

field_pairs = [
    ("pdv", "pDrCotVal"),
    ("pcl", "pClosing"),
    ("qtj", "qTotTran5J"),
    ("qtc", "qTotCap"),
    ("ztt", "zTotTran"),
]

for short_field, long_field in field_pairs:
    short_nonzero = sum(row.get(short_field) not in (None, 0) for row in rows)

    long_nonzero = sum(row.get(long_field) not in (None, 0) for row in rows)

    different = sum(row.get(short_field) != row.get(long_field) for row in rows)

    short_missing = sum(short_field not in row for row in rows)

    long_missing = sum(long_field not in row for row in rows)

    print(f"\n{short_field} vs {long_field}")

    print(f"  {short_field} nonzero: {short_nonzero}")
    print(f"  {long_field} nonzero: {long_nonzero}")
    print(f"  Different values: {different}")
    print(f"  {short_field} missing: {short_missing}")
    print(f"  {long_field} missing: {long_missing}")


# 7. Identifier comparison

section("INSTRUMENT IDENTIFIERS")

for field in ("insCode", "insID", "cIsin"):
    present = sum(field in row for row in rows)

    populated = sum(row.get(field) not in (None, "") for row in rows)

    print(f"{field}: present={present}, populated={populated}")


# 8. Static data categories

section("STATIC DATA TYPES")

static_types = Counter(item.get("type") for item in static["staticData"])

for static_type, count in static_types.most_common():
    print(f"{static_type}: {count}")


# 9. Static data structure

section("STATIC DATA SAMPLE STRUCTURES")

seen = set()

for item in static["staticData"]:
    static_type = item.get("type")

    if static_type in seen:
        continue

    seen.add(static_type)

    print(f"\nType: {static_type}")
    print("Keys:", list(item.keys()))

    for key, value in item.items():
        if isinstance(value, list):
            print(f"  {key}: list with {len(value)} items")

            if value:
                print(f"  First item: {str(value[0])[:500]}")

        elif isinstance(value, dict):
            print(f"  {key}: dict with keys {list(value.keys())}")

        else:
            print(f"  {key}: {str(value)[:100]}")


# 10. Required field types

section("WIRE FIELD TYPES")

required_fields = [
    "insCode",
    "insID",
    "cIsin",
    "lva",
    "lvc",
    "csv",
    "yVal",
    "flow",
    "dEven",
    "pf",
    "pmx",
    "pmn",
    "pdv",
    "pcl",
    "py",
    "qtj",
    "qtc",
    "ztt",
]

for field in required_fields:
    types = Counter(type(row[field]).__name__ if field in row else "MISSING" for row in rows)

    print(f"{field}: {dict(types)}")


# 11. Representative instruments

section("SAMPLE INSTRUMENTS BY SECURITY TYPE")

seen_security_types = set()

for row in rows:
    security_type = row.get("yVal")

    if security_type in seen_security_types:
        continue

    seen_security_types.add(security_type)

    print(
        {
            "symbol": row.get("lva"),
            "name": row.get("lvc"),
            "flow": row.get("flow"),
            "yVal": security_type,
            "dEven": row.get("dEven"),
            "insID": row.get("insID"),
            "pdv": row.get("pdv"),
            "pcl": row.get("pcl"),
            "qtj": row.get("qtj"),
        }
    )
