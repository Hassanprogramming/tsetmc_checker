from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from market.domain.entities import Industry, SecurityType

type RankingName = Literal["top-value-symbols", "top-value-industries", "top-volatility"]
RANKING_NAMES: tuple[RankingName, ...] = (
    "top-value-symbols",
    "top-value-industries",
    "top-volatility",
)


@dataclass(frozen=True, slots=True)
class SymbolValueRanking:
    id: int
    symbol: str
    name: str
    industry: Industry
    security_type: SecurityType
    value: Decimal


@dataclass(frozen=True, slots=True)
class IndustryValueRanking:
    code: str
    name: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class VolatilityRanking:
    id: int
    symbol: str
    name: str
    volatility: Decimal


type RankingItem = SymbolValueRanking | IndustryValueRanking | VolatilityRanking
