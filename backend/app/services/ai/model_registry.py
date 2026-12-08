"""Thread-safe local AI model registry, inference concurrency guard, and protocols."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
from time import perf_counter
from typing import Protocol

import anyio
import numpy as np

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.models.enums import NLILabel

REQUIRED_NLI_LABELS = {
    NLILabel.ENTAILMENT.value,
    NLILabel.CONTRADICTION.value,
    NLILabel.NEUTRAL.value,
}


@dataclass(frozen=True, slots=True)
class EmbeddingInferenceOutput:
    """Result of encoding a single canonical text into a normalized float32 vector."""

    vector: np.ndarray
    model_id: str
    model_revision: str
    dimension: int
    latency_ms: float
    truncated: bool
    truncation_detail: str | None = None


@dataclass(frozen=True, slots=True)
class NLIInferenceOutput:
    """Result of running directional NLI classification over (premise, hypothesis)."""

    premise: str
    hypothesis: str
    predicted_label: NLILabel
    scores: dict[str, float]
    raw_logits: dict[str, float]
    label_mapping: dict[int, str]
    model_id: str
    model_revision: str
    latency_ms: float
    truncated: bool
    truncation_detail: str | None = None


@dataclass(frozen=True, slots=True)
class ModelSlotStatus:
    """Runtime status snapshot for a single local AI model."""

    role: str
    model_id: str
    revision: str
    loaded: bool
    cached_locally: bool
    offline_only: bool
    detail: str | None = None


class EmbeddingBackend(Protocol):
    """Protocol enabling production SentenceTransformer or test double injection."""

    model_id: str
    model_revision: str
    dimension: int

    def encode(self, text: str, *, max_input_chars: int) -> EmbeddingInferenceOutput:
        ...


class NLIBackend(Protocol):
    """Protocol enabling production HuggingFace NLI model or test double injection."""

    model_id: str
    model_revision: str
    label_mapping: dict[int, str]

    def predict(
        self, premise: str, hypothesis: str, *, max_input_chars: int
    ) -> NLIInferenceOutput:
        ...


def _resolve_cached_revision(cache_dir: Path, model_id: str, pinned: str | None) -> str:
    """Resolve local Hugging Face snapshot revision hash if present in cache."""
    if pinned:
        return pinned
    repo_dir = cache_dir / f"models--{model_id.replace('/', '--')}"
    refs_main = repo_dir / "refs" / "main"
    if refs_main.is_file():
        rev = refs_main.read_text(encoding="utf-8").strip()
        if rev:
            return rev
    snapshots_dir = repo_dir / "snapshots"
    if snapshots_dir.is_dir():
        dirs = sorted(p.name for p in snapshots_dir.iterdir() if p.is_dir())
        if dirs:
            return dirs[0]
    return "unpinned"


def _is_model_cached(cache_dir: Path, model_id: str) -> bool:
    """Check whether Hugging Face snapshot files exist in local cache."""
    repo_dir = cache_dir / f"models--{model_id.replace('/', '--')}"
    snapshots_dir = repo_dir / "snapshots"
    return snapshots_dir.is_dir() and any(snapshots_dir.iterdir())


def _extract_verified_nli_mapping(id2label: dict[int, str] | dict[str, str]) -> dict[int, str]:
    """Read and validate NLI label mapping directly from model.config.id2label."""
    normalized: dict[int, str] = {}
    for raw_idx, raw_name in id2label.items():
        idx = int(raw_idx)
        label = str(raw_name).strip().lower()
        if label not in REQUIRED_NLI_LABELS:
            raise ServiceUnavailableError(
                f"Unsupported NLI label '{raw_name}' in model configuration.",
                code="invalid_nli_label_mapping",
            )
        normalized[idx] = label

    if set(normalized.values()) != REQUIRED_NLI_LABELS:
        raise ServiceUnavailableError(
            f"NLI model config id2label missing required labels: {sorted(REQUIRED_NLI_LABELS)}.",
            code="invalid_nli_label_mapping",
        )
    return normalized


class LocalSentenceTransformerBackend:
    """CPU SentenceTransformer wrapper enforcing offline cache, eval mode, and normalization."""

    def __init__(self, settings: Settings, *, allow_download: bool = False) -> None:
        from sentence_transformers import SentenceTransformer

        cache_dir = Path(settings.model_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        local_only = False if allow_download else settings.ai_offline_only

        if local_only and not _is_model_cached(cache_dir, settings.embedding_model_id):
            raise ServiceUnavailableError(
                (
                    f"Embedding model '{settings.embedding_model_id}' is not present in local cache "
                    f"({cache_dir}). Run `python -m scripts.prepare_models` first."
                ),
                code="ai_model_unavailable",
            )

        kwargs: dict[str, object] = {
            "cache_folder": str(cache_dir),
            "device": "cpu",
            "local_files_only": local_only,
            "trust_remote_code": False,
        }
        if settings.embedding_model_revision:
            kwargs["revision"] = settings.embedding_model_revision

        self.model = SentenceTransformer(settings.embedding_model_id, **kwargs)
        self.model.eval()
        self.model_id = settings.embedding_model_id
        self.model_revision = _resolve_cached_revision(
            cache_dir, settings.embedding_model_id, settings.embedding_model_revision
        )
        get_dim = getattr(self.model, "get_embedding_dimension", None) or getattr(
            self.model, "get_sentence_embedding_dimension"
        )
        dim = get_dim()
        if not dim or dim <= 0:
            raise ServiceUnavailableError(
                "Loaded embedding model reported invalid embedding dimension.",
                code="ai_model_unavailable",
            )
        self.dimension = int(dim)

    def encode(self, text: str, *, max_input_chars: int) -> EmbeddingInferenceOutput:
        import torch

        char_truncated = len(text) > max_input_chars
        bounded_text = text[:max_input_chars] if char_truncated else text

        tokenizer = getattr(self.model, "tokenizer", None)
        token_truncated = False
        truncation_reasons: list[str] = []
        if char_truncated:
            truncation_reasons.append(
                f"Input exceeded max_input_chars={max_input_chars} (length={len(text)})."
            )
        if tokenizer is not None:
            max_seq = getattr(self.model, "max_seq_length", 256)
            tokenized = tokenizer(bounded_text, truncation=False, add_special_tokens=True)
            tok_len = len(tokenized["input_ids"])
            if tok_len > max_seq:
                token_truncated = True
                truncation_reasons.append(
                    f"Input exceeded embedding max_seq_length={max_seq} ({tok_len} tokens)."
                )

        start = perf_counter()
        with torch.inference_mode():
            raw_vec = self.model.encode(
                bounded_text,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        latency_ms = round((perf_counter() - start) * 1000, 2)
        vec = np.asarray(raw_vec, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec = (vec / norm).astype(np.float32)

        return EmbeddingInferenceOutput(
            vector=vec,
            model_id=self.model_id,
            model_revision=self.model_revision,
            dimension=int(vec.shape[0]),
            latency_ms=latency_ms,
            truncated=char_truncated or token_truncated,
            truncation_detail="; ".join(truncation_reasons) if truncation_reasons else None,
        )


class LocalHuggingFaceNLIBackend:
    """CPU HuggingFace cross-encoder NLI classifier using verified id2label mapping."""

    def __init__(self, settings: Settings, *, allow_download: bool = False) -> None:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        cache_dir = Path(settings.model_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        local_only = False if allow_download else settings.ai_offline_only

        if local_only and not _is_model_cached(cache_dir, settings.nli_model_id):
            raise ServiceUnavailableError(
                (
                    f"NLI model '{settings.nli_model_id}' is not present in local cache "
                    f"({cache_dir}). Run `python -m scripts.prepare_models` first."
                ),
                code="ai_model_unavailable",
            )

        common_kwargs: dict[str, object] = {
            "cache_dir": str(cache_dir),
            "local_files_only": local_only,
            "trust_remote_code": False,
        }
        if settings.nli_model_revision:
            common_kwargs["revision"] = settings.nli_model_revision

        self.tokenizer = AutoTokenizer.from_pretrained(
            settings.nli_model_id,
            **common_kwargs,
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            settings.nli_model_id,
            use_safetensors=True,
            **common_kwargs,
        )
        self.model.to("cpu")
        self.model.eval()

        self.model_id = settings.nli_model_id
        self.model_revision = _resolve_cached_revision(
            cache_dir, settings.nli_model_id, settings.nli_model_revision
        )
        self.label_mapping = _extract_verified_nli_mapping(self.model.config.id2label)

    def predict(
        self, premise: str, hypothesis: str, *, max_input_chars: int
    ) -> NLIInferenceOutput:
        import torch

        truncation_reasons: list[str] = []
        p_bounded = premise
        h_bounded = hypothesis
        if len(premise) > max_input_chars:
            p_bounded = premise[:max_input_chars]
            truncation_reasons.append(
                f"Premise truncated from {len(premise)} to {max_input_chars} chars."
            )
        if len(hypothesis) > max_input_chars:
            h_bounded = hypothesis[:max_input_chars]
            truncation_reasons.append(
                f"Hypothesis truncated from {len(hypothesis)} to {max_input_chars} chars."
            )

        max_len = min(int(getattr(self.tokenizer, "model_max_length", 512) or 512), 512)
        untruncated = self.tokenizer(
            p_bounded,
            h_bounded,
            truncation=False,
            add_special_tokens=True,
        )
        raw_token_count = len(untruncated["input_ids"])
        token_truncated = raw_token_count > max_len
        if token_truncated:
            truncation_reasons.append(
                f"Combined pair exceeded NLI max_tokens={max_len} ({raw_token_count} tokens)."
            )

        encoded = self.tokenizer(
            p_bounded,
            h_bounded,
            truncation=True,
            max_length=max_len,
            return_tensors="pt",
        )

        start = perf_counter()
        with torch.inference_mode():
            outputs = self.model(**encoded)
            logits_tensor = outputs.logits[0]
            probs_tensor = torch.softmax(logits_tensor, dim=-1)
        latency_ms = round((perf_counter() - start) * 1000, 2)

        logits_list = [float(x) for x in logits_tensor.tolist()]
        probs_list = [float(x) for x in probs_tensor.tolist()]

        raw_logits: dict[str, float] = {}
        scores: dict[str, float] = {}
        for idx, label in self.label_mapping.items():
            raw_logits[label] = round(logits_list[idx], 6)
            scores[label] = round(probs_list[idx], 6)

        predicted_name = max(scores.items(), key=lambda item: item[1])[0]
        return NLIInferenceOutput(
            premise=p_bounded,
            hypothesis=h_bounded,
            predicted_label=NLILabel(predicted_name),
            scores=scores,
            raw_logits=raw_logits,
            label_mapping=dict(self.label_mapping),
            model_id=self.model_id,
            model_revision=self.model_revision,
            latency_ms=latency_ms,
            truncated=bool(truncation_reasons),
            truncation_detail="; ".join(truncation_reasons) if truncation_reasons else None,
        )


class ModelRegistry:
    """Process-wide thread-safe AI model lifecycle & concurrency manager."""

    def __init__(
        self,
        settings: Settings,
        *,
        embedding_backend: EmbeddingBackend | None = None,
        nli_backend: NLIBackend | None = None,
    ) -> None:
        self.settings = settings
        self._embedding_lock = threading.Lock()
        self._nli_lock = threading.Lock()
        self._embedding_backend: EmbeddingBackend | None = embedding_backend
        self._nli_backend: NLIBackend | None = nli_backend
        self._embedding_error: str | None = None
        self._nli_error: str | None = None
        self._limiter = anyio.CapacityLimiter(settings.ai_inference_concurrency)

    def get_embedding_backend(self, *, allow_download: bool = False) -> EmbeddingBackend:
        """Lazily load the embedding backend once per process under lock."""
        if self._embedding_backend is not None:
            return self._embedding_backend
        with self._embedding_lock:
            if self._embedding_backend is not None:
                return self._embedding_backend
            try:
                self._embedding_backend = LocalSentenceTransformerBackend(
                    self.settings, allow_download=allow_download
                )
                self._embedding_error = None
                return self._embedding_backend
            except ServiceUnavailableError as exc:
                self._embedding_error = exc.message
                raise
            except Exception as exc:
                self._embedding_error = f"Failed to initialize embedding model: {exc.__class__.__name__}"
                raise ServiceUnavailableError(
                    self._embedding_error,
                    code="ai_model_unavailable",
                ) from exc

    def get_nli_backend(self, *, allow_download: bool = False) -> NLIBackend:
        """Lazily load the NLI backend once per process under lock."""
        if self._nli_backend is not None:
            return self._nli_backend
        with self._nli_lock:
            if self._nli_backend is not None:
                return self._nli_backend
            try:
                self._nli_backend = LocalHuggingFaceNLIBackend(
                    self.settings, allow_download=allow_download
                )
                self._nli_error = None
                return self._nli_backend
            except ServiceUnavailableError as exc:
                self._nli_error = exc.message
                raise
            except Exception as exc:
                self._nli_error = f"Failed to initialize NLI model: {exc.__class__.__name__}"
                raise ServiceUnavailableError(
                    self._nli_error,
                    code="ai_model_unavailable",
                ) from exc

    def ensure_models_ready(self, *, allow_download: bool = False) -> tuple[EmbeddingBackend, NLIBackend]:
        """Ensure both embedding and NLI models are loaded and ready."""
        return (
            self.get_embedding_backend(allow_download=allow_download),
            self.get_nli_backend(allow_download=allow_download),
        )

    async def run_in_inference_pool(self, fn, *args, **kwargs):
        """Execute CPU-bound inference in a bounded worker thread off the event loop."""
        return await anyio.to_thread.run_sync(
            lambda: fn(*args, **kwargs),
            limiter=self._limiter,
        )

    def get_status(self) -> tuple[ModelSlotStatus, ModelSlotStatus]:
        """Inspect actual model availability and local cache presence without triggering downloads."""
        cache_dir = Path(self.settings.model_cache_dir)

        emb_loaded = self._embedding_backend is not None
        emb_cached = emb_loaded or _is_model_cached(
            cache_dir, self.settings.embedding_model_id
        )
        emb_rev = (
            self._embedding_backend.model_revision
            if self._embedding_backend is not None
            else _resolve_cached_revision(
                cache_dir,
                self.settings.embedding_model_id,
                self.settings.embedding_model_revision,
            )
        )
        emb_status = ModelSlotStatus(
            role="embedding",
            model_id=(
                self._embedding_backend.model_id
                if self._embedding_backend is not None
                else self.settings.embedding_model_id
            ),
            revision=emb_rev,
            loaded=emb_loaded,
            cached_locally=emb_cached,
            offline_only=self.settings.ai_offline_only,
            detail=self._embedding_error,
        )

        nli_loaded = self._nli_backend is not None
        nli_cached = nli_loaded or _is_model_cached(
            cache_dir, self.settings.nli_model_id
        )
        nli_rev = (
            self._nli_backend.model_revision
            if self._nli_backend is not None
            else _resolve_cached_revision(
                cache_dir,
                self.settings.nli_model_id,
                self.settings.nli_model_revision,
            )
        )
        nli_status = ModelSlotStatus(
            role="nli",
            model_id=(
                self._nli_backend.model_id
                if self._nli_backend is not None
                else self.settings.nli_model_id
            ),
            revision=nli_rev,
            loaded=nli_loaded,
            cached_locally=nli_cached,
            offline_only=self.settings.ai_offline_only,
            detail=self._nli_error,
        )

        return emb_status, nli_status
