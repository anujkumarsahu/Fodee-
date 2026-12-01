"""Simple concurrent read-load test (stdlib only). Usage: python load.py BASE_URL [concurrency] [seconds]
Hits the public endpoints customers use most and reports throughput, latency percentiles and error rate."""
import sys, time, threading, urllib.request, statistics, json
base = sys.argv[1].rstrip("/"); conc = int(sys.argv[2]) if len(sys.argv) > 2 else 50; secs = int(sys.argv[3]) if len(sys.argv) > 3 else 20
paths = ["/api/v1/health/", "/api/v1/locations/cities/", "/api/v1/discounts/offers/?city=phoenix", "/api/v1/restaurants/?ordering=name",
         "/api/v1/restaurants/desert-bloom-cafe/", "/api/v1/menu/items/?category__branch=1", "/api/v1/discounts/rules/?branch=1"]
lat, errs, lock = [], [0], threading.Lock(); stop = time.time() + secs
def worker(i):
    n = i
    while time.time() < stop:
        url = base + paths[n % len(paths)]; n += 1; t = time.perf_counter()
        try:
            with urllib.request.urlopen(url, timeout=15) as r: r.read(); ok = r.status == 200
        except Exception: ok = False
        d = (time.perf_counter() - t) * 1000
        with lock:
            lat.append(d)
            if not ok: errs[0] += 1
ts = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
t0 = time.time(); [t.start() for t in ts]; [t.join() for t in ts]; el = time.time() - t0
lat.sort(); q = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))]
res = {"concurrency": conc, "seconds": round(el, 1), "requests": len(lat), "rps": round(len(lat) / el, 1), "errors": errs[0],
       "error_rate_pct": round(100 * errs[0] / max(1, len(lat)), 2), "p50_ms": round(q(.5), 1), "p95_ms": round(q(.95), 1), "p99_ms": round(q(.99), 1), "max_ms": round(lat[-1], 1)}
print(json.dumps(res))
