

def test_every_quality_rule_kind_yields_a_valid_odcs_contract():
    from semantic_forge.services import contracts
    rules = [{"dataset": "a", "field": "x", "rule": "not_null"}, {"dataset": "a", "field": "x", "rule": "unique"},
             {"dataset": "a", "field": "", "rule": "row_count_min", "value": "100"},
             {"dataset": "a", "field": "x", "rule": "valid_values", "value": "A,B"}]
    for r in rules:
        q = contracts._quality(r)
        assert q is not None and not [e for e in contracts.validate({"apiVersion": "v3.0.2", "kind": "DataContract", "id": "t", "version": "1.0.0",
                                                                    "status": "draft", "schema": [{"name": "a", "quality": [q]}]})], r
