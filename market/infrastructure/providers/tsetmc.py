"""TSETMC CDN JSON adapter. Wire numbers are decoded directly into Decimal."""

import asyncio
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import structlog
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from core.domain.errors import DomainValidationError, ProviderError, TransientProviderError
from market.domain.entities import MarketWatchBatch, MarketWatchRow

logger = structlog.stdlib.get_logger(__name__)


class WireRow(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")
    insCode: int | StrictStr
    lva: StrictStr
    lvc: StrictStr
    csv: StrictStr
    yVal: int | StrictStr
    pf: Decimal | int
    pmx: Decimal | int
    pmn: Decimal | int
    pDrCotVal: Decimal | int
    pClosing: Decimal | int
    py: Decimal | int
    qTotTran5J: Decimal | int
    qTotCap: Decimal | int
    zTotTran: Decimal | int
    cIsin: StrictStr = ""
    dEven: int | StrictStr | None = None
    flow: int = 1


def wire_date(value: object) -> date:
    text = str(value)
    return datetime.strptime(text, "%Y%m%d").date()


def integer(value: Decimal | int) -> int:
    if isinstance(value, bool) or Decimal(value) != Decimal(value).to_integral_value():
        raise ValueError("quantity must be integral")
    return int(value)


def parse_market_watch(
    payload: str, *, metadata: dict[str, Any] | None = None
) -> list[MarketWatchRow]:
    try:
        data = json.loads(payload, parse_float=Decimal)
        rows = data["marketwatch"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("No market rows")
    except (ValueError, KeyError, TypeError) as exc:
        raise ProviderError("Market response is empty or invalid") from exc
    context = metadata or data
    industry_names: dict[str, str] = {}
    security_names: dict[str, str] = {"300": "سهام", "305": "صندوق سرمایه گذاری"}
    for item in context.get("staticData", []):
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            code = str(item.get("code", "")).strip()
            if item.get("type") == "IndustrialGroup":
                industry_names[code] = item["name"]
            elif item.get("type") in {"SecurityType", "TypeOfSecurity", "YVal"}:
                security_names[code] = item["name"]
    result: list[MarketWatchRow] = []
    for index, raw in enumerate(rows):
        try:
            row = WireRow.model_validate(raw)
            industry_code, security_code = row.csv.strip(), str(row.yVal).strip()
            date_value = (
                row.dEven
                or context.get("trade_dates", {}).get(str(row.flow))
                or context.get("trade_date")
            )
            result.append(
                MarketWatchRow(
                    ins_code=str(row.insCode),
                    isin=row.cIsin,
                    symbol=row.lva.strip(),
                    name=row.lvc.strip(),
                    industry_code=industry_code,
                    industry_name=industry_names.get(industry_code, industry_code),
                    security_type_code=security_code,
                    security_type_name=security_names.get(security_code, security_code),
                    trade_date=wire_date(date_value),
                    open=Decimal(row.pf),
                    high=Decimal(row.pmx),
                    low=Decimal(row.pmn),
                    last_price=Decimal(row.pDrCotVal),
                    close_price=Decimal(row.pClosing),
                    yesterday_close=Decimal(row.py),
                    volume=integer(row.qTotTran5J),
                    value=Decimal(row.qTotCap),
                    trade_count=integer(row.zTotTran),
                )
            )
        except (
            ValidationError,
            DomainValidationError,
            ValueError,
            TypeError,
            OverflowError,
        ) as exc:
            logger.warning("market_row_skipped", row_index=index, reason=type(exc).__name__)
    if not result:
        raise ProviderError("Market response contains no usable rows")
    return MarketWatchBatch(result, received=len(rows))


class TSETMCProvider:
    def __init__(
        self,
        base_url: str = "https://cdn.tsetmc.com/api",
        *,
        attempts: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url, self.attempts, self.transport = base_url.rstrip("/"), attempts, transport

    async def _get(self, client: httpx.AsyncClient, path: str, **params: str | int) -> str:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.attempts),
            wait=wait_random_exponential(multiplier=0.25, max=3),
            retry=retry_if_exception_type(TransientProviderError),
            reraise=True,
        ):
            with attempt:
                try:
                    response = await client.get(self.base_url + path, params=params)
                except httpx.TransportError as exc:
                    raise TransientProviderError("Market provider network failure") from exc
                if response.status_code >= 500:
                    raise TransientProviderError("Market provider server failure")
                if response.status_code != 200:
                    raise ProviderError("Market provider rejected request")
                return response.text
        raise ProviderError("Market request did not complete")

    async def fetch_market_watch(self) -> list[MarketWatchRow]:
        params: dict[str, str | int] = {
            "market": 0,
            "paperTypes[0]": 1,
            "paperTypes[1]": 4,
            "industrialGroup": "",
            "showTraded": "false",
            "withBestLimits": "false",
            "hEven": 0,
            "RefID": 0,
        }
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15, connect=5, pool=5),
            transport=self.transport,
            headers={
                "User-Agent": "Mozilla/5.0 ArmanSarmaye/1.0",
                "Referer": "https://www.tsetmc.com/",
            },
        ) as client:
            payload, static, bourse, fara = await asyncio.gather(
                self._get(client, "/ClosingPrice/GetMarketWatch", **params),
                self._get(client, "/StaticData/GetStaticData"),
                self._get(client, "/MarketData/GetMarketOverview/1"),
                self._get(client, "/MarketData/GetMarketOverview/2"),
            )
        try:
            metadata = json.loads(static)
            metadata["trade_dates"] = {
                "1": json.loads(bourse)["marketOverview"]["marketActivityDEven"],
                "2": json.loads(fara)["marketOverview"]["marketActivityDEven"],
            }
        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderError("Market metadata is invalid") from exc
        return parse_market_watch(payload, metadata=metadata)


class FixtureProvider:
    def __init__(self, path: Path) -> None:
        self.path = path

    async def fetch_market_watch(self) -> list[MarketWatchRow]:
        try:
            payload = await asyncio.to_thread(self.path.read_text, encoding="utf-8")
        except OSError as exc:
            raise ProviderError("Market fixture cannot be read") from exc
        return parse_market_watch(payload)
