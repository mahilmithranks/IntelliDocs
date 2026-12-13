"""Pydantic internal and page-level data models."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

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


class ClassificationLabel(str, Enum):
    """Allowed per-page document type labels returned by the classifier LLM."""

    invoice = "invoice"
    purchase_order = "purchase_order"
    grn = "grn"
    bill_of_exchange = "bill_of_exchange"
    other = "other"


class PageClassification(BaseModel):
    """LLM classification decision for one PDF page."""

    page: int
    doc_type: ClassificationLabel
    confidence: float
    starts_new_document: bool
    reason: str = ""


class ClassificationResult(BaseModel):
    """Structured LLM classification response across all pages in a PDF."""

    pages: List[PageClassification]


class PageClassificationVotes(BaseModel):
    """Detailed per-page votes from LLM, keywords, and embedding profile."""

    page: int
    llm_type: str
    llm_confidence: float
    keyword_scores: Dict[str, float]
    embedding_scores: Dict[str, float]
    combined_scores: Dict[str, float]
    final_type: str
    type_confidence: float
    starts_new_document: bool
    reason: str = ""


class DocumentGroup(BaseModel):
    """Consecutive PDF pages grouped into a single logical business document."""

    doc_index: int
    doc_type: str
    type_confidence: float
    pages: List[PageData]
    votes: List[PageClassificationVotes] = Field(default_factory=list)


class LLMField(BaseModel):
    """List-based field output returned by the extraction LLM."""

    name: str
    value: Optional[str] = None
    page: Optional[int] = None
    evidence: Optional[str] = None
    confidence: float = 0.0


class LLMCell(BaseModel):
    """Single table cell returned inside LLMLineItem."""

    name: str
    value: Optional[str] = None


class LLMLineItem(BaseModel):
    """Single extracted table row returned by the extraction LLM."""

    page: Optional[int] = None
    evidence: Optional[str] = None
    cells: List[LLMCell] = Field(default_factory=list)
    confidence: float = 0.0


class LLMExtraction(BaseModel):
    """Structured extraction output returned by the LLM for one document chunk."""

    fields: List[LLMField] = Field(default_factory=list)
    discovered_fields: List[LLMField] = Field(default_factory=list)
    line_items: List[LLMLineItem] = Field(default_factory=list)


class FieldStatus(str, Enum):
    """Confidence and validation status for an extracted field."""

    ok = "ok"
    low_confidence = "low_confidence"
    missing = "missing"
    rejected_ungrounded = "rejected_ungrounded"


class ExtractedField(BaseModel):
    """Final per-field JSON structure exposed in ExtractionResponse."""

    value: Optional[str] = None
    normalized_value: Optional[str] = None
    confidence: float = 0.0
    status: FieldStatus = FieldStatus.missing
    page: Optional[int] = None
    evidence: Optional[str] = None
    bbox: Optional[List[float]] = None
    source: str = "schema"
    checks: Dict[str, Any] = Field(default_factory=dict)


class ExtractedLineItem(BaseModel):
    """Final per-row line item exposed in ExtractionResponse."""

    row: int
    page: Optional[int] = None
    confidence: float = 0.0
    evidence: Optional[str] = None
    cells: Dict[str, Optional[str]] = Field(default_factory=dict)
    checks: Dict[str, Any] = Field(default_factory=dict)


class RejectedField(BaseModel):
    """Record of an ungrounded LLM value rejected by guardrails."""

    name: str
    raw_llm_value: Optional[str] = None
    reason: str


class ValidationCheck(BaseModel):
    """Result of one cross-field or arithmetic validation check."""

    name: str
    passed: Optional[bool] = None
    detail: str = ""


class ValidationResult(BaseModel):
    """Container for document-level validation checks."""

    checks: List[ValidationCheck] = Field(default_factory=list)


class DocumentExtraction(BaseModel):
    """Extracted fields, discovered fields, line items, and review flags for one document."""

    document_index: int
    document_type: str
    type_confidence: float
    pages: List[int]
    needs_review: bool = False
    fields: Dict[str, ExtractedField] = Field(default_factory=dict)
    discovered_fields: Dict[str, ExtractedField] = Field(default_factory=dict)
    line_items: List[ExtractedLineItem] = Field(default_factory=list)
    missing_required_fields: List[str] = Field(default_factory=list)
    low_confidence_fields: List[str] = Field(default_factory=list)
    rejected_fields: List[RejectedField] = Field(default_factory=list)
    validation: ValidationResult = Field(default_factory=ValidationResult)
    warnings: List[str] = Field(default_factory=list)


class PageSummary(BaseModel):
    """Per-page metadata summary returned at the top level of ExtractionResponse."""

    page: int
    mode: str
    rotation_applied: int = 0
    deskew_angle: float = 0.0
    border_cropped: bool = False
    document_index: Optional[int] = None


class DebugInfo(BaseModel):
    """Optional diagnostics returned only when debug=true."""

    retrieved_fields: Dict[int, List[str]] = Field(default_factory=dict)
    prompts: List[Dict[str, Any]] = Field(default_factory=list)
    raw_llm_outputs: List[Dict[str, Any]] = Field(default_factory=list)
    classification_votes: List[PageClassificationVotes] = Field(default_factory=list)
    debug_images: List[str] = Field(default_factory=list)


class ExtractionResponse(BaseModel):
    """Top-level response payload returned by POST /extract."""

    request_id: str
    filename: str
    num_pages: int
    processing_ms: int
    timings_ms: Dict[str, int] = Field(default_factory=dict)
    pages: List[PageSummary] = Field(default_factory=list)
    documents: List[DocumentExtraction] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    debug: Optional[DebugInfo] = None
