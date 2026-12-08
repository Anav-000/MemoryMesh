"""Download, cache locally, and verify Phase 2 embedding and NLI models.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.prepare_models
"""

from __future__ import annotations

from pathlib import Path
import sys
from time import perf_counter

from app.core.config import get_settings
from app.services.ai.model_registry import ModelRegistry


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total_bytes = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return round(total_bytes / (1024 * 1024), 2)


def main() -> int:
    settings = get_settings()
    cache_dir = Path(settings.model_cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    registry = ModelRegistry(settings)

    print(f"Preparing local AI models in cache: {cache_dir}")
    print(f"Configured embedding model: {settings.embedding_model_id}")
    print(f"Configured NLI model:       {settings.nli_model_id}")

    try:
        emb_start = perf_counter()
        emb_backend = registry.get_embedding_backend(allow_download=True)
        emb_load_ms = round((perf_counter() - emb_start) * 1000, 2)

        emb_out = emb_backend.encode(
            "Server A runs Python 3.10 in production.",
            max_input_chars=settings.ai_max_input_chars,
        )
        print(
            f"[Embedding OK] id={emb_out.model_id} rev={emb_out.model_revision} "
            f"dim={emb_out.dimension} load_ms={emb_load_ms} infer_ms={emb_out.latency_ms}"
        )

        nli_start = perf_counter()
        nli_backend = registry.get_nli_backend(allow_download=True)
        nli_load_ms = round((perf_counter() - nli_start) * 1000, 2)

        nli_out = nli_backend.predict(
            "Server A runs Python 3.10 in production.",
            "Server A runs Python 3.12 in production.",
            max_input_chars=settings.ai_max_input_chars,
        )
        print(
            f"[NLI OK] id={nli_out.model_id} rev={nli_out.model_revision} "
            f"id2label={nli_out.label_mapping} label={nli_out.predicted_label.value} "
            f"scores={nli_out.scores} load_ms={nli_load_ms} infer_ms={nli_out.latency_ms}"
        )

        # Verify offline reload from local cache works with local_files_only=True
        offline_registry = ModelRegistry(settings)
        offline_emb, offline_nli = offline_registry.ensure_models_ready(allow_download=False)
        _ = offline_emb.encode("Offline test.", max_input_chars=settings.ai_max_input_chars)
        _ = offline_nli.predict(
            "Server A uses Python 3.10.",
            "Server A runs Python 3.10.",
            max_input_chars=settings.ai_max_input_chars,
        )
        print(f"[Offline Cache OK] cache_size_mb={_dir_size_mb(cache_dir)}")
        return 0
    except Exception as exc:
        print(f"[Model Preparation FAILED] {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
