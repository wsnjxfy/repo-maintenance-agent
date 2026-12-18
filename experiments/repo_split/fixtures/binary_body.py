"""Prepare the public binary PUT locally, without sending a request."""
import requests


def test_binary_put():
    raw = "ööö".encode("utf-8")
    prepared = requests.Request("PUT", "http://example.com/put", data=raw).prepare()
    assert prepared.body == raw
    assert prepared.headers["Content-Length"] == str(len(raw))
