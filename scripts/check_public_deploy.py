"""Read-only deployment smoke checks; safe to run from another laptop.

Usage:
    python scripts/check_public_deploy.py \
      --frontend https://flowops.vercel.app \
      --backend https://flowops-api.up.railway.app

No AI requests or DB mutations are made.
"""

import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(url: str, *, method: str = "GET", headers=None):
    req = Request(url, method=method, headers=headers or {})
    with urlopen(req, timeout=20) as response:
        return response.status, response.headers, response.read()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend", required=True, help="Public Vercel HTTPS origin")
    parser.add_argument("--backend", required=True, help="Public Railway HTTPS origin")
    args = parser.parse_args()
    frontend = args.frontend.rstrip("/")
    backend = args.backend.rstrip("/")

    if not all(url.startswith("https://") for url in (frontend, backend)):
        parser.error("Public frontend and backend URLs must both use https://")

    checks = [
        ("Vercel frontend", f"{frontend}/", "html"),
        ("FastAPI health", f"{backend}/health", "json"),
        ("Database ready", f"{backend}/ready", "json"),
        ("List cases", f"{backend}/api/cases?limit=1", "json"),
    ]
    passed = 0
    for label, url, kind in checks:
        try:
            status, _, content = request(url)
            if status != 200:
                raise AssertionError(f"HTTP {status}")
            if kind == "json":
                payload = json.loads(content)
                assert payload.get("success") is True, payload
            elif not content or b"<html" not in content.lower():
                raise AssertionError("Unexpected frontend response")
            print(f"[PASS] {label}")
            passed += 1
        except (HTTPError, URLError, ValueError, AssertionError) as exc:
            print(f"[FAIL] {label}: {exc}")

    # Browsers issue preflights for JSON POSTs across origins.
    try:
        status, headers, _ = request(
            f"{backend}/api/search/cases",
            method="OPTIONS",
            headers={
                "Origin": frontend,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert status == 200, status
        assert headers.get("Access-Control-Allow-Origin") == frontend, headers
        print("[PASS] Vercel -> Railway CORS preflight")
        passed += 1
    except (HTTPError, URLError, AssertionError) as exc:
        print(f"[FAIL] Vercel -> Railway CORS preflight: {exc}")

    total = len(checks) + 1  # Includes the CORS preflight.
    print(f"Result: {passed}/{total} smoke checks passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
