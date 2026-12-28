import runpy
from pathlib import Path

find_token = runpy.run_path(str(Path(__file__).parents[1] / "scripts/save_claude_token.py"))["find_token"]
TOKEN = "sk-ant-oat01-" + "Ab3_-" * 19


def test_token_on_one_line():
    assert find_token(f"\x1b[32mYour token:\x1b[39m\r\n\r\n\x1b[33m{TOKEN}\x1b[39m\r\n\r\nStore this token\r\n") == TOKEN


def test_token_wrapped_by_a_narrow_terminal():
    for width in (40, 80):
        lines = "\r\n".join(TOKEN[i : i + width] for i in range(0, len(TOKEN), width))
        assert find_token(f"token (valid for 1 year):\r\n\r\n\x1b[33m{lines}\x1b[39m\r\n\r\nStore this token\r\n") == TOKEN
        assert find_token(f"\r\n\x1b[1C{lines.replace(chr(10), chr(10) + chr(27) + '[1C')}\r\n\r\nStore\r\n") == TOKEN


def test_next_sentence_is_not_swallowed():
    assert find_token(f"{TOKEN}\r\nStore this token securely.\r\n") == TOKEN
    assert find_token("Login failed\r\n") is None
