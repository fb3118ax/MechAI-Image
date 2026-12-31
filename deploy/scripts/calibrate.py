"""Print source-match scores for answerable and unanswerable questions.

Run from the folder holding .env:  python -m scripts.calibrate
Edit the two lists (aim for 10-15 each), then set the cut-offs between the groups.
"""
import agent.retrievers as retrievers
from agent.confidence_score import confidence_score
from agent.query_expansion import query_expansion

retrievers._cross_encoder = None  # the deployed container has no reranker

ANSWERABLE = [
    "What do the steering wheel buttons do?",
    "Where is the VIN located?",
    "How do I adjust the steering wheel?",
    "How do I operate the exterior mirrors?",
    "How do I open the bonnet?",
    "How does the rain sensor work?",
]
NOT_IN_MANUAL = [
    "What is the resale value of this car?",
    "How do I replace the timing chain?",
    "What is the capital of France?",
    "Which insurance should I buy?",
    "How do I remap the engine for more power?",
    "What is the torque for the cylinder head bolts?",
]


def score(question):
    state = {"query": question, "conversation_history": [], "current_topic": "", "user_type": "owner"}
    state.update(query_expansion(state))
    state.update(retrievers.text_retriever(state))
    return confidence_score(state)["confidence_score"]


for label, questions in (("ANSWERABLE", ANSWERABLE), ("NOT IN MANUAL", NOT_IN_MANUAL)):
    scores = sorted((score(q), q) for q in questions)
    print(f"\n{label}: min {scores[0][0]:.2f}, max {scores[-1][0]:.2f}")
    for value, q in scores:
        print(f"  {value:.2f}  {q}")
