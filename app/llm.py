"""LLM client abstraction, Gemini client, deterministic mock client, retries, and cache."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Type, TypeVar, Union

from diskcache import Cache
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.models import (
    ClassificationLabel,
    ClassificationResult,
    LLMCell,
    LLMExtraction,
    LLMField,
    LLMLineItem,
    PageClassification,
)
from app.utils import sha256_bytes

logger = logging.getLogger("intellidocs.llm")

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ImagePart:
    """Binary image attachment passed alongside text prompts to multimodal LLMs."""

    data: bytes
    mime_type: str = "image/png"


PromptPart = Union[str, ImagePart]


class RateLimitQuotaError(Exception):
    """Raised when the LLM provider exhausts retries on HTTP 429 rate limits."""


class LLMResponseError(Exception):
    """Raised when the LLM fails to produce valid structured JSON after repair retries."""


def _is_retryable_api_error(exc: BaseException) -> bool:
    """Return True for transient 429 rate-limit or 5xx server errors from Gemini."""
    if isinstance(exc, genai_errors.ServerError):
        return True
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        return code in (429, 500, 502, 503, 504)
    return False


def _is_rate_limit_error(exc: BaseException) -> bool:
    """Return True if an APIError corresponds to HTTP 429."""
    return isinstance(exc, genai_errors.APIError) and getattr(exc, "code", None) == 429


class LLMClient(ABC):
    """Abstract structured-output LLM client with shared disk caching."""

    def __init__(
        self,
        provider_name: str,
        model_name: str,
        cache_enabled: bool = True,
        cache_dir: Optional[Path] = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = model_name
        self.cache_enabled = cache_enabled
        self._cache: Optional[Cache] = None
        if cache_enabled:
            resolved_dir = cache_dir or get_settings().cache_dir
            resolved_dir.mkdir(parents=True, exist_ok=True)
            self._cache = Cache(str(resolved_dir))
        self.last_cache_hit: bool = False

    def _build_cache_key(
        self,
        system: str,
        parts: Sequence[PromptPart],
        response_model: Type[BaseModel],
    ) -> str:
        """Compute deterministic SHA-256 key over model, system, parts, and schema."""
        serialized_parts: List[Any] = []
        for p in parts:
            if isinstance(p, ImagePart):
                serialized_parts.append(
                    {"image_sha256": sha256_bytes(p.data), "mime": p.mime_type}
                )
            else:
                serialized_parts.append({"text": str(p)})
        payload = json.dumps(
            {
                "provider": self.provider_name,
                "model": self.model_name,
                "schema": response_model.__name__,
                "system": system,
                "parts": serialized_parts,
            },
            sort_keys=True,
        ).encode("utf-8")
        return sha256_bytes(payload)

    def generate_structured(
        self,
        system: str,
        parts: Sequence[PromptPart],
        response_model: Type[T],
    ) -> T:
        """Return a validated Pydantic instance using disk cache when enabled."""
        self.last_cache_hit = False
        cache_key: Optional[str] = None
        if self.cache_enabled and self._cache is not None:
            cache_key = self._build_cache_key(system, parts, response_model)
            cached = self._cache.get(cache_key)
            if isinstance(cached, str):
                try:
                    parsed = response_model.model_validate_json(cached)
                    self.last_cache_hit = True
                    logger.debug(
                        "LLM cache hit provider=%s model=%s schema=%s",
                        self.provider_name,
                        self.model_name,
                        response_model.__name__,
                    )
                    return parsed
                except ValidationError:
                    pass

        result = self._call_uncached(system=system, parts=parts, response_model=response_model)
        if cache_key is not None and self._cache is not None:
            self._cache.set(cache_key, result.model_dump_json())
        return result

    @abstractmethod
    def _call_uncached(
        self,
        system: str,
        parts: Sequence[PromptPart],
        response_model: Type[T],
    ) -> T:
        """Execute the underlying LLM call without reading from cache."""


class GeminiClient(LLMClient):
    """Google Gemini structured-output client using the official google-genai SDK."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        if not cfg.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not set in environment or .env.")
        super().__init__(
            provider_name="gemini",
            model_name=cfg.gemini_model,
            cache_enabled=cfg.cache_enabled,
            cache_dir=cfg.cache_dir,
        )
        # Never log or store the key outside the SDK client
        self._client = genai.Client(api_key=cfg.gemini_api_key)
        self._max_retry_backoff_s = max(0.0, float(cfg.max_retry_backoff_s))

    def _to_sdk_contents(self, parts: Sequence[PromptPart]) -> List[genai_types.Part]:
        """Convert prompt parts into google-genai SDK Part objects."""
        sdk_parts: List[genai_types.Part] = []
        for p in parts:
            if isinstance(p, ImagePart):
                sdk_parts.append(
                    genai_types.Part.from_bytes(data=p.data, mime_type=p.mime_type)
                )
            else:
                sdk_parts.append(genai_types.Part.from_text(text=str(p)))
        return sdk_parts

    def _invoke_with_backoff(
        self,
        system: str,
        contents: List[genai_types.Part],
        response_model: Type[BaseModel],
    ) -> str:
        """Call Gemini generate_content with capped exponential backoff and INFO retry logs."""
        config = genai_types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=response_model,
        )
        max_attempts = 5
        total_backoff_s = 0.0
        for attempt in range(max_attempts):
            try:
                resp = self._client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
                return resp.text or ""
            except Exception as exc:
                if not _is_retryable_api_error(exc):
                    raise
                if attempt >= max_attempts - 1:
                    logger.info(
                        "Gemini retry exhausted after %d attempts (%s): %s",
                        max_attempts,
                        type(exc).__name__,
                        str(exc)[:160],
                    )
                    raise
                remaining_budget = self._max_retry_backoff_s - total_backoff_s
                if remaining_budget <= 0:
                    logger.info(
                        "Gemini retry backoff cap (%.1fs) reached on %s; failing fast.",
                        self._max_retry_backoff_s,
                        type(exc).__name__,
                    )
                    raise
                raw_wait = min(20.0, float(2 ** (attempt + 1)))
                sleep_s = min(raw_wait, remaining_budget)
                total_backoff_s += sleep_s
                logger.info(
                    "Gemini retry attempt %d/%d after %.1fs backoff (total %.1fs/%.1fs) due to %s: %s",
                    attempt + 1,
                    max_attempts,
                    sleep_s,
                    total_backoff_s,
                    self._max_retry_backoff_s,
                    type(exc).__name__,
                    str(exc)[:160],
                )
                time.sleep(sleep_s)
        return ""

    def _call_uncached(
        self,
        system: str,
        parts: Sequence[PromptPart],
        response_model: Type[T],
    ) -> T:
        """Invoke Gemini with backoff and up to 2 JSON repair retries."""
        base_contents = self._to_sdk_contents(parts)
        current_contents = list(base_contents)
        last_error: Optional[Exception] = None

        for attempt in range(3):
            try:
                raw_text = self._invoke_with_backoff(system, current_contents, response_model)
            except Exception as exc:
                if _is_rate_limit_error(exc):
                    raise RateLimitQuotaError(
                        "Gemini rate limit / quota exhausted after retries."
                    ) from exc
                raise LLMResponseError(f"Gemini API call failed: {type(exc).__name__}") from exc

            try:
                return response_model.model_validate_json(raw_text)
            except ValidationError as exc:
                last_error = exc
                logger.warning(
                    "Gemini JSON validation failed (attempt %d/3): %s",
                    attempt + 1,
                    exc,
                )
                repair_msg = (
                    f"Your previous JSON failed schema validation:\n{exc}\n"
                    f"Previous output:\n{raw_text[:1500]}\n"
                    "Fix the JSON to strictly match the required schema."
                )
                current_contents = list(base_contents) + [
                    genai_types.Part.from_text(text=repair_msg)
                ]

        raise LLMResponseError(
            f"Gemini returned invalid JSON after repair retries: {last_error}"
        )


_PAGE_SPLIT_RE = re.compile(r"===\s*PAGE\s+(\d+)\s*===.*?\n", re.IGNORECASE)


class MockClient(LLMClient):
    """Deterministic offline LLM client for tests and MOCK_LLM=true mode.

    Note: MockClient only exists for offline plumbing tests; keep it generic and
    never tune it to sample files.
    """

    def __init__(
        self,
        settings: Optional[Settings] = None,
        schemas_dir: Optional[Path] = None,
    ) -> None:
        # Bypass the disk cache so MockClient never shares cache entries with GeminiClient.
        super().__init__(
            provider_name="mock",
            model_name="mock-deterministic-v1",
            cache_enabled=False,
            cache_dir=None,
        )
        self.schemas_dir = schemas_dir or Path("schemas")
        self._keywords_cache: Optional[Dict[str, List[tuple[str, float]]]] = None

    def _load_keywords(self) -> Dict[str, List[tuple[str, float]]]:
        """Load classification keywords directly from schemas/*.json without touching Chroma."""
        if self._keywords_cache is not None:
            return self._keywords_cache
        kw_map: Dict[str, List[tuple[str, float]]] = {}
        if self.schemas_dir.exists():
            for path in sorted(self.schemas_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                dt = str(raw["doc_type"])
                kw_map[dt] = [(str(k).lower(), float(w)) for k, w in raw.get("classification_keywords", [])]
        self._keywords_cache = kw_map
        return kw_map

    def _classify_pages_from_text(self, full_text: str) -> ClassificationResult:
        """Deterministically classify each === PAGE n === block using keywords and continuation cues."""
        matches = list(_PAGE_SPLIT_RE.finditer(full_text))
        if not matches:
            return ClassificationResult(pages=[])

        kw_map = self._load_keywords()
        page_results: List[PageClassification] = []
        prev_type: Optional[ClassificationLabel] = None

        for idx, match in enumerate(matches):
            page_no = int(match.group(1))
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(full_text)
            body = full_text[start:end]
            body_clean = " ".join(body.lower().split())
            body_compact = re.sub(r"[^a-z0-9]", "", body.lower())

            scores: Dict[str, float] = {}
            for dt, pairs in kw_map.items():
                total_w = 0.0
                for kw, weight in pairs:
                    kw_norm = " ".join(kw.lower().split())
                    kw_compact = re.sub(r"[^a-z0-9]", "", kw_norm)
                    if kw_norm in body_clean or (len(kw_compact) >= 4 and kw_compact in body_compact):
                        total_w += weight
                scores[dt] = total_w

            is_continuation = "continued" in body_clean
            best_dt = max(scores, key=lambda k: scores[k]) if scores else "other"
            best_score = scores.get(best_dt, 0.0)

            if is_continuation and prev_type is not None and best_score < 5.0:
                chosen_type = prev_type
                starts_new = False
                conf = 0.85
                reason = f"Generic offline continuation inheriting {chosen_type.value}."
            elif best_score >= 2.0:
                chosen_type = ClassificationLabel(best_dt)
                starts_new = True
                conf = round(min(0.95, 0.68 + 0.03 * best_score), 2)
                reason = f"Mock keyword match for {chosen_type.value} (weight={best_score:.1f})."
            else:
                chosen_type = ClassificationLabel.other
                starts_new = True
                conf = 0.25
                reason = "Mock found insufficient document-type keywords."

            prev_type = chosen_type if chosen_type != ClassificationLabel.other else prev_type
            page_results.append(
                PageClassification(
                    page=page_no,
                    doc_type=chosen_type,
                    confidence=conf,
                    starts_new_document=starts_new,
                    reason=reason,
                )
            )

        return ClassificationResult(pages=page_results)

    def _extract_from_text(self, full_text: str) -> LLMExtraction:
        """Generic offline extractor matching prompt field synonyms against page lines."""
        field_def_re = re.compile(
            r"^- (\w+) \[(header|line_item)\] \|.*?\| synonyms: ([^|]+) \|",
            re.MULTILINE,
        )
        header_defs: List[tuple[str, List[str]]] = []
        line_cols: List[str] = []
        for m in field_def_re.finditer(full_text):
            fname, section, syns_str = m.group(1), m.group(2), m.group(3)
            syns = [s.strip() for s in syns_str.split(",") if s.strip()]
            if section == "header":
                header_defs.append((fname, syns))
            else:
                line_cols.append(fname)

        doc_match = re.search(r"<document>(.*?)</document>", full_text, re.DOTALL)
        doc_body = doc_match.group(1) if doc_match else full_text
        matches = list(_PAGE_SPLIT_RE.finditer(doc_body))

        pages_lines: List[tuple[int, List[str]]] = []
        for idx, match in enumerate(matches):
            pno = int(match.group(1))
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(doc_body)
            lines = [ln.strip() for ln in doc_body[start:end].splitlines() if ln.strip()]
            pages_lines.append((pno, lines))

        extracted_fields: List[LLMField] = []
        matched_line_keys: set[tuple[int, int]] = set()
        all_syn_lower: set[str] = set()

        for fname, syns in header_defs:
            for s in syns:
                all_syn_lower.add(s.lower().rstrip(":# "))
            found: Optional[LLMField] = None
            for syn in syns:
                clean_syn = syn.rstrip(":")
                same_line_pat = re.compile(rf"(?i)\b{re.escape(clean_syn)}\s*[:#]?\s+(.+)$")
                exact_lbl_pat = re.compile(rf"(?i)^{re.escape(clean_syn)}\s*[:#]?\s*$")
                for pno, lines in pages_lines:
                    for li, ln in enumerate(lines):
                        hit = same_line_pat.search(ln)
                        if hit and hit.group(1).strip():
                            val = hit.group(1).strip()
                            found = LLMField(
                                name=fname,
                                value=val,
                                page=pno,
                                evidence=ln[:120],
                                confidence=0.88,
                            )
                            matched_line_keys.add((pno, li))
                            break
                        if exact_lbl_pat.match(ln) and li + 1 < len(lines):
                            nxt = lines[li + 1]
                            if nxt and not nxt.endswith(":"):
                                found = LLMField(
                                    name=fname,
                                    value=nxt,
                                    page=pno,
                                    evidence=f"{ln} {nxt}"[:120],
                                    confidence=0.86,
                                )
                                matched_line_keys.add((pno, li))
                                matched_line_keys.add((pno, li + 1))
                                break
                    if found is not None:
                        break
                if found is not None:
                    break
            extracted_fields.append(
                found
                if found is not None
                else LLMField(name=fname, value=None, page=None, evidence=None, confidence=0.0)
            )

        # Generic key:value discovery for lines not matched by schema synonyms
        discovered: List[LLMField] = []
        seen_disc: set[str] = {fname for fname, _ in header_defs}
        kv_re = re.compile(r"^([A-Za-z][A-Za-z0-9 /\-]{2,28}):\s+(.+)$")
        lbl_only_re = re.compile(r"^([A-Za-z][A-Za-z0-9 /\-]{2,28}):\s*$")
        for pno, lines in pages_lines:
            for li, ln in enumerate(lines):
                if (pno, li) in matched_line_keys:
                    continue
                m = kv_re.match(ln)
                if m:
                    raw_k, raw_v = m.group(1).strip(), m.group(2).strip()
                    ev = ln[:120]
                else:
                    lm = lbl_only_re.match(ln)
                    if lm and li + 1 < len(lines) and (pno, li + 1) not in matched_line_keys:
                        nxt = lines[li + 1]
                        if not nxt.endswith(":"):
                            raw_k, raw_v = lm.group(1).strip(), nxt
                            ev = f"{ln} {nxt}"[:120]
                        else:
                            continue
                    else:
                        continue
                if raw_k.lower().rstrip(":# ") in all_syn_lower:
                    continue
                snake = re.sub(r"[^a-z0-9]+", "_", raw_k.lower()).strip("_")
                if not snake or snake in seen_disc:
                    continue
                seen_disc.add(snake)
                discovered.append(
                    LLMField(
                        name=snake,
                        value=raw_v,
                        page=pno,
                        evidence=ev,
                        confidence=0.82,
                    )
                )

        # Generic minimal line-item plumbing (first few numeric-ending lines if line_cols exist)
        line_items: List[LLMLineItem] = []
        if line_cols:
            row_re = re.compile(r"^(.+?)\s+(\d+(?:\.\d+)?)\s+[A-Z]{2,5}\s+.*?(\d[\d,]*\.\d{2})$")
            for pno, lines in pages_lines:
                for ln in lines:
                    rm = row_re.match(ln)
                    if rm and ":" not in ln[:20]:
                        cells = [
                            LLMCell(name="description", value=rm.group(1).strip()),
                            LLMCell(name="quantity", value=rm.group(2).strip()),
                            LLMCell(name="amount", value=rm.group(3).strip()),
                        ]
                        line_items.append(
                            LLMLineItem(
                                page=pno,
                                evidence=ln[:120],
                                cells=cells,
                                confidence=0.84,
                            )
                        )

        return LLMExtraction(
            fields=extracted_fields,
            discovered_fields=discovered,
            line_items=line_items,
        )

    def _call_uncached(
        self,
        system: str,
        parts: Sequence[PromptPart],
        response_model: Type[T],
    ) -> T:
        """Generate deterministic offline structured output for supported response models."""
        joined_text = "\n".join(p for p in parts if isinstance(p, str))
        if response_model is ClassificationResult:
            return self._classify_pages_from_text(joined_text)  # type: ignore[return-value]
        if response_model is LLMExtraction:
            return self._extract_from_text(joined_text)  # type: ignore[return-value]
        raise NotImplementedError(
            f"MockClient does not yet implement {response_model.__name__}."
        )


def get_llm_client(settings: Optional[Settings] = None) -> LLMClient:
    """Return MockClient when MOCK_LLM=true, otherwise GeminiClient."""
    cfg = settings or get_settings()
    if cfg.mock_llm:
        return MockClient(settings=cfg)
    if cfg.llm_provider == "gemini":
        return GeminiClient(settings=cfg)
    raise ValueError(f"Unsupported LLM provider in Phase 4: {cfg.llm_provider}")
