"""Attach manual images, only when the user asks for them.

Images are looked up by the pages text retrieval already found (no image
vector search), then filtered by their captions.
"""
import json
import logging
import re
from pathlib import Path

from agent.legend import parse_legend
from config.settings import client, LLM_MODEL, IMAGE_BASE_URL, IMAGE_MAX_RESULTS

_MANIFEST_PATH = Path(__file__).resolve().parent.parent / "image_manifest.json"
MANIFEST = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
# Section headings of pages that hold a labelled diagram.
HEADINGS = json.loads(_MANIFEST_PATH.with_name("image_headings.json").read_text(encoding="utf-8"))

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


def _heading_matches(query):
    """Labelled diagrams under a heading that names what was asked for,
    even when text retrieval landed on other pages."""
    words = set(re.findall(r"[a-z]+", query.lower())) - _FILLER
    if not words:
        return []
    return [img for page, headings in HEADINGS.items()
            if any(words <= set(re.findall(r"[a-z]+", h.lower())) for h in headings)
            for img in MANIFEST[page] if img["type"] == "reference_diagram"]


def _candidates(chunks, query):
    pages = [c["metadata"].get("page_number") for c in chunks]
    pages = [p for p in pages if p is not None]
    found = {img["file"]: img for img in _heading_matches(query)}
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


_QUESTION = {"what", "do", "does", "how", "where", "is", "are", "i", "my", "to", "for", "show"}


def _legend_match(query, candidates):
    """A labelled diagram with one numbered item naming everything that was asked about."""
    words = set(re.findall(r"[a-z]+", query.lower())) - _FILLER - _QUESTION
    hits = [c for c in candidates
            if words and any(words <= set(re.findall(r"[a-z]+", title.lower()))
                             for title in parse_legend(c.get("legend", "")).values())]
    return [max(hits, key=lambda c: len(c["legend"]))] if hits else []


def _rank(query, candidates):
    listing = "\n".join(
        f"{i}: [{' / '.join(HEADINGS.get(c['file'].split('_')[1], []))}] {c['caption'][:600]}"
        for i, c in enumerate(candidates))
    prompt = (f'User question: "{query}"\n\nNumbered captions of manual images:\n{listing}\n\n'
              "Return ONLY a JSON array of the numbers of images that show what the user asked "
              "to see, most relevant first. If they name a part in general, put the labelled "
              "overview diagram of that part first. For a how-to question, include images "
              "of the controls or steps involved. Return [] if none do.")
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
        return {"images": [], "image_legend": ""}
    candidates = _candidates(state["retrieved_chunks"], state["query"])
    subject = state.get("image_query") or state["query"]
    picked = _rank(subject, candidates) if candidates else []
    # A labelled diagram under a matching heading is the overview: show it first.
    # Decided in code, so the ranking model cannot drop it.
    labelled = [img for img in _heading_matches(subject) if img.get("legend")]
    if labelled:
        overview = max(labelled, key=lambda img: len(img["legend"]))
        picked = [overview] + [c for c in picked if c["file"] != overview["file"]]
    # The user asked to see something: fall back to the best retrieved page with images.
    if not picked:
        picked = _legend_match(subject, candidates)
    if not picked:
        for chunk in state["retrieved_chunks"]:
            picked = MANIFEST.get(str(chunk["metadata"].get("page_number")), [])[:2]
            if picked:
                break
    picked = picked[:IMAGE_MAX_RESULTS]
    # Only the first image's legend goes to the answer, so numbers are unambiguous.
    legend = picked[0].get("legend", "") if picked else ""
    return {"images": [f"{IMAGE_BASE_URL}/{c['file']}" for c in picked], "image_legend": legend}
