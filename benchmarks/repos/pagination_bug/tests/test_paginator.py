from paginator import paginate


def test_first_page() -> None:
    res = paginate([1, 2, 3, 4, 5], page=1, per_page=2)
    assert res["items"] == [1, 2]
    assert res["total_pages"] == 3


def test_empty_items_has_one_page() -> None:
    res = paginate([], page=1, per_page=5)
    assert res["items"] == []
    assert res["total_pages"] == 1
