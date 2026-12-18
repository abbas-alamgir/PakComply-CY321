"""
Dashboard load test (BUILD_SPEC 13.7): the dashboard API must answer in under
500 ms at the 95th percentile for a tenant with 10,000 resources.

    python manage.py seed_demo --reset --resources 10000
    python manage.py runserver            # or the production stack
    python scripts/load_test.py --base http://127.0.0.1:8000 --email it@demofintech.pk --password <printed>

Uses only the standard library. Signs in once per worker, then calls
GET /api/v1/dashboard repeatedly and prints p50 / p95 / max.
"""
import argparse
import http.cookiejar
import json
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def session(base, email, password):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(f'{base}/api/v1/auth/csrf').read()
    token = next(c.value for c in jar if c.name == 'csrftoken')
    req = urllib.request.Request(  # noqa: S310 - scheme checked in main()f'{base}/api/v1/auth/login', method='POST',
                                 data=json.dumps({'email': email, 'password': password}).encode(),
                                 headers={'Content-Type': 'application/json', 'X-CSRFToken': token,
                                          'Referer': base, 'Origin': base})
    opener.open(req).read()
    return opener


def worker(base, email, password, n):
    opener = session(base, email, password)
    times = []
    for _ in range(n):
        start = time.perf_counter()
        with opener.open(f'{base}/api/v1/dashboard') as resp:
            resp.read()
            if resp.status != 200:
                raise RuntimeError(f'dashboard returned {resp.status}')
        times.append((time.perf_counter() - start) * 1000)
    return times


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:8000')
    ap.add_argument('--email', required=True)
    ap.add_argument('--password', required=True)
    ap.add_argument('--users', type=int, default=5)
    ap.add_argument('--requests', type=int, default=40, help='requests per user')
    ap.add_argument('--target-ms', type=float, default=500)
    a = ap.parse_args()
    if not a.base.startswith(('http://', 'https://')):
        ap.error('--base must be an http(s) URL')
    with ThreadPoolExecutor(a.users) as pool:
        runs = list(pool.map(lambda _: worker(a.base, a.email, a.password, a.requests), range(a.users)))
    times = sorted(t for run in runs for t in run)
    p95 = times[int(len(times) * 0.95) - 1]
    print(f'requests={len(times)} p50={statistics.median(times):.0f}ms p95={p95:.0f}ms max={times[-1]:.0f}ms')
    ok = p95 < a.target_ms
    print('PASS' if ok else 'FAIL', f'(target p95 < {a.target_ms:.0f} ms)')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
