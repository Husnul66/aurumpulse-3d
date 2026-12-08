from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


AssetSymbol = Literal["BTC", "XAU", "USDTRY", "EURTRY"]


class AlertCreate(BaseModel):
    symbol: str = Field(
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9.^=_-]+$",
    )
    min_price: float = Field(gt=0)
    max_price: float = Field(gt=0)
    email: str = Field(min_length=3, max_length=320)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_price_range(self) -> "AlertCreate":
        if self.min_price >= self.max_price:
            raise ValueError("min_price max_price değerinden küçük olmalı")
        return self


class AlertUpdate(BaseModel):
    symbol: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9.^=_-]+$",
    )
    min_price: float | None = Field(default=None, gt=0)
    max_price: float | None = Field(default=None, gt=0)
    email: str | None = Field(default=None, min_length=3, max_length=320)
    is_active: bool | None = None

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None

    @model_validator(mode="after")
    def validate_update(self) -> "AlertUpdate":
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} null olamaz")

        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price >= self.max_price
        ):
            raise ValueError("min_price max_price değerinden küçük olmalı")
        return self


class AlertResponse(BaseModel):
    id: int
    symbol: str
    min_price: float
    max_price: float
    email: str
    is_active: bool
    last_triggered_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MarketPriceResponse(BaseModel):
    symbol: AssetSymbol
    price: float
    change_24h: float
    high_24h: float = Field(default=0.0, ge=0)
    low_24h: float = Field(default=0.0, ge=0)
    volume_24h: float = Field(default=0.0, ge=0)
    cache_status: Literal["HIT", "MISS"]
    latency_ms: float = Field(ge=0)


class MarketHistoryResponse(BaseModel):
    symbol: str
    price: float
    change_24h: float
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MarketAnalysisJSON(BaseModel):
    sentiment: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    reason_summary: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    action_recommendation: str


class RAGUploadRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=1_000_000)


class RAGUploadResponse(BaseModel):
    title: str
    chunks_created: int


class RAGSearchResult(BaseModel):
    text: str
    title: str
    score: float = Field(ge=0, le=1)


class MarketAnalysisTestRequest(BaseModel):
    symbol: AssetSymbol
    current_price: float = Field(gt=0)
    threshold_info: str = Field(min_length=1, max_length=2_000)
    url: str | None = None


class MarketAnalysisTestResponse(BaseModel):
    scraped_news: dict[str, str]
    rag_matches: list[RAGSearchResult]
    rag_score: float = Field(ge=0, le=1)
    analysis: MarketAnalysisJSON


class TriggerLogResponse(BaseModel):
    id: int
    alert_id: int
    triggered_price: float
    direction: Literal["ABOVE", "BELOW"]
    ai_summary_json: str
    screenshot_path: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
