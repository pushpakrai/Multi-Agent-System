from app.services.policies import documents, retrieve
from app.main import checked_citations, sources
from app.demo import supervisor
from evaluate_routes import evaluate, CASES


def test_policy_bm25_and_hybrid():
    result, mode = retrieve("refund cancellation eligibility")
    assert mode == "bm25" and result[0]["id"] == "P2"

    class Encoder:
        def embed_query(self, question):
            return [1.0, 0.0]

    def index():
        return Encoder(), [[0., 1.], [1., 0.], [0., 1.], [0., 1.]]

    result, mode = retrieve("refund cancellation", semantic=True, embed=index)
    assert mode == "hybrid-rrf" and result[0]["id"] == "P2"

    def broken():
        raise RuntimeError("provider unavailable")
    result, mode = retrieve("refund cancellation", semantic=True, embed=broken)
    assert mode == "bm25-fallback" and result[0]["id"] == "P2"


def test_sources_and_citations():
    state = {"route":"research", "results":[
        {"url": "https://example.test/policy", "title":"Official example", "text":"private raw"},
        {"url": "javascript:alert(1)", "title":"bad"},
    ]}
    assert sources(state) == [{"id":"1","title":"Official example","url":"https://example.test/policy","published":""}]
    assert checked_citations("Example [1]", state) == "Example [1]"
    assert "could not validate" in checked_citations("Example [2]", state)
    assert "could not validate" in checked_citations("Example", state)


def test_evaluation_metric_accounting():
    result = evaluate(supervisor)
    assert result["total"] == 20 and result["errors"] == 0
    assert result["approval_misroutes"] == 0
    assert result["correct"] + result["wrong_route"] == 20
    def failed(state):
        raise RuntimeError("unavailable")
    assert evaluate(failed)["errors"] == 20


def test_demo_policy_docs_are_marked_sample():
    assert all("(sample)" in d["title"] for d in documents())


def test_fresh_state_clears_previous_confidence():
    from app.graph import fresh_state
    assert fresh_state("hello")["confidence"] == -1
