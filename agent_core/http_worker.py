"""One HTTP exchange, isolated so DNS and trickling bodies are cancellable."""

import errno
import http.client
import json
import socket
import ssl
import sys
import urllib.error
import urllib.request


def failure_kind(error):
    """Keep transient causes across the process boundary without returning URLs or keys."""
    if isinstance(error, urllib.error.HTTPError):
        return None
    cause = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(cause, TimeoutError):
        return "timeout"
    if isinstance(cause, (http.client.IncompleteRead, ConnectionResetError, BrokenPipeError)):
        return "transient"
    if isinstance(cause, (ConnectionError, ssl.SSLEOFError)):
        return "connection"
    if isinstance(cause, socket.gaierror):
        return "connection" if cause.errno == socket.EAI_AGAIN else None
    if isinstance(cause, OSError) and cause.errno in {
        errno.ENETDOWN, errno.ENETRESET, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ETIMEDOUT,
    }:
        return "connection"
    return None


def exchange(endpoint, key, payload, timeout):
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"reply": json.load(response)}
    except urllib.error.HTTPError as error:
        with error:
            detail = error.read(500) if error.code == 400 else b""
            return {"status": error.code, "format": b"response_format" in detail.lower()}
    except (OSError, http.client.IncompleteRead) as error:
        return {failure_kind(error) or "permanent": True}


if __name__ == "__main__":
    json.dump(exchange(*json.load(sys.stdin.buffer)), sys.stdout)
