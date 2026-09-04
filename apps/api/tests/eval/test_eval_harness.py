"""Phase 8: local eval suite. Citation-verify fail case included. No Ollama."""

from donna_api.eval_harness import run_suite, score_case


def test_citation_fail_case_is_in_suite() -> None:
    report = run_suite()
    cite = [r for r in report["results"] if r["route"] == "cite"]
    assert cite, "suite must include a citation-verify case"
    fail = [r for r in cite if r["expect"] == "fail"]
    assert fail, "suite must include a failing citation-verify case"
    assert fail[0]["passed"] is True
    assert fail[0]["ok"] is False
    assert report["phone_home"] is False
    assert report["passed"] is True


def test_invented_quote_does_not_verify() -> None:
    row = score_case(
        {
            "id": "invented",
            "route": "cite",
            "source": "The liability cap is $1,000,000 per claim.",
            "claim": "The cap is $20,000,000 per claim.",
            "expect": "fail",
        }
    )
    assert row["ok"] is False
    assert row["passed"] is True


def test_routes_scored_separately() -> None:
    scores = run_suite()["scores"]
    for route in ("extract", "reason", "draft", "cite"):
        assert route in scores
