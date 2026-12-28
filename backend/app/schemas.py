from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ReportCreate(BaseModel):
    category: str = Field(min_length=3, max_length=40)
    description: str = Field(min_length=10, max_length=1000)
    latitude: float = Field(ge=18.8, le=19.5)
    longitude: float = Field(ge=72.7, le=73.2)


class VoteCreate(BaseModel):
    vote: str = Field(pattern="^(confirm|inaccurate)$")


class FlagCreate(BaseModel):
    reason: str = Field(pattern="^(misleading|abuse|privacy|duplicate|other)$")
    details: str | None = Field(default=None, max_length=500)


class ModerationCreate(BaseModel):
    action: str = Field(pattern="^(approve|reject|remove)$")
    note: str | None = Field(default=None, max_length=500)


class AdvisoryCreate(BaseModel):
    title: str = Field(min_length=5, max_length=160)
    description: str = Field(min_length=10, max_length=1000)
    area: str = Field(min_length=2, max_length=120)
    source_url: HttpUrl
    published_at: datetime
    expires_at: datetime | None = None

    @field_validator("source_url")
    @classmethod
    def require_https_source(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("Advisory sources must use HTTPS")
        return value


class SuspendCreate(BaseModel):
    note: str = Field(min_length=5, max_length=500)


class FlagReviewCreate(BaseModel):
    action: str = Field(pattern="^(keep|remove)$")
    note: str | None = Field(default=None, max_length=500)


class ReportOutput(BaseModel):
    id: UUID
    category: str
    description: str
    latitude: float
    longitude: float
    status: str
    source: str
    confirms: int
    disputes: int
    flags_count: int
    created_at: datetime
    expires_at: datetime

