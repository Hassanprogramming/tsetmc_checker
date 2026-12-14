import json
from pathlib import Path

FIXTURE_PATH = Path("tests/fixtures/market_watch.json")


FIELD_MAPPING = {
    "cIsin": "insID",
    "pDrCotVal": "pdv",
    "pClosing": "pcl",
    "qTotTran5J": "qtj",
    "qTotCap": "qtc",
    "zTotTran": "ztt",
}


def main() -> None:

    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    for row in data["marketwatch"]:
        for old_field, new_field in FIELD_MAPPING.items():
            if old_field in row:
                if new_field in row:
                    raise ValueError(f"Both {old_field} and {new_field} already exist")

                row[new_field] = row.pop(old_field)

        # Preserve the old WireRow defaults
        # for synthetic fixture compatibility.
        row.setdefault("flow", 1)
        row.setdefault("insID", "")

    FIXTURE_PATH.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print("Fixture migrated successfully")


if __name__ == "__main__":
    main()
