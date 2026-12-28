"""The text the cross-encoder reranker reads for a drama, shared by training and search.

Training (training/steps/step4_generate_reranker_data.py) and the API must build it the
same way, or the reranker scores text it never saw in training.
"""

MAX_TAGS = 15


def reranker_document(drama: dict) -> str:
    title = str(drama.get("Title") or drama.get("title") or "").strip()
    genres = str(drama.get("Genre") or drama.get("genres") or "").strip()
    tags = [t.strip() for t in str(drama.get("keywords") or "").split(",") if t.strip()]
    description = " ".join(str(drama.get("Description") or drama.get("description") or "").split())
    parts = [title]
    if genres:
        parts.append(f"Genres: {genres}")
    if tags:
        parts.append(f"Tags: {', '.join(tags[:MAX_TAGS])}")
    if description:
        parts.append(description)
    return ". ".join(parts)
