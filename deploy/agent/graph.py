from langgraph.graph import StateGraph, END
from agent.state import AgentState
from agent.classifier import classifier
from agent.retrievers import text_retriever
from agent.unknown_handler import unknown_handler
from agent.confidence_score import confidence_score
from agent.conversation import conversation
from agent.input_guardrail import input_guardrail
from agent.output_guardrail import output_guardrail
from agent.alias_expansion import alias_expansion
from agent.query_expansion import query_expansion
from agent.semantic_cache import check_cache
from agent.legend import asks_legend_item, legend_lookup
from agent.image_attach import image_attach, wants_image, is_context_free


def image_intent(state):
    """Runs before alias_expansion, so it sees the user's own words."""
    query = state["query"]
    if not wants_image(query):
        return {"wants_image": False}
    topic = state.get("current_topic", "").removeprefix("Show me images for: ")
    if is_context_free(query) and topic:
        rewritten = f"Show me images for: {topic}"
        return {"wants_image": True, "query": rewritten, "image_query": rewritten}
    return {"wants_image": True, "image_query": query}


def route_after_input_guard(state):
    if state["guardrail_status"] == "pass":
        if asks_legend_item(state["query"], state["conversation_history"]):
            return "legend_lookup"
        return "image_intent"
    return "blocked_input"


def route_after_cache(state):
    """Cache hit → END (response already populated). Miss → alias_expansion,
    so the classifier always sees the alias-expanded query (e.g. bare 'dsc'
    resolved to 'DSC (Dynamic Stability Control)') rather than routing
    ambiguous shorthand to unknown before expansion gets a chance to run."""
    if state.get("cache_hit"):
        return "cache_hit_end"
    return "alias_expansion"


def route_intent(state):
    intent = state["intent"]
    if intent == "unknown":
        return "unknown_handler"
    else:
        return "text_retriever"


graph = StateGraph(AgentState)
graph.add_node('input_guardrail',  input_guardrail)
graph.add_node('image_intent',     image_intent)
graph.add_node('legend_lookup',    legend_lookup)
graph.add_edge('legend_lookup',    END)
graph.add_node('image_attach',     image_attach)
graph.add_node('check_cache',      check_cache)
graph.add_node('alias_expansion',  alias_expansion)
graph.add_node('classifier',       classifier)
graph.add_node('query_expansion',  query_expansion)
graph.add_node('text_retriever',   text_retriever)
graph.add_node('unknown_handler',  unknown_handler)
graph.add_node('confidence',       confidence_score)
graph.add_node('conversation',     conversation)
graph.add_node('output_guardrail', output_guardrail)

graph.set_entry_point('input_guardrail')

graph.add_conditional_edges(
    "input_guardrail",
    route_after_input_guard,
    {
        "blocked_input":  END,
        "image_intent":   "image_intent",
        "legend_lookup":  "legend_lookup",
    }
)

# Image requests skip the cache: cached answers are text only.
graph.add_conditional_edges(
    "image_intent",
    lambda s: "alias_expansion" if s["wants_image"] else "check_cache",
    {"alias_expansion": "alias_expansion", "check_cache": "check_cache"},
)

graph.add_conditional_edges(
    "check_cache",
    route_after_cache,
    {
        "cache_hit_end":   END,
        "alias_expansion": "alias_expansion",
    }
)

graph.add_edge('alias_expansion', 'classifier')

graph.add_conditional_edges(
    "classifier",
    route_intent,
    {
        "text_retriever":  "query_expansion",
        "unknown_handler": "unknown_handler"
    }
)

graph.add_edge('query_expansion',  'text_retriever')
graph.add_edge('text_retriever',   'confidence')
graph.add_edge('unknown_handler',  END)
graph.add_edge('confidence',       'image_attach')
graph.add_edge('image_attach',     'conversation')
graph.add_edge('conversation',     'output_guardrail')
graph.add_edge('output_guardrail', END)

app = graph.compile()