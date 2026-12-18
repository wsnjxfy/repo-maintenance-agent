"""Exercise the request boundary and its distinct URL and form contracts offline."""
import io

import pytest
import requests


@pytest.mark.parametrize("kind", ["binary", "mixed", "stream", "form", "url", "text"])
def test_generated(kind):
    url = "http://example.com/path?existing=1#anchor"
    raw = bytes([0, 255, 128, 65])
    data = {"stream": io.BytesIO(raw), "form": [("key", "two words")],
            "text": "plain text", "url": None}.get(kind, raw)
    params = b"key=two%20words" if kind in {"mixed", "url"} else None
    prepared = requests.Request("POST", url, params=params, data=data).prepare()
    expected = "http://example.com/path?existing=1&key=two%20words#anchor" if params else url
    assert prepared.url == expected
    if kind == "stream":
        assert prepared.body is data
    elif kind == "form":
        assert prepared.body == "key=two+words"
    else:
        assert prepared.body == data
    if kind in {"binary", "mixed", "stream"}:
        assert prepared.headers["Content-Length"] == str(len(raw))
