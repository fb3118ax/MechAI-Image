"""Diagram legends, handled in code so numbered items are never dropped or invented."""
import re

from langchain_core.messages import AIMessage, HumanMessage

HEADER = "**Diagram legend**"
_ASK = re.compile(r"^\W*(?:(?:what(?:'s| is)?|and|tell me about)\s+)?(?:(?:number|item|no\.?)\s*)(\d{1,2})\W*$", re.I)


def parse_legend(text):
    """Return {number: title} from the manual's raw legend text."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    items, expected, i = {}, 1, 0
    while i < len(lines):
        m = re.match(rf"^{expected}(?:\s+(\D.*))?$", lines[i])
        if not m:
            i += 1
            continue
        title = m.group(1)
        if not title:
            i += 1
            title = lines[i] if i < len(lines) else ""
        # join wrapped titles
        while i + 1 < len(lines) and not re.search(r"\s\d{1,3}$", title) and (
                title.endswith(("-", " and", " for", " of", " the")) or lines[i + 1][0].islower()):
            i += 1
            title = title[:-1] + lines[i] if title.endswith("-") else f"{title} {lines[i]}"
        items[expected] = re.sub(r"\s+\d{1,3}$", "", title)
        expected += 1
        i += 1
    return items


def format_legend(text):
    items = parse_legend(text)
    if not items:
        return ""
    return f"\n\n{HEADER}\n\n" + "\n".join(f"{n}. {t}" for n, t in items.items())


def _last_legend(history):
    for message in reversed(history):
        if isinstance(message, AIMessage) and HEADER in message.content:
            block = message.content.split(HEADER, 1)[1]
            return dict((int(n), t) for n, t in re.findall(r"(?m)^(\d{1,2})\. (.+)$", block))
    return {}


def asks_legend_item(query, history):
    m = _ASK.match(query.strip())
    return bool(m) and int(m.group(1)) in _last_legend(history)


def legend_lookup(state):
    number = int(_ASK.match(state["query"].strip()).group(1))
    answer = f"Number {number} in the diagram: {_last_legend(state['conversation_history'])[number]}."
    return {
        "grounded": True,
        "final_response": answer,
        "conversation_history": [HumanMessage(content=state["query"]), AIMessage(content=answer)],
    }
