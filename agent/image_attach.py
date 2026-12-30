"""Attach manual images, only when the user asks for them.

Images are looked up by the pages text retrieval already found (no image
vector search), then filtered by their captions.
"""
import json
import logging
import re
from pathlib import Path

from config.settings import client, LLM_MODEL, IMAGE_BASE_URL, IMAGE_MAX_RESULTS

_MANIFEST_PATH = Path(__file__).resolve().parent.parent / "image_manifest.json"
MANIFEST = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))

_WANTS = re.compile(r"\b(images?|pictures?|photos?|diagrams?|illustrations?|show me|looks? like)\b", re.I)
_FILLER = {"show", "me", "the", "a", "an", "of", "it", "that", "this", "please", "can", "you",
           "image", "images", "picture", "pictures", "photo", "photos", "diagram", "diagrams",
           "illustration", "illustrations", "what", "does", "look", "looks", "like"}


def wants_image(query: str) -> bool:
    return bool(_WANTS.search(query))


def is_context_free(query: str) -> bool:
    """'show me that' has no topic of its own."""
    words = re.findall(r"[a-z]+", query.lower())
    return bool(words) and set(words) <= _FILLER


def _candidates(chunks):
    pages = [c["metadata"].get("page_number") for c in chunks]
    pages = [p for p in pages if p is not None]
    found = {}
    for page in pages:
        for img in MANIFEST.get(str(page), []):
            found[img["file"]] = img
    # A labelled diagram's legend can run onto the next two pages.
    for page in pages:
        for earlier in (page - 1, page - 2):
            for img in MANIFEST.get(str(earlier), []):
                if img["type"] == "reference_diagram":
                    found[img["file"]] = img
    return list(found.values())


def _rank(query, candidates):
    listing = "\n".join(f"{i}: {c['caption'][:600]}" for i, c in enumerate(candidates))
    prompt = (f'User question: "{query}"\n\nNumbered captions of manual images:\n{listing}\n\n'
              "Return ONLY a JSON array of the numbers of images that show what the user asked "
              "to see, most relevant first. Return [] if none do.")
    try:
        reply = client.chat.completions.create(
            model=LLM_MODEL, timeout=30, messages=[{"role": "user", "content": prompt}])
        raw = reply.choices[0].message.content
        keep = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
        return [candidates[i] for i in dict.fromkeys(keep)
                if isinstance(i, int) and 0 <= i < len(candidates)]
    except Exception:
        logging.getLogger(__name__).exception("Image ranking failed; returning no images")
        return []


def image_attach(state):
    if not state.get("wants_image") or not state.get("retrieved_chunks"):
        return {"images": []}
    candidates = _candidates(state["retrieved_chunks"])
    if not candidates:
        return {"images": []}
    picked = _rank(state["query"], candidates)[:IMAGE_MAX_RESULTS]
    return {"images": [f"{IMAGE_BASE_URL}/{c['file']}" for c in picked]}
