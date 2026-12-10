"""Pydantic internal and page-level data models."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional, Tuple

from pydantic import BaseModel, Field


class FieldSection(str, Enum):
    """Whether a schema field belongs to the document header or line-item table."""

    header = "header"
    line_item = "line_item"


class ValueType(str, Enum):
    """Allowed semantic value types in schema definitions."""

    string = "string"
    date = "date"
    amount = "amount"
    integer = "integer"
    decimal = "decimal"
    currency = "currency"
    percent = "percent"
    boolean = "boolean"
    text = "text"


class SchemaField(BaseModel):
    """Definition of one extractable field in a document schema."""

    name: str
    section: FieldSection = FieldSection.header
    description: str
    synonyms: List[str] = Field(default_factory=list)
    value_type: ValueType = ValueType.string
    format_hint: Optional[str] = None
    validation_regex: Optional[str] = None
    required: bool = False


class DocumentSchema(BaseModel):
    """Complete schema and classification metadata for one document type."""

    doc_type: str
    display_name: str
    profile: str
    classification_keywords: List[Tuple[str, float]] = Field(default_factory=list)
    fields: List[SchemaField] = Field(default_factory=list)


class SchemaSummary(BaseModel):
    """Compact summary of a loaded document schema for GET /schemas."""

    doc_type: str
    display_name: str
    total_fields: int
    header_fields: int
    line_item_fields: int
    required_fields: int


class RetrievedFieldHit(BaseModel):
    """One field definition returned by a semantic KB search query."""

    doc_type: str
    field: SchemaField
    similarity: float


class PageMode(str, Enum):
    """Whether a PDF page was processed from native text or rendered image + OCR."""

    text = "text"
    image = "image"


class WordBox(BaseModel):
    """A recognized word or line snippet with normalized [x0, y0, x1, y1] coordinates."""

    text: str
    bbox: List[float]
    confidence: Optional[float] = None


class PreprocessingInfo(BaseModel):
    """Record of geometric/image corrections applied to an image-mode page."""

    rotation_applied: int = 0
    deskew_angle: float = 0.0
    border_cropped: bool = False


class PageData(BaseModel):
    """Structured representation of one ingested PDF page."""

    page_no: int
    mode: PageMode
    text: str = ""
    image_png: Optional[bytes] = Field(default=None, repr=False)
    words: List[WordBox] = Field(default_factory=list)
    preprocessing: PreprocessingInfo = Field(default_factory=PreprocessingInfo)
    has_full_page_image: bool = False
    text_quality_poor: bool = False
