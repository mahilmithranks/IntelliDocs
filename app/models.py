"""Pydantic internal and page-level data models."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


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
