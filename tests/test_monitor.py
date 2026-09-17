from scripts.monitor import compare_models, Model


def test_compare_models():
    prev = [{"id": "a", "name": "A", "url": "x"}, {"id": "b", "name": "B", "url": "x"}]
    cur = [Model("b", "B2", "x"), Model("c", "C", "x")]
    added, removed, changed = compare_models(prev, cur)
    assert [m.id for m in added] == ["c"]
    assert [m["id"] for m in removed] == ["a"]
    assert changed == [{"id": "b", "before": "B", "after": "B2"}]
