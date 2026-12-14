import asyncio
import csv
import json
from datetime import date
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from core.container import build_market_repositories
from core.domain.errors import DomainValidationError
from market.domain.entities import TradingHoliday


class Command(BaseCommand):
    help = "Upsert trading holidays from CSV (date,description) or a JSON array"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("path", type=Path)

    def handle(self, *args: Any, **options: Any) -> None:
        path: Path = options["path"]
        try:
            with path.open(encoding="utf-8-sig", newline="") as source:
                rows = (
                    json.load(source)
                    if path.suffix.lower() == ".json"
                    else list(csv.DictReader(source))
                )
            holidays = [
                TradingHoliday(
                    date=date.fromisoformat(row["date"] if isinstance(row, dict) else row),
                    description=row.get("description", "") if isinstance(row, dict) else "",
                )
                for row in rows
            ]
        except (OSError, ValueError, TypeError, KeyError, DomainValidationError) as exc:
            raise CommandError("Invalid holiday file; use ISO YYYY-MM-DD dates") from exc
        saved = asyncio.run(build_market_repositories().holidays.upsert(holidays))
        self.stdout.write(self.style.SUCCESS(f"Upserted {len(saved)} trading holidays"))
