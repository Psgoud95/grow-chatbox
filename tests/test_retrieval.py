from app.retrieval.query_parser import parse_query


def test_elss_lock_in_retrieves_elss_chunk(retriever):
    result = retriever.retrieve(parse_query("ELSS lock-in period"))
    assert result.sufficient
    assert result.chunks[0].metadata["source_id"] == "hdfc_elss_direct"


def test_legacy_alias_routes_to_flexi_cap(retriever):
    result = retriever.retrieve(parse_query("exit load on HDFC Equity Fund"))
    assert result.chunks[0].metadata["source_id"] == "hdfc_flexi_cap_direct"


def test_scheme_scope_excludes_other_schemes(retriever):
    result = retriever.retrieve(parse_query("What is the expense ratio of HDFC Mid Cap?"))
    assert result.chunks
    assert {chunk.metadata["source_id"] for chunk in result.chunks} == {"hdfc_mid_cap_direct"}


def test_follow_up_inherits_scheme(retriever):
    slots = parse_query("what about the mid cap one?", last_scheme="hdfc_elss_direct")
    assert slots.schemes == ["hdfc_mid_cap_direct"]
    result = retriever.retrieve(slots)
    assert result.chunks[0].metadata["source_id"] == "hdfc_mid_cap_direct"


def test_unscoped_question_does_not_inherit(retriever):
    slots = parse_query("Who is the RBI governor?", last_scheme="hdfc_elss_direct")
    assert slots.schemes == []
    assert slots.inherited_scheme is None
    assert retriever.retrieve(slots).sufficient is False


def test_missing_fact_is_not_sufficient(retriever):
    # No statement-download content exists in the five pages.
    result = retriever.retrieve(parse_query("How do I download my capital-gains statement?"))
    assert result.sufficient is False


def test_similarity_scores_are_reported(retriever):
    result = retriever.retrieve(parse_query("HDFC ELSS expense ratio"))
    assert 0 <= result.best_similarity <= 1
    assert result.debug["candidates"]
