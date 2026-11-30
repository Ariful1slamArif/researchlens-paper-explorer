from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field


class Paper(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    authors: list[str]
    abstract: str
    published: date
    category: str
    source: Literal["sample", "arxiv"]
    source_url: str
    pdf_url: str | None = None
    summary: str
    keywords: list[str]
    analysis_label: str
    is_sample_data: bool


class PaperSave(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._/-]+$")
    title: str = Field(min_length=3, max_length=500)
    authors: list[str] = Field(min_length=1, max_length=30)
    abstract: str = Field(min_length=1, max_length=20000)
    published: date
    category: str = Field(min_length=2, max_length=100)
    source: Literal["sample", "arxiv"]
    source_url: AnyHttpUrl
    pdf_url: AnyHttpUrl | None = None


class PaperSearchResponse(BaseModel):
    items: list[Paper]
    total: int
    page: int
    page_size: int
    source: Literal["demo", "arxiv"]
    notice: str


class LibraryResponse(BaseModel):
    items: list[Paper]
    total: int


class LibrarySaveResponse(BaseModel):
    saved: bool
    paper_id: str
    message: str
