"""Build-time warm-up: download the embedding model into EMBEDDING_CACHE_DIR and validate configuration,
so the running service never downloads models and fails the *build* (not the first request) on bad config.

Usage (Render build command):  python -m app.warmup
"""
from .core.config import get_settings
from .retrieval.embeddings import build_embedder


def main() -> None:
    s = get_settings()
    s.validate()
    emb = build_embedder(s.embedding_provider, s.embedding_model, s.embedding_cache_dir, s.hybrid_alpha)
    emb.embed(["warm-up"])
    print(f"warm-up ok: {emb.name} (cache: {s.embedding_cache_dir})")


if __name__ == "__main__":
    main()
