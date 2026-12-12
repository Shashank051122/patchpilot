from __future__ import annotations


def parse_csv_line(line: str) -> list[str]:
    """Parse a single CSV line, preserving commas inside double quotes."""
    # BUG: Naive split breaks whenever a quoted field contains a comma.
    return [part.strip() for part in line.split(",")]
