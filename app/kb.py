"""ChromaDB-backed schema knowledge base for RAG field and profile retrieval."""

from __future__ import annotations

from functools import lru_cache
import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import chromadb
from chromadb import errors as chroma_errors

from app.config import get_settings
from app.models import (
    DocumentSchema,
    FieldSection,
    RetrievedFieldHit,
    SchemaField,
    SchemaSummary,
)

logger = logging.getLogger("intellidocs.kb")

FIELD_COLLECTION = "field_definitions"
PROFILE_COLLECTION = "doc_type_profiles"


def _field_record_id(doc_type: str, field: SchemaField) -> str:
    """Return a stable, unique Chroma ID for one schema field."""
    return f"{doc_type}:{field.section.value}:{field.name}"


def _field_embed_text(doc_type: str, field: SchemaField) -> str:
    """Build the text string embedded into Chroma for semantic field matching."""
    syn_text = ", ".join(field.synonyms)
    return f"{doc_type} | {field.name} | {field.description} | synonyms: {syn_text}"


def _profile_embed_text(schema: DocumentSchema) -> str:
    """Build the text string embedded into Chroma for document-type profile matching."""
    return f"{schema.display_name} ({schema.doc_type}): {schema.profile}"


class SchemaKB:
    """Manages document schemas in JSON files and ChromaDB vector collections."""

    def __init__(
        self,
        schemas_dir: Optional[Path] = None,
        chroma_dir: Optional[Path] = None,
    ) -> None:
        settings = get_settings()
        self.schemas_dir = schemas_dir or Path("schemas")
        self.chroma_dir = chroma_dir or settings.chroma_dir
        self._schemas: Dict[str, DocumentSchema] = {}
        self._client: Optional[Any] = None
        self._field_col: Optional[Any] = None
        self._profile_col: Optional[Any] = None
        self._loaded: bool = False

    @property
    def is_loaded(self) -> bool:
        """Return True once schemas and Chroma collections are initialized."""
        return self._loaded

    @property
    def doc_types(self) -> List[str]:
        """Return sorted list of loaded document type identifiers."""
        self.ensure_loaded()
        return sorted(self._schemas.keys())

    def _load_schema_files(self) -> Dict[str, DocumentSchema]:
        """Read and validate all schemas/*.json files from disk."""
        if not self.schemas_dir.exists():
            raise FileNotFoundError(f"Schemas directory not found: {self.schemas_dir}")
        loaded: Dict[str, DocumentSchema] = {}
        for path in sorted(self.schemas_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            schema = DocumentSchema.model_validate(raw)
            loaded[schema.doc_type] = schema
        return loaded

    def _init_collections(self) -> None:
        """Lazily create or open persistent ChromaDB client and collections."""
        if self._client is not None:
            return
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(self.chroma_dir))
        self._field_col = self._client.get_or_create_collection(
            name=FIELD_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        self._profile_col = self._client.get_or_create_collection(
            name=PROFILE_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )

    def ensure_loaded(self) -> None:
        """Lazily load schemas and reuse persisted Chroma collections if up to date."""
        if self._loaded:
            return
        self._schemas = self._load_schema_files()
        self._init_collections()

        expected_fields = sum(len(s.fields) for s in self._schemas.values())
        expected_profiles = len(self._schemas)
        existing_fields = self._field_col.count() if self._field_col is not None else 0
        existing_profiles = self._profile_col.count() if self._profile_col is not None else 0

        if existing_fields != expected_fields or existing_profiles != expected_profiles:
            logger.info(
                "Chroma KB counts (%d fields, %d profiles) differ from schemas (%d, %d); indexing...",
                existing_fields,
                existing_profiles,
                expected_fields,
                expected_profiles,
            )
            self.reindex()
        else:
            logger.info(
                "Reusing persisted Chroma KB (%d fields, %d profiles).",
                existing_fields,
                existing_profiles,
            )
        self._loaded = True

    def warm_up(self) -> None:
        """Ensure collections exist and warm Chroma's local embedding model."""
        self.ensure_loaded()
        if self._profile_col is not None and self._schemas:
            self._query_with_recovery(
                lambda: self._profile_col,
                lambda col: col.query(query_texts=["invoice"], n_results=1),
            )

    def reindex(self) -> Dict[str, int]:
        """Idempotently upsert all schemas/*.json into ChromaDB collections."""
        self._schemas = self._load_schema_files()
        self._init_collections()
        assert self._field_col is not None and self._profile_col is not None

        field_ids: List[str] = []
        field_docs: List[str] = []
        field_metas: List[Dict[str, Any]] = []

        profile_ids: List[str] = []
        profile_docs: List[str] = []
        profile_metas: List[Dict[str, Any]] = []

        for doc_type, schema in sorted(self._schemas.items()):
            profile_ids.append(doc_type)
            profile_docs.append(_profile_embed_text(schema))
            profile_metas.append(
                {"doc_type": doc_type, "display_name": schema.display_name}
            )
            for fld in schema.fields:
                field_ids.append(_field_record_id(doc_type, fld))
                field_docs.append(_field_embed_text(doc_type, fld))
                field_metas.append(
                    {
                        "doc_type": doc_type,
                        "name": fld.name,
                        "required": bool(fld.required),
                        "section": fld.section.value,
                        "value_type": fld.value_type.value,
                    }
                )

        # Remove stale IDs if any schema fields or doc types were removed
        existing_field_ids = set(self._field_col.get(include=[]).get("ids", []))
        stale_fields = list(existing_field_ids - set(field_ids))
        if stale_fields:
            self._field_col.delete(ids=stale_fields)

        existing_profile_ids = set(self._profile_col.get(include=[]).get("ids", []))
        stale_profiles = list(existing_profile_ids - set(profile_ids))
        if stale_profiles:
            self._profile_col.delete(ids=stale_profiles)

        if field_ids:
            self._field_col.upsert(
                ids=field_ids,
                documents=field_docs,
                metadatas=field_metas,
            )
        if profile_ids:
            self._profile_col.upsert(
                ids=profile_ids,
                documents=profile_docs,
                metadatas=profile_metas,
            )

        self._loaded = True
        counts = {
            "doc_types": len(self._schemas),
            "field_definitions": self._field_col.count(),
            "doc_type_profiles": self._profile_col.count(),
        }
        logger.info("Reindexed KB: %s", counts)
        return counts

    def list_schemas(self) -> List[SchemaSummary]:
        """Return field count summaries for every loaded document type."""
        self.ensure_loaded()
        summaries: List[SchemaSummary] = []
        for doc_type in sorted(self._schemas.keys()):
            schema = self._schemas[doc_type]
            header_cnt = sum(1 for f in schema.fields if f.section == FieldSection.header)
            line_cnt = sum(1 for f in schema.fields if f.section == FieldSection.line_item)
            req_cnt = sum(1 for f in schema.fields if f.required)
            summaries.append(
                SchemaSummary(
                    doc_type=schema.doc_type,
                    display_name=schema.display_name,
                    total_fields=len(schema.fields),
                    header_fields=header_cnt,
                    line_item_fields=line_cnt,
                    required_fields=req_cnt,
                )
            )
        return summaries

    def get_schema(self, doc_type: str) -> Optional[DocumentSchema]:
        """Return the full DocumentSchema for doc_type, or None if unknown."""
        self.ensure_loaded()
        return self._schemas.get(doc_type)

    def _is_hnsw_segment_error(self, exc: Exception) -> bool:
        """Return True when Chroma raises an HNSW segment or missing-collection error."""
        if isinstance(exc, (chroma_errors.InternalError, chroma_errors.NotFoundError)):
            return True
        msg = str(exc).lower()
        return "hnsw" in msg or "nothing found on disk" in msg or "segment reader" in msg

    def _clear_chroma_system_cache(self) -> None:
        """Release any cached in-process Chroma segment handles before rebuilding."""
        try:
            from chromadb.api.client import SharedSystemClient

            SharedSystemClient.clear_system_cache()
        except Exception:
            pass

    def _rebuild_from_schemas(self) -> None:
        """Drop stale collections and rebuild ChromaDB once from schemas/*.json."""
        if self._client is not None:
            for col_name in (FIELD_COLLECTION, PROFILE_COLLECTION):
                try:
                    self._client.delete_collection(col_name)
                except Exception:
                    pass
        self._client = None
        self._field_col = None
        self._profile_col = None
        self._loaded = False
        self._clear_chroma_system_cache()
        self.reindex()

    def _ensure_collection_ready(self) -> None:
        """Ensure schemas and non-empty Chroma collections exist before querying."""
        self.ensure_loaded()
        if self._field_col is None or self._profile_col is None:
            logger.warning("Chroma collections missing; rebuilding KB from %s.", self.schemas_dir)
            self._rebuild_from_schemas()
            return
        if not self._schemas:
            return
        try:
            if self._field_col.count() == 0 or self._profile_col.count() == 0:
                logger.warning(
                    "Chroma collections empty; loading schemas from %s.", self.schemas_dir
                )
                self.reindex()
        except Exception as exc:
            if self._is_hnsw_segment_error(exc):
                logger.warning(
                    "Chroma count check failed (%s); rebuilding KB once from %s.",
                    exc,
                    self.schemas_dir,
                )
                self._rebuild_from_schemas()
            else:
                raise

    def _query_with_recovery(
        self,
        col_getter: Callable[[], Any],
        query_fn: Callable[[Any], Any],
    ) -> Any:
        """Run a Chroma query, rebuilding once from schemas/*.json on HNSW segment errors."""
        self._ensure_collection_ready()
        try:
            return query_fn(col_getter())
        except Exception as exc:
            if not self._is_hnsw_segment_error(exc):
                raise
            logger.warning(
                "Chroma query failed with HNSW/segment error (%s); rebuilding KB once from %s and retrying.",
                exc,
                self.schemas_dir,
            )
            self._rebuild_from_schemas()
            return query_fn(col_getter())

    def retrieve_fields(
        self,
        doc_type: str,
        query_texts: Optional[List[str]] = None,
        n_results: int = 40,
    ) -> List[SchemaField]:
        """Retrieve relevant fields for doc_type from Chroma and always include required ones."""
        self._ensure_collection_ready()
        schema = self._schemas.get(doc_type)
        if schema is None:
            raise ValueError(f"Unknown document type: {doc_type}")
        if not schema.fields:
            return []

        queries = [q.strip() for q in (query_texts or []) if q and q.strip()]
        if doc_type not in queries:
            queries.append(doc_type)

        k = max(1, min(n_results, len(schema.fields)))
        res = self._query_with_recovery(
            lambda: self._field_col,
            lambda col: col.query(
                query_texts=queries,
                n_results=k,
                where={"doc_type": doc_type},
                include=["metadatas"],
            ),
        )

        matched_keys: Set[Tuple[str, str]] = set()
        for meta_list in res.get("metadatas") or []:
            for meta in meta_list or []:
                matched_keys.add((str(meta["section"]), str(meta["name"])))

        # Always guarantee every required field is included
        for fld in schema.fields:
            if fld.required:
                matched_keys.add((fld.section.value, fld.name))

        selected = [
            fld for fld in schema.fields if (fld.section.value, fld.name) in matched_keys
        ]
        logger.debug(
            "Retrieved %d/%d fields for doc_type=%s",
            len(selected),
            len(schema.fields),
            doc_type,
        )
        return selected

    def search_fields(
        self,
        query: str,
        doc_type: Optional[str] = None,
        n_results: int = 5,
    ) -> List[RetrievedFieldHit]:
        """Semantic search over field_definitions, optionally filtered by doc_type."""
        self._ensure_collection_ready()
        assert self._field_col is not None

        total_available = (
            len(self._schemas[doc_type].fields)
            if doc_type and doc_type in self._schemas
            else self._field_col.count()
        )
        if total_available == 0:
            return []

        k = max(1, min(n_results, total_available))
        kwargs: Dict[str, Any] = {
            "query_texts": [query],
            "n_results": k,
            "include": ["metadatas", "distances"],
        }
        if doc_type:
            kwargs["where"] = {"doc_type": doc_type}

        res = self._query_with_recovery(
            lambda: self._field_col,
            lambda col: col.query(**kwargs),
        )
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        hits: List[RetrievedFieldHit] = []
        for meta, dist in zip(metas, dists):
            dt = str(meta["doc_type"])
            sec = str(meta["section"])
            fname = str(meta["name"])
            schema = self._schemas.get(dt)
            if schema is None:
                continue
            field_obj = next(
                (f for f in schema.fields if f.name == fname and f.section.value == sec),
                None,
            )
            if field_obj is None:
                continue
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            hits.append(
                RetrievedFieldHit(
                    doc_type=dt,
                    field=field_obj,
                    similarity=round(sim, 4),
                )
            )
        return hits

    def query_doc_type_profiles(self, text: str) -> Dict[str, float]:
        """Return cosine similarity scores against doc_type_profiles for a page text."""
        self._ensure_collection_ready()
        if not text.strip() or not self._schemas:
            return {dt: 0.0 for dt in self._schemas}

        res = self._query_with_recovery(
            lambda: self._profile_col,
            lambda col: col.query(
                query_texts=[text[:2000]],
                n_results=len(self._schemas),
                include=["metadatas", "distances"],
            ),
        )
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        scores: Dict[str, float] = {dt: 0.0 for dt in self._schemas}
        for meta, dist in zip(metas, dists):
            dt = str(meta["doc_type"])
            scores[dt] = round(max(0.0, min(1.0, 1.0 - float(dist))), 4)
        return scores


@lru_cache(maxsize=1)
def get_kb() -> SchemaKB:
    """Return the cached default SchemaKB instance."""
    return SchemaKB()
