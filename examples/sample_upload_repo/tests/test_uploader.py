import pytest

from uploader import build_storage_key


def test_simple_filename() -> None:
    assert build_storage_key("avatar.png", "u1") == "uploads/u1/avatar.png"


def test_filename_with_spaces_is_sanitized() -> None:
    assert build_storage_key("my holiday photo.png", "u1") == "uploads/u1/my_holiday_photo.png"


def test_empty_filename_raises() -> None:
    with pytest.raises(ValueError):
        build_storage_key("   ", "u1")
