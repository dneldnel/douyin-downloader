from pathlib import Path
from urllib import parse

from py_mini_racer import MiniRacer

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
JS_FILE = Path(__file__).with_name("a_bogus.js")


def sign(params: dict[str, str]) -> str:
    context = MiniRacer()
    context.eval(JS_FILE.read_text(encoding="utf-8"))
    query = parse.unquote(parse.urlencode(params))
    return context.call("generate_a_bogus", query, USER_AGENT)
