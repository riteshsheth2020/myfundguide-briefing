#!/usr/bin/env python3
"""My Fund Guide: funds-all.json, every open-ended active mutual fund scheme, Regular Plan, Growth option only.
Not included: index funds, ETFs, funds of funds, close-ended and interval schemes, institutional/unclaimed/discontinued plans.
Sources: AMFI NAVAll.txt (scheme list, latest NAV), AMFI NAV history report (one download covers every scheme), fund-extras.json (fund size, riskometer).
Finished months are kept in nav/YYYY-MM.json.gz; each run downloads only the latest months and the 5- and 10-year dates.
Returns: 1Y point to point; 3Y, 5Y, 10Y yearly average (CAGR). Risk: 36 month-end returns.
The formulas are the same as refresh-funds.php and mf-tools-lib.php on the website."""
import bisect, collections, concurrent.futures as cf, datetime as dt, gzip, json, math, os, re, statistics as st, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
# (text in AMFI's category heading, name on the website). First match wins. AMFI uses old and new SEBI names side by side.
CATS = [("Large & Mid Cap","Large & Mid Cap"),("Large Cap","Large Cap"),("Mid Cap","Mid Cap"),("Small Cap","Small Cap"),("Flexi Cap","Flexi Cap"),("Multi Cap","Multi Cap"),("Focused","Focused"),("Value Fund","Value"),("Contra","Contra"),("Dividend Yield","Dividend Yield"),("ELSS","ELSS (Tax Saver)"),
        ("Aggressive Hybrid","Aggressive Hybrid"),("Dynamic Asset Allocation","Balanced Advantage"),("Balanced Hybrid","Balanced Hybrid"),("Conservative Hybrid","Conservative Hybrid"),("Multi Asset","Multi Asset"),("Equity Savings","Equity Savings"),("Arbitrage","Arbitrage"),
        ("Overnight","Overnight"),("Liquid","Liquid"),("Money Market","Money Market"),("Ultra Short to Short","Low Duration"),("Low Duration","Low Duration"),("Ultra Short","Ultra Short Duration"),("Medium to Long","Medium to Long Duration"),("Short Duration","Short Duration"),("Short Term","Short Duration"),
        ("Medium Duration","Medium Duration"),("Medium Term","Medium Duration"),("Long Duration","Long Duration"),("Long Term","Long Duration"),("Corporate Bond","Corporate Bond"),("Banking and PSU","Banking & PSU"),("Credit Risk","Credit Risk"),("Dynamic","Dynamic Bond"),
        ("10-year","Gilt (10Y Constant Maturity)"),("10 yr","Gilt (10Y Constant Maturity)"),("Gilt","Gilt"),("Floating","Floater"),("Floater","Floater"),("Retirement","Retirement"),("Children","Children's"),("Life Cycle","Life Cycle")]
ORDER = ["Large Cap","Large & Mid Cap","Mid Cap","Small Cap","Flexi Cap","Multi Cap","Focused","Value","Contra","Dividend Yield","ELSS (Tax Saver)","Sectoral / Thematic","Aggressive Hybrid","Balanced Advantage","Multi Asset","Equity Savings","Conservative Hybrid","Balanced Hybrid","Arbitrage",
         "Overnight","Liquid","Money Market","Ultra Short Duration","Low Duration","Short Duration","Medium Duration","Medium to Long Duration","Long Duration","Corporate Bond","Banking & PSU","Credit Risk","Dynamic Bond","Gilt","Gilt (10Y Constant Maturity)","Floater","Sectoral Debt","Retirement","Children's","Life Cycle"]
SKIP_OPT = r"institutional|\binstn?\b|unclaimed|discontinued|provident|\bpf\b|retail plan|segregated"
def get(u, tries=5, timeout=40):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (myfundguide.com fund data)", "Accept-Encoding": "gzip"}), timeout=timeout) as r:
                b = r.read(); return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
        except Exception as e: err = e; time.sleep(2 + 3 * i)
    raise RuntimeError("%s: %s" % (u, err))
def category(h):
    if not h.startswith("Open Ended") or re.search(r"index fund|ETF|exchange traded|fund of funds|\bFoF", h, re.I): return None
    if re.search("Sectoral|Thematic", h): return "Sectoral Debt" if "Debt" in h else "Sectoral / Thematic"
    return next((v for k, v in CATS if k.lower() in h.lower()), None)
def universe(listed):
    """{code: {code,name,amc,cat,nav,date}} one line per scheme; also headings that could not be placed."""
    out, seen, unknown, cat, amc, head = {}, {}, collections.Counter(), None, "", ""
    for ln in get("https://portal.amfiindia.com/spages/NAVAll.txt", timeout=90).decode("utf8", "replace").splitlines():
        ln = ln.strip()
        if re.match(r"(Open|Close|Interval)", ln) and ";" not in ln: head = ln; cat = category(ln); continue
        if ln and ";" not in ln: amc = re.sub(r"\s*Mutual Fund$", "", ln, flags=re.I); continue
        p = [x.strip() for x in ln.split(";")]
        if len(p) < 8 or not p[0].isdigit(): continue
        lab, opt = (p[3] + " " + p[4]).lower(), p[5].lower()
        if "direct" in lab + opt or "regular" not in lab or "growth" not in p[3].lower() + opt: continue
        if re.search(SKIP_OPT, opt) or re.search(r"idcw|dividend|bonus|income dist", opt) or re.search(r"segregated|unit linked insurance", lab): continue
        try: nav, d = float(p[6]), dt.datetime.strptime(p[7], "%d-%b-%Y").date()
        except ValueError: continue
        if (dt.datetime.now(IST).date() - d).days > 12: continue          # matured, merged or stopped
        if not cat:
            if head.startswith("Open Ended") and not re.search(r"index fund|ETF|exchange traded|fund of funds|\bFoF", head, re.I): unknown[head] += 1
            continue
        if re.search(r"\bindex\b|\betf\b|fund of funds?\b|\bfof\b", lab): continue   # passive or fund of funds filed under another heading
        k = re.sub(r"\W+", "", p[3].lower()); old = seen.get(k)
        if old and (old in listed or p[0] not in listed) and out[old]["date"] >= d: continue
        if old: del out[old]
        name = re.sub(r"\s*[\(\[]?\s*(formerly|erstwhile|earlier) (known as|called)?.*$", "", p[3], flags=re.I); name = re.sub(r"\s+", " ", re.sub(r"\s*-?\s*(regular plan|regular|growth option|growth).*$", "", name, flags=re.I)).strip(" -")
        out[p[0]] = {"code": int(p[0]), "name": name, "amc": amc, "cat": cat, "nav": nav, "date": d}; seen[k] = p[0]
    return out, unknown
def tidy(n):
    n = re.sub(r"\s*\(?\s*(formerly|erstwhile|earlier)\b.*$", "", n, flags=re.I).strip(" -(")
    return n.title().replace("Hdfc", "HDFC").replace("Sbi", "SBI").replace("Elss", "ELSS").replace("Psu", "PSU").replace("Trustmf", "TRUSTMF").replace("ItI ", "ITI ") if n.isupper() else n
def years_back(d, y):
    try: return d.replace(year=d.year - y)
    except ValueError: return d.replace(year=d.year - y, month=3, day=1)
def report(a, b):
    """{date: {code: nav}} for every Regular Plan, Growth line between two dates (AMFI NAV history report)."""
    t = get("https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=%s&todt=%s" % (a.strftime("%d-%b-%Y"), b.strftime("%d-%b-%Y")), timeout=240).decode("utf8", "replace")
    L = t.splitlines(); h = [x.strip().lower() for x in L[0].split(";")]; c = {k: h.index(k) for k in ("scheme name", "plan", "option", "net asset value", "date")}; out = {}; ok = {}
    for ln in L[1:]:
        p = ln.split(";")
        if len(p) < len(h): continue
        k = p[0]
        if k not in ok:
            x = " ".join(p[c[y]] for y in ("scheme name", "plan", "option")).lower(); ok[k] = "direct" not in x and "regular" in x and "growth" in x
        if not ok[k]: continue
        try: n = float(p[c["net asset value"]].replace(",", "")); d = dt.datetime.strptime(p[c["date"]].strip(), "%d-%b-%Y").date()
        except ValueError: continue
        if n > 0: out.setdefault(d, {})[k] = n
    return out
def month(y, m, today):
    f = os.path.join(ROOT, "nav", "%d-%02d.json.gz" % (y, m)); a = dt.date(y, m, 1); b = (a + dt.timedelta(32)).replace(day=1) - dt.timedelta(1)
    if os.path.exists(f): return {dt.date.fromisoformat(d): v for d, v in json.load(gzip.open(f, "rt")).items()}
    r = report(a, min(b, today))
    if (today - b).days > 12:                                              # a finished month: keep it
        if len(r) < 15: raise RuntimeError("NAVs for %d-%02d look incomplete (%d days)" % (y, m, len(r)))
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "wb") as o, gzip.GzipFile(fileobj=o, mode="wb", mtime=0, filename="") as g: g.write(json.dumps({d.isoformat(): r[d] for d in sorted(r)}, separators=(",", ":")).encode())
    return r
def history(today):
    """All NAVs since 38 months ago, plus the days around 5 and 10 years ago."""
    ms = [divmod(today.year * 12 + today.month - 1 - i, 12) for i in range(39)]; H, A = {}, {}
    with cf.ThreadPoolExecutor(4) as ex:
        a = [ex.submit(month, y, m + 1, today) for y, m in ms]; z = [ex.submit(report, years_back(today, y) - dt.timedelta(22), years_back(today, y)) for y in (5, 10)]
        for x in a: H.update(x.result())
        for x in z: A.update(x.result())
    by, an = collections.defaultdict(dict), collections.defaultdict(dict)
    for src, dst in ((H, by), (A, an)):
        for d, v in src.items():
            for c, n in v.items(): dst[c][d] = n
    return by, an
def figures(f, h, anchors):
    """Returns and risk, with today's AMFI NAV added."""
    h = {d: n for d, n in h.items() if d <= f["date"]}
    h[f["date"]] = f["nav"]; ds = sorted(h); ns = [h[d] for d in ds]; d0, n0 = ds[-1], ns[-1]
    # face value changed (NAV moves 10 or 100 times in a day): bring the older NAVs to today's base
    adj = 1.0
    for i in range(len(ns) - 1, 0, -1):
        r = h[ds[i]] / h[ds[i - 1]]
        for z in (0.001, 0.01, 0.1, 10, 100, 1000):
            if abs(r / z - 1) < 0.03: adj *= z
        ns[i - 1] = h[ds[i - 1]] * adj
    if adj != 1: anchors = {d: n * adj for d, n in anchors.items()}
    # a one-day move no fund can make is a change of face value or a wrong entry: use only the NAVs after it
    start = max([i for i in range(1, len(ns)) if not 0.45 < ns[i] / ns[i - 1] < 1.8] or [0]); ds, ns = ds[start:], ns[start:]
    o = {"nav": n0, "nav_date": d0.isoformat(), "first": ds[0].isoformat(), "cut": start > 0}
    for y, k, top in ((5, "r5", 12), (10, "r10", 25)):
        t = years_back(d0, y); q = [d for d in anchors if 0 <= (t - d).days <= 10]; o[k] = None
        if q and not start:
            x = n0 / anchors[max(q)]
            if 0.15 < x < top: o[k] = round((x ** (1 / y) - 1) * 100, 2)     # outside this range the face value changed
    for y, k in ((1, "r1"), (3, "r3")):
        t = years_back(d0, y); i = bisect.bisect_right(ds, t) - 1; o[k] = None
        if i >= 0 and (t - ds[i]).days <= 10: x = n0 / ns[i]; o[k] = round(((x if y == 1 else x ** (1 / y)) - 1) * 100, 2)
    o.update(sd3=None, dd3=None, cg3=None); o["_m"] = None; t = years_back(d0, 3)
    if ds[0] <= t:
        me, peak, dd = {}, 0, 0
        for d, n in zip(ds, ns):
            me[(d.year, d.month)] = n
            if d >= t: peak = max(peak, n); dd = min(dd, n / peak - 1)
        m = list(me.values())
        if d0.day < 25: m.pop()                                            # unfinished month
        m = m[-37:]
        if len(m) == 37:
            r = [m[i] / m[i - 1] - 1 for i in range(1, 37)]
            o.update(sd3=round(st.stdev(r) * math.sqrt(12) * 100, 2), dd3=round(dd * 100, 1), cg3=round(((m[36] / m[0]) ** (1 / 3) - 1) * 100, 3)); o["_m"] = r
    return o
def main():
    J = lambda n: json.load(open(os.path.join(ROOT, n)))
    L = {str(x["code"]): x for x in J("fund-list.json")}; X = J("fund-extras.json")
    U, unknown = universe(set(L)); print(len(U), "open-ended active schemes, Regular Plan, Growth")
    if unknown: print("! headings not placed:", dict(unknown))
    if len(U) < 850: raise SystemExit("too few schemes in the AMFI file")
    try: prev = {str(f["code"]): f for c in J("funds-all.json")["categories"] for f in c["funds"]}
    except Exception: prev = {}
    if len(U) < 0.9 * len(prev): raise SystemExit("AMFI list shrank from %d to %d" % (len(prev), len(U)))
    today = dt.datetime.now(IST).date(); by, an = history(today)
    res, bad = {}, []
    for c, f in U.items():
        try: res[c] = figures(f, by.get(c, {}), an.get(c, {}))
        except Exception as e: bad.append(c); print("!", c, f["name"], repr(e)[:90])
    if len(bad) > 0.05 * len(U): raise SystemExit("%d schemes failed; the last good file stays" % len(bad))
    as_of = collections.Counter(f["date"] for f in U.values() if f["cat"] not in ("Liquid", "Overnight")).most_common(1)[0][0].isoformat()
    lq = [res[c]["r3"] for c in res if U[c]["cat"] == "Liquid" and res[c]["r3"] is not None]; rf = round(sum(lq) / len(lq), 2)
    mr = (1 + rf / 100) ** (1 / 12) - 1; cats = collections.defaultdict(list); KEEP = ("nav", "nav_date", "r1", "r3", "r5", "r10", "sd3", "dd3", "cg3", "sh3", "so3")
    for c, f in U.items():
        r = res.get(c) or {k: prev.get(c, {}).get(k) for k in KEEP}
        if c in res:
            r["sh3"] = r["so3"] = None
            if r["_m"] and r["sd3"] > 0.5:
                r["sh3"] = round((r["cg3"] - rf) / r["sd3"], 2)
            if r["_m"]:
                down = math.sqrt(sum(min(0, x - mr) ** 2 for x in r["_m"]) / 36) * math.sqrt(12) * 100
                if down > 0.5: r["so3"] = round((r["cg3"] - rf) / down, 2)
        if r.get("nav") is None: r["nav"], r["nav_date"] = f["nav"], f["date"].isoformat()
        x = X["funds"].get(c, {}); l = L.get(c, {})
        cats[f["cat"]].append({"code": f["code"], "name": tidy(l.get("name") or f["name"]), "amc": l.get("amc") or f["amc"], "aum": x.get("aum_cr"), "risk": x.get("riskometer"), **{k: r.get(k) for k in KEEP}})
    for v in cats.values(): v.sort(key=lambda f: (-(f["aum"] or 0), f["name"]))
    n = sum(map(len, cats.values()))
    d = {"scope": "Every open-ended active scheme, Regular Plan, Growth option. Index funds, ETFs and funds of funds are not included.", "built": dt.datetime.now(IST).isoformat(timespec="seconds"), "returns_as_of": as_of, "count": n, "rf3": rf,
         "source": "AMFI NAVs; fund size and riskometer from AMC monthly factsheets", "extras_as_of": X.get("as_of"), "categories": [{"name": k, "funds": cats[k]} for k in ORDER if cats.get(k)]}
    assert set(cats) <= set(ORDER), set(cats) - set(ORDER)
    p = os.path.join(ROOT, "funds-all.json"); json.dump(d, open(p + ".tmp", "w"), ensure_ascii=False, separators=(",", ":")); os.replace(p + ".tmp", p)
    print(n, "funds in", len(cats), "categories, returns as of", as_of, "| cash return", rf, "| failed", len(bad), "| cut", [U[c]["name"] for c in res if res[c]["cut"]])
if __name__ == "__main__": main()
