import random
import runpy
import string
from pathlib import Path

find_token = runpy.run_path(str(Path(__file__).parents[1] / "scripts/save_claude_token.py"))["find_token"]
ABC = string.ascii_letters + string.digits + "_-"


def rows_of(text: list[str], cols: int) -> list[str]:
    return [t[i : i + cols] for t in text for i in range(0, max(len(t), 1), cols)]


def redraw(old: list[str], new: list[str]) -> str:
    """Repaint `old` as `new` the way Claude does: only changed cells, jumping over equal ones."""
    out = f"\x1b[{len(old)}A\r"
    for y, line in enumerate(new):
        before = old[y] if y < len(old) else ""
        x = 0
        while x < max(len(line), len(before)):
            a, b = line[x : x + 1] or " ", before[x : x + 1] or " "
            if a == b:
                n = 1
                while x + n < len(line) and line[x + n : x + n + 1] == before[x + n : x + n + 1]:
                    n += 1
                out += f"\x1b[{n}C"
                x += n
            else:
                out += a
                x += 1
        out += "\r\n"
    return out


def test_token_survives_partial_redraws_at_any_width():
    rng = random.Random(0)
    for cols in (40, 63, 80, 100, 200):
        for _ in range(40):
            token = "sk-ant-oat01-" + "".join(rng.choices(ABC, k=95))
            url = "https://claude.com/cai/oauth/authorize?code=true&state=" + "".join(rng.choices(ABC, k=300))
            old = rows_of(["Browser didn't open? Use the url below:", "", url, "", "Paste code here if prompted >"], cols)
            new = rows_of(["", "Your OAuth token (valid for 1 year):", "", token, "", "Store this token securely."], cols)
            new += [""] * (len(old) - len(new))
            recording = "Script started on 2026-12-28\n" + "\r\n".join(old) + "\r\n" + redraw(old, new)
            assert find_token(recording, 30, cols) == token


def test_no_token():
    assert find_token("Script started\nLogin failed\r\n", 30, 80) is None
