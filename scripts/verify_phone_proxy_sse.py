"""
Verify Vite :5173 same-origin proxy for login, health, and unbuffered Live Lab SSE events.

Usage (with `docker compose up -d --build` running):
  .\\venv\\Scripts\\python.exe scripts/verify_phone_proxy_sse.py
"""

import sys
import threading
import time
import httpx


def main(base_url: str = "http://localhost:5173") -> int:
    api_base = f"{base_url}/api/v1"

    # 1. Health through Vite proxy
    h_res = httpx.get(f"{api_base}/health", timeout=10)
    assert h_res.status_code == 200, f"Health via proxy failed: {h_res.status_code}"
    print(f"[OK] GET {api_base}/health -> 200 ({h_res.json().get('status')})")

    # 2. Verify served api.ts uses relative /api/v1 for non-localhost origins
    api_ts = httpx.get(f"{base_url}/src/api.ts", timeout=10).text
    assert "isNonLocalhostOrigin" in api_ts and '"/api/v1"' in api_ts, "api.ts missing non-localhost relative /api/v1 guard"
    print("[OK] Served src/api.ts forces relative /api/v1 on non-localhost origins")

    # 3. Verify sign-in works via same-origin proxy (simulating phone Origin header)
    login = httpx.post(
        f"{api_base}/auth/login",
        json={"email": "admin@gba.civic.in", "password": "admin123"},
        headers={"Origin": "http://10.184.218.5:5173"},
        timeout=10,
    )
    assert login.status_code == 200, f"Proxy login failed: {login.status_code} {login.text}"
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    print("[OK] POST /api/v1/auth/login via Vite proxy -> 200")

    # 4. Reset Live Lab and verify unbuffered one-by-one SSE delivery while stream remains open
    assert httpx.post(f"{api_base}/live-lab/reset", headers=headers, timeout=10).status_code == 200

    received = []
    done = threading.Event()

    def _read_sse():
        with httpx.stream("GET", f"{api_base}/live-lab/events?tab_id=verify-proxy", headers=headers, timeout=15) as r:
            assert r.status_code == 200
            cur_evt = None
            for line in r.iter_lines():
                if line.startswith("event:"):
                    cur_evt = line[6:].strip()
                elif line.startswith("data:") and cur_evt:
                    received.append((round(time.monotonic(), 3), cur_evt))
                    cur_evt = None
                    if len(received) >= 6:
                        done.set()
                        break

    reader = threading.Thread(target=_read_sse, daemon=True)
    reader.start()
    time.sleep(0.5)

    for _ in range(5):
        sr = httpx.post(f"{api_base}/live-lab/stream/step", headers=headers, timeout=10)
        assert sr.status_code == 200, f"Step failed: {sr.status_code} {sr.text}"
        time.sleep(0.15)

    ok = done.wait(timeout=5.0)
    assert ok, f"Timed out waiting for unbuffered SSE events via proxy; received={received}"
    pipeline_events = [evt for _, evt in received if evt != "stream_status"][:5]
    expected = [
        "report_received",
        "report_classified",
        "issue_linked_or_created",
        "priority_scored",
        "queue_reordered",
    ]
    assert pipeline_events == expected, f"Unexpected SSE event sequence: {pipeline_events}"
    print(f"[OK] Unbuffered SSE events delivered through Vite proxy: {pipeline_events}")

    httpx.post(f"{api_base}/live-lab/reset", headers=headers, timeout=10)
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5173"
    raise SystemExit(main(target))
