"""TSETMC CDN JSON adapter.

Wire numbers are decoded directly into Decimal.
"""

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

from core.domain.errors import (
    DomainValidationError,
    ProviderError,
    TransientProviderError,
)
from market.domain.entities import MarketWatchBatch, MarketWatchRow

logger = structlog.stdlib.get_logger(__name__)


SUPPORTED_MARKET_FLOWS = frozenset({1, 2})

SUPPORTED_SECURITY_TYPES = frozenset(
    {
        "300",
        "303",
        "305",
    }
)


SECURITY_NAMES: dict[str, str] = {
    "300": "سهام بورس",
    "303": "سهام فرابورس",
    "305": "صندوق سرمایه گذاری",
}


class WireRow(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="ignore",
    )

    # Instrument identification
    insCode: int | StrictStr
    insID: StrictStr

    # Instrument information
    lva: StrictStr
    lvc: StrictStr

    # Classification
    csv: StrictStr
    yVal: int | StrictStr
    flow: int

    # Prices
    pf: Decimal | int
    pmx: Decimal | int
    pmn: Decimal | int
    pdv: Decimal | int
    pcl: Decimal | int
    py: Decimal | int

    # Trading information
    qtj: Decimal | int
    qtc: Decimal | int
    ztt: Decimal | int

    # Trading date
    dEven: int | StrictStr | None = None


def normalize_industry_code(value: str | int) -> str:
    text = str(value).strip()

    if text.isascii() and text.isdigit():
        return text.zfill(2)

    return text


def wire_date(value: object) -> date:
    text = str(value).strip()

    if len(text) != 8 or not text.isascii() or not text.isdigit():
        raise ValueError(f"Invalid trading date: {value!r}")

    return datetime.strptime(
        text,
        "%Y%m%d",
    ).date()


def integer(value: Decimal | int) -> int:
    number = Decimal(value)

    if isinstance(value, bool) or not number.is_finite() or number != number.to_integral_value():
        raise ValueError("Quantity must be integral")

    return int(number)


def resolve_trade_date(
    row: WireRow,
    metadata: dict[str, Any],
) -> date:

    candidates = (
        row.dEven,
        metadata.get("trade_dates", {}).get(str(row.flow)),
        metadata.get("trade_date"),
    )

    for candidate in candidates:
        if candidate in (None, 0, "0", ""):
            continue

        return wire_date(candidate)

    raise ValueError(f"No trading date for flow={row.flow}, insCode={row.insCode}")


def parse_market_watch(
    payload: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> list[MarketWatchRow]:

    try:
        data = json.loads(
            payload,
            parse_float=Decimal,
        )

        rows = data["marketwatch"]

        if not isinstance(rows, list) or not rows:
            raise ValueError("No market rows")

    except (ValueError, KeyError, TypeError) as exc:
        raise ProviderError("Market response is empty or invalid") from exc

    context = metadata if metadata is not None else data

    industry_names: dict[str, str] = {}
    security_names = SECURITY_NAMES.copy()

    for item in context.get("staticData", []):
        if not isinstance(item, dict):
            continue

        name = item.get("name")

        if not isinstance(name, str):
            continue

        code = str(item.get("code", "")).strip()

        if item.get("type") == "IndustrialGroup":
            industry_names[normalize_industry_code(code)] = name.strip()

        elif item.get("type") in {
            "SecurityType",
            "TypeOfSecurity",
            "YVal",
        }:
            security_names[code] = name.strip()

    result: list[MarketWatchRow] = []

    filtered_count = 0
    invalid_count = 0

    for index, raw in enumerate(rows):
        try:
            row = WireRow.model_validate(raw)

            security_code = str(row.yVal).strip()

            if (
                row.flow not in SUPPORTED_MARKET_FLOWS
                or security_code not in SUPPORTED_SECURITY_TYPES
            ):
                filtered_count += 1
                continue

            industry_code = normalize_industry_code(row.csv)

            trade_date = resolve_trade_date(
                row,
                context,
            )

            result.append(
                MarketWatchRow(
                    ins_code=str(row.insCode),
                    isin=row.insID.strip(),
                    symbol=row.lva.strip(),
                    name=row.lvc.strip(),
                    industry_code=industry_code,
                    industry_name=industry_names.get(
                        industry_code,
                        industry_code,
                    ),
                    security_type_code=security_code,
                    security_type_name=security_names.get(
                        security_code,
                        security_code,
                    ),
                    trade_date=trade_date,
                    open=Decimal(row.pf),
                    high=Decimal(row.pmx),
                    low=Decimal(row.pmn),
                    last_price=Decimal(row.pdv),
                    close_price=Decimal(row.pcl),
                    yesterday_close=Decimal(row.py),
                    volume=integer(row.qtj),
                    value=Decimal(row.qtc),
                    trade_count=integer(row.ztt),
                )
            )

        except ValidationError as exc:
            invalid_count += 1

            logger.warning(
                "market_wire_validation_failed",
                row_index=index,
                errors=exc.errors(
                    include_input=False,
                    include_url=False,
                ),
            )

        except (
            DomainValidationError,
            ValueError,
            TypeError,
            OverflowError,
        ) as exc:
            invalid_count += 1

            logger.warning(
                "market_row_skipped",
                row_index=index,
                reason=type(exc).__name__,
                detail=str(exc),
            )

    logger.info(
        "market_watch_parsed",
        received=len(rows),
        accepted=len(result),
        filtered=filtered_count,
        invalid=invalid_count,
    )

    if not result:
        raise ProviderError("Market response contains no usable rows")

    return MarketWatchBatch(
        result,
        received=len(rows) - filtered_count,
    )


class TSETMCProvider:
    def __init__(
        self,
        base_url: str = "https://cdn.tsetmc.com/api",
        *,
        attempts: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:

        self.base_url = base_url.rstrip("/")
        self.attempts = attempts
        self.transport = transport

    async def _get(
        self,
        client: httpx.AsyncClient,
        path: str,
        **params: str | int,
    ) -> str:

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.attempts),
            wait=wait_random_exponential(
                multiplier=0.25,
                max=3,
            ),
            retry=retry_if_exception_type(TransientProviderError),
            reraise=True,
        ):
            with attempt:
                try:
                    response = await client.get(
                        self.base_url + path,
                        params=params,
                    )

                except httpx.TransportError as exc:
                    logger.warning(
                        "tsetmc_network_failure",
                        endpoint=path,
                        attempt=(attempt.retry_state.attempt_number),
                        error=str(exc),
                    )

                    raise TransientProviderError(f"TSETMC network failure: {path}") from exc

                status = response.status_code

                logger.debug(
                    "tsetmc_http_response",
                    endpoint=path,
                    status_code=status,
                    response_size=len(response.content),
                    attempt=(attempt.retry_state.attempt_number),
                )

                if status >= 500 or status == 408:
                    raise TransientProviderError(f"TSETMC transient failure: {path}, HTTP {status}")

                if status == 429:
                    logger.warning(
                        "tsetmc_rate_limited",
                        endpoint=path,
                        retry_after=response.headers.get("Retry-After"),
                    )

                    raise ProviderError(f"TSETMC rate limited: {path}")

                if status != 200:
                    raise ProviderError(f"TSETMC rejected request: {path}, HTTP {status}")

                return response.text

        raise ProviderError(f"TSETMC request did not complete: {path}")

    async def fetch_market_watch(
        self,
    ) -> list[MarketWatchRow]:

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
            timeout=httpx.Timeout(
                15,
                connect=5,
                pool=5,
            ),
            transport=self.transport,
            headers={
                "User-Agent": ("Mozilla/5.0 ArmanSarmaye/1.0"),
                "Referer": "https://www.tsetmc.com/",
                "Accept": "application/json",
            },
        ) as client:
            payload, static, bourse, fara = await asyncio.gather(
                self._get(
                    client,
                    "/ClosingPrice/GetMarketWatch",
                    **params,
                ),
                self._get(
                    client,
                    "/StaticData/GetStaticData",
                ),
                self._get(
                    client,
                    "/MarketData/GetMarketOverview/1",
                ),
                self._get(
                    client,
                    "/MarketData/GetMarketOverview/2",
                ),
            )

        try:
            metadata = json.loads(static)

            metadata["trade_dates"] = {
                "1": json.loads(bourse)["marketOverview"]["marketActivityDEven"],
                "2": json.loads(fara)["marketOverview"]["marketActivityDEven"],
            }

        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderError("Market metadata is invalid") from exc

        return parse_market_watch(
            payload,
            metadata=metadata,
        )


class FixtureProvider:
    def __init__(self, path: Path) -> None:
        self.path = path

    async def fetch_market_watch(
        self,
    ) -> list[MarketWatchRow]:

        try:
            payload = await asyncio.to_thread(
                self.path.read_text,
                encoding="utf-8",
            )

        except OSError as exc:
            raise ProviderError("Market fixture cannot be read") from exc

        return parse_market_watch(payload)
