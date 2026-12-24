#!/usr/bin/env python3
"""AI Visibility Tracker (aiseo) - local AI-search visibility tracking for brands and agency clients.

Subcommands: init, prompts, ingest, analyze, report, actions.
Standard library only. All data stays under the data home folder.
"""
import argparse, csv, html, json, os, re, statistics, sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_HOME = os.environ.get("AI_SEO_HOME") or str(Path.home() / "ai-seo-data")
EVIDENCE_SCORE = {"gsc": 5, "sales": 5, "paa": 4, "keyword": 4, "reddit": 3, "quora": 3,
                  "x": 3, "forum": 3, "competitor": 2, "generated": 1}
ENGINES = ["chatgpt", "perplexity", "gemini", "claude", "google_ai_overview", "google_ai_mode"]
POS_WORDS = set("best top leading trusted recommended reliable excellent great popular strong expert experienced affordable proven reputable highly award".split())
NEG_WORDS = set("complaints complaint scam poor bad expensive overpriced slow negative issues lawsuit unreliable mixed avoid worst lacking limited outdated unresponsive".split())


# ---------- helpers ----------
def cdir(home, slug):
    d = Path(home) / slug
    if not (d / "client.json").exists():
        sys.exit(f"No client '{slug}' in {home}. Run: init {slug} ...")
    return d

def load_client(d):
    return json.loads((d / "client.json").read_text(encoding="utf-8"))

def domain_of(url):
    try:
        net = urlparse(url if "://" in url else "https://" + url).netloc.lower()
    except ValueError:
        return ""
    return net[4:] if net.startswith("www.") else net

def names_for(entity):
    return [n for n in [entity["name"], *entity.get("aliases", [])] if n]

def first_pos(text, names):
    low = text.lower()
    hits = []
    for n in names:
        m = re.search(r"(?<![a-z0-9])" + re.escape(n.lower()) + r"(?![a-z0-9])", low)
        if m:
            hits.append(m.start())
    return min(hits) if hits else None

def sentiment_near(text, names):
    low = text.lower()
    pos = neg = 0
    for n in names:
        for m in re.finditer(re.escape(n.lower()), low):
            win = re.findall(r"[a-z]+", low[max(0, m.start() - 160): m.end() + 220])
            pos += sum(w in POS_WORDS for w in win)
            neg += sum(w in NEG_WORDS for w in win)
    if pos == neg == 0:
        return "neutral"
    return "positive" if pos > neg * 1.5 else "negative" if neg > pos else "mixed"

def read_obs(d):
    rows = []
    for f in sorted((d / "runs").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows

def pct(a, b):
    return round(100.0 * a / b, 1) if b else 0.0


# ---------- init ----------
def cmd_init(a):
    d = Path(a.home) / a.slug
    for sub in ("runs", "raw", "reports"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    comps = []
    for part in filter(None, (a.competitors or "").split(";")):
        name, _, dom = part.partition("=")
        comps.append({"name": name.strip(), "domain": domain_of(dom.strip()) if dom else "", "aliases": []})
    client = {
        "slug": a.slug,
        "brand": {"name": a.brand, "domain": domain_of(a.domain), "aliases": [x.strip() for x in (a.aliases or "").split(",") if x.strip()]},
        "competitors": comps,
        "category": a.category or "",
        "markets": [m.strip().upper() for m in (a.markets or "").split(",") if m.strip()],
        "agency": a.agency or "",
        "created": date.today().isoformat(),
    }
    (d / "client.json").write_text(json.dumps(client, indent=2), encoding="utf-8")
    if not (d / "prompts.json").exists():
        (d / "prompts.json").write_text("[]", encoding="utf-8")
    print(f"Client ready: {d}")


# ---------- prompts ----------
def cmd_prompts(a):
    d = cdir(a.home, a.slug)
    pf = d / "prompts.json"
    prompts = json.loads(pf.read_text(encoding="utf-8"))
    if a.add:
        seen = {p["text"].strip().lower() for p in prompts}
        added = rejected = 0
        with open(a.add, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                text = (r.get("text") or "").strip()
                ev = (r.get("evidence") or "").strip().lower()
                if not text or text.lower() in seen:
                    continue
                if ev not in EVIDENCE_SCORE:
                    rejected += 1
                    print(f"  REJECTED (no/unknown evidence '{ev}'): {text}")
                    continue
                vol = int(re.sub(r"\D", "", r.get("volume") or "") or 0)
                score = EVIDENCE_SCORE[ev] + (1 if vol >= 100 else 0) + (1 if r.get("evidence_url") else 0)
                prompts.append({"text": text, "topic": r.get("topic") or "General", "intent": r.get("intent") or "",
                                "evidence": ev, "evidence_url": r.get("evidence_url") or "", "volume": vol,
                                "market": (r.get("market") or "").upper(), "realness": min(score, 7),
                                "added": date.today().isoformat()})
                seen.add(text.lower()); added += 1
        pf.write_text(json.dumps(prompts, indent=2), encoding="utf-8")
        print(f"Added {added}, rejected {rejected}. Total {len(prompts)}.")
    if a.list or not a.add:
        by_int = Counter(p["intent"] or "?" for p in prompts)
        by_ev = Counter(p["evidence"] for p in prompts)
        print(f"{len(prompts)} prompts | intent {dict(by_int)} | evidence {dict(by_ev)}")
        for p in sorted(prompts, key=lambda p: -p["realness"]):
            print(f"  [{p['realness']}/7 {p['evidence']:<9}] {p['topic'][:18]:<18} {p['text']}")


# ---------- ingest ----------
KEYMAP = {
    "engine": ["engine", "model", "platform", "source_engine"],
    "prompt": ["prompt", "prompt_text", "promptText", "query", "question"],
    "answer": ["answer", "answer_text", "answerText", "response", "text", "content"],
    "date": ["date", "collected_at", "collectedAt", "created_at", "createdAt", "timestamp", "run_date"],
    "cited_urls": ["cited_urls", "citations", "sources", "urls", "links"],
    "market": ["market", "location", "country"],
}

def pick(rec, key):
    for k in KEYMAP[key]:
        if k in rec and rec[k] not in (None, ""):
            return rec[k]
    return None

def flatten_records(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from flatten_records(x)
    elif isinstance(obj, dict):
        if pick(obj, "answer") is not None and pick(obj, "prompt") is not None:
            yield obj
        else:
            for v in obj.values():
                if isinstance(v, (list, dict)):
                    yield from flatten_records(v)

def norm_urls(v):
    out = []
    for item in v or []:
        u = item if isinstance(item, str) else (item.get("url") or item.get("link") or item.get("href") or "") if isinstance(item, dict) else ""
        if u:
            out.append(u)
    return out

def enrich(o, client):
    text = o["answer"]
    brand = client["brand"]
    ents = [("brand", brand["name"], names_for(brand))] + [("comp", c["name"], names_for(c)) for c in client["competitors"]]
    found = [(first_pos(text, ns), kind, name) for kind, name, ns in ents]
    found = sorted([f for f in found if f[0] is not None])
    order = [name for _, _, name in found]
    given = o.pop("_flags", {})
    if given.get("brand_mentioned") and brand["name"] not in order:
        order.insert(0, brand["name"])
    for cname in given.get("competitors_mentioned", []):
        if cname not in order:
            order.append(cname)
    o["brand_mentioned"] = brand["name"] in order
    o.setdefault("brand_position", order.index(brand["name"]) + 1 if o["brand_mentioned"] else None)
    o["competitors_mentioned"] = [n for n in order if n != brand["name"]]
    o["mention_order"] = order
    doms = [domain_of(u) for u in o["cited_urls"]]
    bd = brand["domain"]
    o["own_cited"] = bool(given.get("own_cited")) or (any(x == bd or x.endswith("." + bd) for x in doms) if bd else False)
    comp_doms = {c["domain"]: c["name"] for c in client["competitors"] if c["domain"]}
    o["competitor_cited"] = sorted({comp_doms[x] for x in doms if x in comp_doms})
    if o["brand_mentioned"]:
        o.setdefault("sentiment", sentiment_near(text, names_for(brand)))
    else:
        o["sentiment"] = None
    o.setdefault("claims", [])
    return o

def cmd_ingest(a):
    d = cdir(a.home, a.slug)
    client = load_client(d)
    src = Path(a.file)
    raw = src.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
        recs = list(flatten_records(data))
    except json.JSONDecodeError:
        recs = [json.loads(l) for l in raw.splitlines() if l.strip()]
    by_day = defaultdict(list)
    skipped = 0
    for r in recs:
        prompt, answer = pick(r, "prompt"), pick(r, "answer")
        flags = {k: r[k] for k in ("brand_mentioned", "own_cited", "competitors_mentioned") if k in r}
        if not prompt or (not answer and not flags):
            skipped += 1; continue
        answer = answer or ""
        dt = str(pick(r, "date") or a.date or date.today().isoformat())[:10]
        eng = str(pick(r, "engine") or a.engine or "unknown").lower().replace(" ", "_")
        o = {"date": dt, "engine": eng, "market": str(pick(r, "market") or a.market or "").upper(),
             "prompt": str(prompt).strip(), "answer": str(answer), "cited_urls": norm_urls(pick(r, "cited_urls")),
             "source": a.source}
        for k in ("brand_position", "sentiment", "claims"):
            if r.get(k) not in (None, "", []):
                o[k] = r[k]
        o["_flags"] = flags
        by_day[dt].append(enrich(o, client))
    total = 0
    for dt, rows in by_day.items():
        f = d / "runs" / f"{dt}.jsonl"
        existing = set()
        if f.exists():
            for l in f.read_text(encoding="utf-8").splitlines():
                if l.strip():
                    j = json.loads(l); existing.add((j["engine"], j["market"], j["prompt"].lower()))
        with open(f, "a", encoding="utf-8") as fh:
            for o in rows:
                key = (o["engine"], o["market"], o["prompt"].lower())
                if key in existing:
                    continue
                existing.add(key); fh.write(json.dumps(o, ensure_ascii=False) + "\n"); total += 1
    print(f"Ingested {total} observations over {len(by_day)} day(s); skipped {skipped} records without prompt/answer.")


# ---------- analyze ----------
def summarize(rows, client):
    n = len(rows)
    brand = client["brand"]["name"]
    s = {"answers": n, "prompts": len({r["prompt"].lower() for r in rows})}
    s["mention_rate"] = pct(sum(r["brand_mentioned"] for r in rows), n)
    s["own_citation_rate"] = pct(sum(r["own_cited"] for r in rows), n)
    texted = [r for r in rows if r.get("answer")]  # order of mention is only known when the answer text is stored
    poss = [r["brand_position"] for r in texted if r.get("brand_position")]
    s["avg_position"] = round(statistics.mean(poss), 2) if poss else None
    s["first_mention_rate"] = pct(sum(1 for r in texted if r.get("brand_position") == 1), len(texted)) if texted else None
    mentions = Counter()
    for r in rows:
        for nm in r["mention_order"]:
            mentions[nm] += 1
    tot = sum(mentions.values())
    s["share_of_voice"] = {nm: pct(mentions[nm], tot) for nm in [brand] + [c["name"] for c in client["competitors"]]}
    s["competitor_mention_rate"] = {c["name"]: pct(mentions[c["name"]], n) for c in client["competitors"]}
    sent = Counter(r["sentiment"] for r in rows if r["brand_mentioned"])
    s["sentiment"] = dict(sent)
    by_eng = defaultdict(list)
    for r in rows:
        by_eng[r["engine"]].append(r)
    s["engines"] = {e: {"answers": len(v), "mention_rate": pct(sum(x["brand_mentioned"] for x in v), len(v)),
                        "own_citation_rate": pct(sum(x["own_cited"] for x in v), len(v))} for e, v in sorted(by_eng.items())}
    bd = client["brand"]["domain"]
    comp_doms = {c["domain"] for c in client["competitors"] if c["domain"]}
    dom = Counter(); dom_comp_only = Counter()
    for r in rows:
        ds = {domain_of(u) for u in r["cited_urls"]}
        for x in ds:
            dom[x] += 1
            if not r["brand_mentioned"]:
                dom_comp_only[x] += 1
    def kind(x):
        return "own" if bd and (x == bd or x.endswith("." + bd)) else "competitor" if x in comp_doms else "third-party"
    s["top_domains"] = [{"domain": x, "answers": c, "type": kind(x)} for x, c in dom.most_common(25)]
    s["gap_domains"] = [{"domain": x, "answers": c} for x, c in dom_comp_only.most_common(25)
                        if kind(x) == "third-party"]
    url_c = Counter(u for r in rows for u in set(r["cited_urls"]))
    s["top_urls"] = [{"url": u, "answers": c, "type": kind(domain_of(u))} for u, c in url_c.most_common(25)]
    pr = defaultdict(lambda: {"answers": 0, "brand": 0, "comps": Counter(), "doms": Counter()})
    for r in rows:
        p = pr[r["prompt"]]
        p["answers"] += 1; p["brand"] += r["brand_mentioned"]
        for c in r["competitors_mentioned"]:
            p["comps"][c] += 1
        for x in {domain_of(u) for u in r["cited_urls"]}:
            if kind(x) != "own":
                p["doms"][x] += 1
    s["prompt_table"] = sorted([{"prompt": k, "answers": v["answers"], "brand_rate": pct(v["brand"], v["answers"]),
                                 "competitors": dict(v["comps"]), "top_sources": [d for d, _ in v["doms"].most_common(4)]}
                                for k, v in pr.items()], key=lambda x: x["brand_rate"])
    claims = Counter(c.strip() for r in rows for c in r.get("claims", []) if c.strip())
    s["claims"] = dict(claims.most_common(40))
    return s

def cmd_analyze(a, quiet=False):
    d = cdir(a.home, a.slug)
    client = load_client(d)
    obs = read_obs(d)
    if not obs:
        sys.exit("No observations yet. Ingest some first.")
    days = sorted({o["date"] for o in obs})
    by_day = defaultdict(list)
    for o in obs:
        by_day[o["date"]].append(o)
    latest = days[-1]
    cur = summarize(by_day[latest], client)
    prev_day = days[-2] if len(days) > 1 else None
    week_target = (datetime.fromisoformat(latest) - timedelta(days=7)).date().isoformat()
    week_day = max([x for x in days if x <= week_target], default=None)
    out = {"client": client["brand"]["name"], "latest": latest, "days": days, "current": cur, "variance": {}}

    def delta(other_day, label):
        o = summarize(by_day[other_day], client)
        v = {"vs_date": other_day,
             "mention_rate": round(cur["mention_rate"] - o["mention_rate"], 1),
             "own_citation_rate": round(cur["own_citation_rate"] - o["own_citation_rate"], 1),
             "share_of_voice": {k: round(cur["share_of_voice"].get(k, 0) - o["share_of_voice"].get(k, 0), 1) for k in cur["share_of_voice"]},
             "engines": {e: round(cur["engines"][e]["mention_rate"] - o["engines"].get(e, {}).get("mention_rate", 0), 1) for e in cur["engines"]}}
        cp = {p["prompt"]: p["brand_rate"] for p in cur["prompt_table"]}
        op = {p["prompt"]: p["brand_rate"] for p in o["prompt_table"]}
        v["prompts_gained"] = [p for p in cp if cp[p] > 0 and op.get(p, 0) == 0 and p in op]
        v["prompts_lost"] = [p for p in cp if cp[p] == 0 and op.get(p, 0) > 0]
        cd = {x["domain"] for x in cur["top_domains"]}; od = {x["domain"] for x in o["top_domains"]}
        v["new_domains"] = sorted(cd - od); v["dropped_domains"] = sorted(od - cd)
        v["new_claims"] = sorted(set(cur["claims"]) - set(o["claims"]))
        v["vanished_claims"] = sorted(set(o["claims"]) - set(cur["claims"]))
        out["variance"][label] = v
    if prev_day:
        delta(prev_day, "previous_run")
    if week_day and week_day != prev_day:
        delta(week_day, "week_ago")
    # volatility: stdev of daily mention rate per engine over last 14 runs
    vol = {}
    for e in ENGINES + sorted({o["engine"] for o in obs} - set(ENGINES)):
        series = []
        for dd in days[-14:]:
            rows = [o for o in by_day[dd] if o["engine"] == e]
            if rows:
                series.append(pct(sum(r["brand_mentioned"] for r in rows), len(rows)))
        if len(series) >= 2:
            vol[e] = {"runs": len(series), "mean": round(statistics.mean(series), 1), "stdev": round(statistics.pstdev(series), 1), "series": series}
    out["volatility"] = vol
    out["trend_days"] = [{"date": dd, "mention_rate": pct(sum(o["brand_mentioned"] for o in by_day[dd]), len(by_day[dd])),
                          "own_citation_rate": pct(sum(o["own_cited"] for o in by_day[dd]), len(by_day[dd]))} for dd in days[-30:]]
    (d / "analysis.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    if not quiet:
        c = cur
        print(f"{client['brand']['name']} | run {latest} | {c['answers']} answers, {c['prompts']} prompts, {len(days)} run day(s)")
        print(f"Mention rate {c['mention_rate']}% | own-site cited {c['own_citation_rate']}% | avg position {c['avg_position']} | first mention {c['first_mention_rate']}%")
        print("Share of voice:", ", ".join(f"{k} {v}%" for k, v in c["share_of_voice"].items()))
        print("Engines:", ", ".join(f"{e} {v['mention_rate']}%" for e, v in c["engines"].items()))
        print("Sentiment:", c["sentiment"])
        print("Top cited domains:", ", ".join(f"{x['domain']}({x['answers']},{x['type'][0]})" for x in c["top_domains"][:10]))
        for lbl, v in out["variance"].items():
            print(f"vs {v['vs_date']} ({lbl}): mention {v['mention_rate']:+} pts, own cite {v['own_citation_rate']:+} pts, "
                  f"gained {len(v['prompts_gained'])}, lost {len(v['prompts_lost'])}, new domains {len(v['new_domains'])}, new claims {len(v['new_claims'])}")
        for e, v in vol.items():
            print(f"Volatility {e}: mean {v['mean']}% stdev {v['stdev']} over {v['runs']} runs")
        print(f"Saved {d / 'analysis.json'}")
    return out


# ---------- actions ----------
def build_actions(an, client):
    c = an["current"]
    items = []
    if c["claims"]:
        lst = "; ".join(f"\"{cl}\"" for cl in list(c["claims"])[:12])
        items.append(("P1", f"Check each statement AI makes about the brand against the truth and mark correct / wrong / outdated: {lst}. Wrong ones: fix the source page AI cited and state the correct fact plainly on the brand's own site."))
    neg = c["sentiment"].get("negative", 0) + c["sentiment"].get("mixed", 0)
    if neg:
        items.append(("P1", f"{neg} answers describe the brand negatively/mixed - read them, find the source pages (reviews, Reddit, articles) and respond/correct; add fresh reviews and proof pages."))
    for p in [p for p in c["prompt_table"] if p["brand_rate"] == 0][:12]:
        who = ", ".join(p["competitors"]) or "other providers"
        src = ", ".join(p["top_sources"]) or "n/a"
        items.append(("P2", f"Not named for \"{p['prompt']}\" (AI names {who}; it trusts {src}). Build or sharpen one answer-first page for this question (direct answer in 2 sentences, proof, pricing, locations, FAQ + schema) and get onto the sources AI trusts here."))
    for g in c["gap_domains"][:10]:
        items.append(("P2", f"Get the brand onto {g['domain']} - cited in {g['answers']} answers that do not name the brand (profile, listing, review, listicle inclusion, thread answer, PR)."))
    for u in [u for u in c["top_urls"] if u["type"] == "own"][:5]:
        items.append(("P3", f"Protect cited own page {u['url']} ({u['answers']} answers): refresh date/facts, add internal links to service pages."))
    if c["own_citation_rate"] < 10:
        items.append(("P3", "Own site is rarely cited: check robots.txt allows GPTBot, OAI-SearchBot, PerplexityBot, ClaudeBot, Google-Extended; add llms.txt; make service pages state who/what/where/price in plain text; submit to IndexNow."))
    for e, v in c["engines"].items():
        if v["mention_rate"] < c["mention_rate"] - 20:
            items.append(("P3", f"Weak on {e} ({v['mention_rate']}% vs {c['mention_rate']}% overall): check which sources {e} cites and target those."))
    return items

def cmd_actions(a):
    d = cdir(a.home, a.slug)
    client = load_client(d)
    an = cmd_analyze(a, quiet=True)
    items = build_actions(an, client)
    lines = [f"# AI visibility backlog - {client['brand']['name']} ({an['latest']})", "",
             "Status: [ ] todo, [x] done (add date + URL when done, so the next run can show cause and effect).", ""]
    for pr in ("P1", "P2", "P3"):
        group = [t for p, t in items if p == pr]
        if group:
            lines.append(f"## {pr} - " + {"P1": "Accuracy and reputation", "P2": "Get cited where buyers ask", "P3": "Protect and technical"}[pr])
            lines += [f"- [ ] {t}" for t in group] + [""]
    (d / "backlog.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"Saved {d / 'backlog.md'}")


# ---------- report ----------
def cmd_report(a):
    d = cdir(a.home, a.slug)
    client = load_client(d)
    an = cmd_analyze(a, quiet=True)
    c = an["current"]
    agency = a.agency or client.get("agency") or "Your Agency"
    color = a.color
    e = html.escape
    pv = an["variance"].get("previous_run") or an["variance"].get("week_ago")
    def dl(v):
        if v is None: return ""
        cls = "up" if v > 0 else "down" if v < 0 else "flat"
        return f'<span class="d {cls}">{v:+.1f} pts</span>'
    kpis = [("AI mention rate", f"{c['mention_rate']}%", pv and pv["mention_rate"]),
            ("Website cited by AI", f"{c['own_citation_rate']}%", pv and pv["own_citation_rate"]),
            ("Named first", f"{c['first_mention_rate']}%" if c["first_mention_rate"] is not None else "-", None),
            ("Avg. position when named", str(c["avg_position"] or "-"), None)]
    kpi_html = "".join(f'<div class="kpi"><div class="v">{e(v)}</div><div class="l">{e(l)}</div>{dl(dv)}</div>' for l, v, dv in kpis)
    eng_rows = "".join(f"<tr><td>{e(k.replace('_',' ').title())}</td><td>{v['answers']}</td><td>{bar(v['mention_rate'], color)}</td><td>{v['own_citation_rate']}%</td></tr>" for k, v in c["engines"].items())
    sov_rows = "".join(f"<tr><td>{'<b>' if k == client['brand']['name'] else ''}{e(k)}</td><td>{bar(v, color if k == client['brand']['name'] else '#94a3b8')}</td></tr>" for k, v in sorted(c["share_of_voice"].items(), key=lambda x: -x[1]))
    trend = an["trend_days"]
    spark = sparkline([t["mention_rate"] for t in trend], color) if len(trend) > 1 else "<p class='muted'>Trend appears after the second run.</p>"
    claims = "".join(f"<li>{e(k)} <span class='muted'>({v} answers)</span></li>" for k, v in list(c["claims"].items())[:12]) or "<li class='muted'>Claims are logged from the next review.</li>"
    dom_rows = "".join(f"<tr><td>{e(x['domain'])}</td><td>{x['type']}</td><td>{x['answers']}</td></tr>" for x in c["top_domains"][:12])
    changes = ""
    if pv:
        bits = []
        if pv["prompts_gained"]: bits.append(f"<li>Now named for: {e('; '.join(pv['prompts_gained'][:5]))}</li>")
        if pv["prompts_lost"]: bits.append(f"<li>No longer named for: {e('; '.join(pv['prompts_lost'][:5]))}</li>")
        if pv["new_domains"]: bits.append(f"<li>New sources AI started citing: {e(', '.join(pv['new_domains'][:8]))}</li>")
        if pv["new_claims"]: bits.append(f"<li>New statements about the brand: {e('; '.join(pv['new_claims'][:5]))}</li>")
        changes = f"<h2>What changed since {e(pv['vs_date'])}</h2><ul>{''.join(bits) or '<li>No material change.</li>'}</ul>"
    gaps = "".join(f"<tr><td>{e(p['prompt'])}</td><td>{e(', '.join(p['competitors']) or ', '.join(p['top_sources']))}</td></tr>" for p in c["prompt_table"] if p["brand_rate"] == 0)
    plan = "".join(f"<li><b>{p}</b> {e(t)}</li>" for p, t in build_actions(an, client)[:10])
    logo = f'<img src="{e(a.logo)}" alt="{e(agency)}" class="logo">' if a.logo else f'<div class="brandname">{e(agency)}</div>'
    cta = f'<div class="cta">{e(a.cta)}</div>' if a.cta else ""
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(client['brand']['name'])} - AI Search Visibility - {e(an['latest'])}</title>
<style>
body{{font-family:Inter,Segoe UI,Arial,sans-serif;color:#0f172a;max-width:980px;margin:0 auto;padding:32px 24px;background:#fff;line-height:1.5}}
header{{display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid {color};padding-bottom:14px}}
.logo{{max-height:44px}} .brandname{{font-weight:800;font-size:22px;color:{color}}}
h1{{font-size:26px;margin:22px 0 4px}} h2{{font-size:18px;margin-top:34px;border-left:4px solid {color};padding-left:10px}}
.muted{{color:#64748b;font-size:13px}} .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:18px}}
.kpi{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:14px}} .kpi .v{{font-size:28px;font-weight:800;color:{color}}}
.kpi .l{{font-size:13px;color:#475569}} .d{{font-size:12px;font-weight:700}} .up{{color:#16a34a}} .down{{color:#dc2626}} .flat{{color:#64748b}}
table{{width:100%;border-collapse:collapse;font-size:14px}} td,th{{padding:7px 8px;border-bottom:1px solid #e2e8f0;text-align:left}} th{{background:#f1f5f9}}
.bar{{display:flex;align-items:center;gap:8px}} .bar i{{display:block;height:10px;border-radius:5px}}
.cta{{margin-top:30px;padding:16px;background:{color};color:#fff;font-weight:700;border-radius:10px;text-align:center}}
footer{{margin-top:36px;font-size:12px;color:#94a3b8}} @media(max-width:700px){{.kpis{{grid-template-columns:repeat(2,1fr)}}}}
</style></head><body>
<header>{logo}<div class="muted">AI Search Visibility Report<br>{e(an['latest'])}</div></header>
<h1>{e(client['brand']['name'])}: what AI assistants say when buyers ask</h1>
<p class="muted">{c['prompts']} buyer questions · {c['answers']} AI answers · engines: {e(', '.join(x.replace('_',' ') for x in c['engines']))}{' · markets: ' + e(', '.join(client['markets'])) if client['markets'] else ''}</p>
<div class="kpis">{kpi_html}</div>
<h2>Trend: how often AI names the brand</h2>{spark}
<h2>By AI engine</h2><table><tr><th>Engine</th><th>Answers</th><th>Brand named</th><th>Website cited</th></tr>{eng_rows}</table>
<h2>Share of voice vs competitors</h2><table>{sov_rows}</table>
<h2>What AI says about the brand</h2><p class="muted">Tone of answers that name the brand: {e(', '.join(f'{k} {v}' for k, v in c['sentiment'].items()) or 'not named yet')}</p><ul>{claims}</ul>
{changes}
<h2>Sources AI relies on</h2><table><tr><th>Domain</th><th>Type</th><th>Answers citing it</th></tr>{dom_rows}</table>
<h2>Buyer questions where the brand is not named</h2><table><tr><th>Buyer question</th><th>AI names / relies on</th></tr>{gaps or '<tr><td colspan=2>None this run.</td></tr>'}</table>
<h2>Next 30 days: fix plan</h2><ol>{plan}</ol>
{cta}
<footer>Prepared by {e(agency)}. AI answers vary between runs; figures are rates across all answers collected on the report date.</footer>
</body></html>"""
    out = d / "reports" / f"{an['latest']}-ai-visibility.html"
    out.write_text(doc, encoding="utf-8")
    print(f"Report: {out}")

def bar(v, color):
    return f'<div class="bar"><i style="width:{max(v,0.5)*2:.0f}px;background:{color}"></i>{v}%</div>'

def sparkline(vals, color):
    w, h = 900, 120
    mx = max(max(vals), 1)
    step = w / (len(vals) - 1)
    pts = " ".join(f"{i*step:.1f},{h - (v/mx)*(h-16) - 8:.1f}" for i, v in enumerate(vals))
    return f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}"><polyline fill="none" stroke="{color}" stroke-width="3" points="{pts}"/></svg><p class="muted">Last {len(vals)} runs: {vals[0]}% → {vals[-1]}%</p>'


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--home", default=DEFAULT_HOME)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("init"); p.add_argument("slug"); p.add_argument("--brand", required=True); p.add_argument("--domain", required=True)
    p.add_argument("--aliases"); p.add_argument("--competitors", help='"Name=domain.com;Name2=d2.com"'); p.add_argument("--category")
    p.add_argument("--markets"); p.add_argument("--agency", default="", help="white-label agency name for reports"); p.set_defaults(fn=cmd_init)
    p = sp.add_parser("prompts"); p.add_argument("slug"); p.add_argument("--add", help="CSV: text,topic,intent,evidence,evidence_url,volume,market")
    p.add_argument("--list", action="store_true"); p.set_defaults(fn=cmd_prompts)
    p = sp.add_parser("ingest"); p.add_argument("slug"); p.add_argument("file"); p.add_argument("--source", default="openseo")
    p.add_argument("--engine"); p.add_argument("--market"); p.add_argument("--date"); p.set_defaults(fn=cmd_ingest)
    p = sp.add_parser("analyze"); p.add_argument("slug"); p.set_defaults(fn=cmd_analyze)
    p = sp.add_parser("actions"); p.add_argument("slug"); p.set_defaults(fn=cmd_actions)
    p = sp.add_parser("report"); p.add_argument("slug"); p.add_argument("--agency"); p.add_argument("--logo"); p.add_argument("--color", default="#0F766E")
    p.add_argument("--cta", default="", help="optional closing line, e.g. contact details, shown in a colored box")
    p.set_defaults(fn=cmd_report)
    a = ap.parse_args()
    a.fn(a)

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
