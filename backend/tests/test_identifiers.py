from app.services.identifiers import make_unique, sanitize_identifier


def test_sanitize_identifier():
    assert sanitize_identifier("Total Revenue ($)", "col_1") == "total_revenue"
    assert sanitize_identifier("  Order-ID  ", "col_1") == "order_id"


def test_sanitize_prefixes_digits_and_handles_empty():
    assert sanitize_identifier("2024 Sales", "col_1") == "col_2024_sales"
    assert sanitize_identifier("2024", "col_1", digit_prefix="t_") == "t_2024"
    assert sanitize_identifier("$$$", "col_7") == "col_7"


def test_make_unique():
    assert make_unique(["a", "a", "b", "a"]) == ["a", "a_2", "b", "a_3"]