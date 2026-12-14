"""The freshness tool. Opens every distinct URL in the two source-of-truth
tables and reports which still answer. It never edits the data.

Reads:  data/places-checked.csv     (Canada: report_url, lead_url)
        data/provinces.csv          (Canada: page_url, finder_url)
        us/data/systems-checked.csv (United States: report_url), when present
        us/data/states.csv          (United States: each state's page_url, finder_url), when present
One combined report: a URL used by both countries is checked once.
Writes: pipeline/out/link-report.csv
        columns: url, http_code, final_url, result, used_by
        pipeline/out/link-summary.json   counts overall and by country, failed and blocked lists
        result is one of:
          ok                    answered 2xx/3xx on the same site
          redirected-elsewhere  answered, but ended on a different host
          blocked-checker       HTTP 403: the site refuses automated visits; the
                                page usually opens in a browser (check by hand)
          failed                a real failure: 404, 410, any other 4xx, 5xx after
                                the retry, DNS, timeout, connection error
Each request: browser user agent, follows redirects, 20 second timeout, one
retry; at most 4 requests at a time. Plain Python (urllib), no extra packages.
Prints both counts. Exit code 1 only when a link really failed; a
blocked-checker link alone does not fail the run.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I pipeline/check_links.py
"""
import csv, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

US_CHECKED = "us/data/systems-checked.csv"
US_STATES = "us/data/states.csv"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
           "Accept-Language": "en-CA,en;q=0.9,fr-CA;q=0.8"}


def host(u):
    h = (urllib.parse.urlsplit(u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def same_site(a, b):
    ha, hb = host(a), host(b)
    if ha == hb:
        return True
    # a move inside the same registered site (city.ca -> www2.city.ca) is not "elsewhere"
    ra, rb = ".".join(ha.split(".")[-2:]), ".".join(hb.split(".")[-2:])
    return ra == rb and ra not in ("gc.ca", "gov.bc.ca", "on.ca", "qc.ca")


def open_url(url):
    """GET with redirects followed, 308 included (urllib before Python 3.11 does not follow 308)."""
    cur = url
    for _ in range(6):
        try:
            req = urllib.request.Request(cur, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read(2048)
                return r.status, r.geturl()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code == 308 else None
            if not loc:
                raise
            cur = urllib.parse.urljoin(cur, loc)
    raise urllib.error.URLError("too many redirects")


def fetch(url):
    last = ("", url, "failed")
    for attempt in range(2):
        try:
            code, final = open_url(url)
            return (str(code), final, "ok" if same_site(url, final) else "redirected-elsewhere")
        except urllib.error.HTTPError as e:
            if e.code == 403:
                return (str(e.code), e.geturl() or url, "blocked-checker")
            last = (str(e.code), e.geturl() or url, "failed")
        except Exception as e:
            last = (type(e).__name__, url, "failed")
        if attempt == 0:
            time.sleep(2)
    return last


def main():
    used = {}
    status_of = {}
    with open("data/places-checked.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("report_url", "lead_url"):
                u = (r.get(k) or "").strip()
                if u:
                    used.setdefault(u, []).append(f"{r['csduid']} {r['name']} ({k})")
                    if k == "report_url":
                        status_of[u] = r.get("report_status", "")
    with open("data/provinces.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("page_url", "finder_url"):
                u = (r.get(k) or "").strip()
                if u:
                    used.setdefault(u, []).append(f"{r['code']} ({k})")
    country = {u: "CA" for u in used}
    if os.path.exists(US_CHECKED):
        with open(US_CHECKED, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                u = (r.get("report_url") or "").strip()
                if u:
                    used.setdefault(u, []).append(f"US {r['pwsid']} {r['name']}, {r['state']} (report_url)")
                    country[u] = "CA+US" if country.get(u) == "CA" else "US"
    else:
        print(f"note: {US_CHECKED} not found, Canada only")
    if os.path.exists(US_STATES):
        with open(US_STATES, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                for k in ("page_url", "finder_url"):
                    u = (r.get(k) or "").strip()
                    if u:
                        used.setdefault(u, []).append(f"US state {r['code']} ({k})")
                        country[u] = "CA+US" if country.get(u) == "CA" else "US"
    else:
        print(f"note: {US_STATES} not found, no United States state pages")
    urls = sorted(used)
    print(f"checking {len(urls)} distinct URLs, 4 at a time ...", flush=True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = dict(zip(urls, ex.map(fetch, urls)))
    with open("pipeline/out/link-report.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["url", "http_code", "final_url", "result", "used_by"])
        for u in urls:
            code, final, res = results[u]
            w.writerow([u, code, final, res, "; ".join(used[u])])
    failed = [u for u in urls if results[u][2] == "failed"]
    blocked = [u for u in urls if results[u][2] == "blocked-checker"]
    counts, by_country = {}, {}
    for u, (code, final, res) in results.items():
        counts[res] = counts.get(res, 0) + 1
        c = by_country.setdefault(country.get(u, "CA"), {})
        c[res] = c.get(res, 0) + 1
    print("results:", counts)
    print("by country:", by_country)
    with open("pipeline/out/link-summary.json", "w", encoding="utf-8") as f:
        json.dump({"checked": time.strftime("%Y-%m-%d"), "urls": len(urls), "results": counts, "by_country": by_country,
                   "failed": [{"url": u, "code": results[u][0], "used_by": used[u]} for u in failed],
                   "blocked_checker": blocked}, f, indent=1)
    print(f"blocked-checker (HTTP 403, check in a browser): {len(blocked)} | failed: {len(failed)}")
    if failed:
        for u in failed[:40]:
            print(f"  {results[u][0]:>18}  {u}")
        if len(failed) > 40:
            print(f"  ... and {len(failed) - 40} more in pipeline/out/link-report.csv")
    print("wrote pipeline/out/link-report.csv and pipeline/out/link-summary.json")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
