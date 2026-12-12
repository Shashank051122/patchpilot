from mini_csv import parse_csv_line


def test_simple_csv() -> None:
    assert parse_csv_line("alice,bob,charlie") == ["alice", "bob", "charlie"]


def test_quoted_comma_csv() -> None:
    assert parse_csv_line('alice,"Doe, Jane",42') == ["alice", "Doe, Jane", "42"]
