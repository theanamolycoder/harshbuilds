#!/usr/bin/env python3
"""
AI search visibility tracker.

Asks ChatGPT, Gemini, Perplexity and Claude the same buyer questions
("best cosmetic dentist in Leeds"), records which brands each answer names
and which pages it cites, and writes results.json. Open results.json in the
report page (ai-visibility/index.html, "Load results.json") to get a
white-label report.

Usage
  python3 tracker.py config.json --out out/            # real run, needs API keys
  python3 tracker.py config.json --out out/ --mock     # sample data, no keys

API keys are read from environment variables:
  OPENAI_API_KEY, GEMINI_API_KEY, PERPLEXITY_API_KEY, ANTHROPIC_API_KEY
or, with "provider": "openrouter" in the config, one OPENROUTER_API_KEY for all
four (model ids under "openrouter_models"; see --list-models).
Engines without a key or model are skipped.

Honest limits: API answers can differ from what people see in the consumer
apps (which add web search, location and personalisation), and answers change
from week to week. Report results as a trend over several weeks, never as a
ranking guarantee.
"""
import argparse
import datetime as dt
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request

URL_RE = re.compile(r"https?://[^\s)\]>\"']+")


def _ctx():
    """SSL context that also works on python.org Mac builds (which lack root certificates)."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def get_json(url, timeout=60):
    try:
        with urllib.request.urlopen(url, timeout=timeout, context=_ctx()) as r:
            return json.load(r)
    except urllib.error.URLError as e:
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            sys.exit("Python can't verify HTTPS certificates. Run: pip3 install certifi   then try again.")
        raise


def post(url, headers, body, timeout=90):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
            return json.load(r)
    except urllib.error.URLError as e:
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            sys.exit("Python can't verify HTTPS certificates. Run: pip3 install certifi   then try again.")
        raise


# Each function returns (answer_text, list_of_cited_urls).
def ask_chatgpt(q, model, key):
    r = post("https://api.openai.com/v1/chat/completions",
             {"Authorization": f"Bearer {key}"},
             {"model": model, "messages": [{"role": "user", "content": q}]})
    return r["choices"][0]["message"]["content"], []


def ask_gemini(q, model, key):
    r = post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
             {"x-goog-api-key": key},
             {"contents": [{"parts": [{"text": q}]}]})
    parts = r["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts), []


def ask_perplexity(q, model, key):
    r = post("https://api.perplexity.ai/chat/completions",
             {"Authorization": f"Bearer {key}"},
             {"model": model, "messages": [{"role": "user", "content": q}]})
    return r["choices"][0]["message"]["content"], list(r.get("citations") or [])


def ask_claude(q, model, key):
    r = post("https://api.anthropic.com/v1/messages",
             {"x-api-key": key, "anthropic-version": "2023-06-01"},
             {"model": model, "max_tokens": 1200,
              "messages": [{"role": "user", "content": q}]})
    return "".join(b.get("text", "") for b in r["content"] if b.get("type") == "text"), []


SPENT = {"usd": 0.0}
PREFER = {  # cheapest sensible model per engine, first match wins
    "ChatGPT": ["openai/gpt-5-mini", "openai/gpt-4.1-mini", "openai/gpt-4o-mini", "mini"],
    "Gemini": ["google/gemini-2.5-flash", "google/gemini-2.0-flash", "flash"],
    "Perplexity": ["perplexity/sonar"],
    "Claude": ["anthropic/claude-haiku", "anthropic/claude-3.5-haiku", "haiku"],
}
PROVIDER = {"ChatGPT": "openai/", "Gemini": "google/", "Perplexity": "perplexity/", "Claude": "anthropic/"}


class BudgetExceeded(Exception):
    pass


def or_call(key, body, cap):
    if cap is not None and SPENT["usd"] >= cap:
        raise BudgetExceeded(f"spend cap ${cap:.2f} reached")
    body = {**body, "usage": {"include": True}}
    r = post("https://openrouter.ai/api/v1/chat/completions",
             {"Authorization": f"Bearer {key}", "X-Title": "AI visibility tracker"}, body)
    SPENT["usd"] += float((r.get("usage") or {}).get("cost") or 0)
    return r


def resolve_models(cfg):
    """Fill openrouter_models from the live model list, keeping any set explicitly."""
    want = dict(cfg.get("openrouter_models") or {})
    if all(want.get(e) and "SET-" not in want[e] for e in cfg["engines"]):
        return want
    ids = [m["id"] for m in get_json("https://openrouter.ai/api/v1/models")["data"] if ":" not in m["id"]]
    for e in cfg["engines"]:
        if want.get(e) and "SET-" not in want[e]:
            continue
        bad = ("image", "audio", "tts", "vision", "search", "pro", "preview", "thinking", "deep", "reason", "online")
        pool = [i for i in ids if i.startswith(PROVIDER[e]) and not any(b in i.split("/")[1] for b in bad)]
        pick = next((i for pat in PREFER[e] if "/" in pat for i in pool if i == pat), None)  # exact id first
        pick = pick or next((i for pat in PREFER[e] for i in pool
                             if i.startswith(pat) or ("/" not in pat and pat in i.split("/")[1])), None)
        want[e] = pick
        print(f"{e}: using {pick}", file=sys.stderr)
    if not any(want.get(e) for e in cfg["engines"]):
        sys.exit("Could not find any matching OpenRouter models. Run with --list-models and set "
                 "openrouter_models in the config.")
    return want


def extract_names(text, key, model, cap):
    """Ask a cheap model to list the businesses named in an answer."""
    if not text.strip():
        return []
    r = or_call(key, {"model": model, "temperature": 0, "messages": [{"role": "user", "content":
        "List every business, agency, clinic or company that the text below names or recommends. "
        "Reply with only a JSON array of their names, exactly as written, no other text.\n\nTEXT:\n" + text[:6000]}]}, cap)
    out = r["choices"][0]["message"].get("content") or "[]"
    m = re.search(r"\[.*\]", out, re.S)
    try:
        names = json.loads(m.group(0)) if m else []
    except ValueError:
        return []
    return [n.strip() for n in names if isinstance(n, str) and 1 < len(n.strip()) < 80]


def ask_openrouter(q, model, key, web=False, cap=None):
    """Any engine through OpenRouter (one key for all). model like 'perplexity/...'."""
    body = {"model": model + (":online" if web and not model.endswith(":online") else ""),
            "messages": [{"role": "user", "content": q}]}
    r = or_call(key, body, cap)
    msg = r["choices"][0]["message"]
    cites = list(r.get("citations") or [])
    for a in msg.get("annotations") or []:
        u = (a.get("url_citation") or {}).get("url")
        if u:
            cites.append(u)
    return msg.get("content") or "", cites


def list_openrouter_models(words):
    data = get_json("https://openrouter.ai/api/v1/models")["data"]
    for m in sorted(data, key=lambda m: m["id"]):
        if any(m["id"].startswith(w + "/") for w in words):
            print(m["id"])


ENGINES = {
    "ChatGPT": (ask_chatgpt, "OPENAI_API_KEY"),
    "Gemini": (ask_gemini, "GEMINI_API_KEY"),
    "Perplexity": (ask_perplexity, "PERPLEXITY_API_KEY"),
    "Claude": (ask_claude, "ANTHROPIC_API_KEY"),
}


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def brands_named(text, brands):
    """Return the brand names whose name or any alias appears in text."""
    t = " " + norm(text) + " "
    found = []
    for b in brands:
        for alias in [b["name"], *b.get("aliases", [])]:
            if " " + norm(alias) + " " in t:
                found.append(b["name"])
                break
    return found


def canon(names, cfg):
    """Map extracted names onto the client and listed brands; keep the rest as found."""
    out = []
    for n in names:
        hit = brands_named(n, cfg["brands"]) if cfg.get("brands") else []
        name = hit[0] if hit else n
        if norm(name) not in {norm(o) for o in out}:
            out.append(name)
    return out


def run_real(cfg, cap=None):
    answers = []
    via_or = cfg.get("provider") == "openrouter"
    or_models = {}
    if via_or:
        if not os.environ.get("OPENROUTER_API_KEY"):
            sys.exit("Set OPENROUTER_API_KEY first.")
        or_models = resolve_models(cfg)
        extractor = cfg.get("extract_model") or or_models.get("Gemini") or next(v for v in or_models.values() if v)
    for engine, (fn, env) in ENGINES.items():
        if engine not in cfg["engines"]:
            continue
        if via_or:
            env = "OPENROUTER_API_KEY"
            web = cfg.get("web_search", False)
            fn = lambda q, m, k, _w=web: ask_openrouter(q, m, k, _w, cap)
        key = os.environ.get(env)
        model = (or_models if via_or else cfg["models"]).get(engine)
        if not key or not model:
            print(f"skip {engine}: set {env} and models.{engine} in the config", file=sys.stderr)
            continue
        for q in cfg["queries"]:
            for attempt in range(3):
                try:
                    text, cites = fn(q, model, key)
                    break
                except urllib.error.HTTPError as e:
                    print(f"{engine} {e.code} on '{q}', retry {attempt + 1}", file=sys.stderr)
                    time.sleep(5 * (attempt + 1))
            else:
                continue
            cites = list(dict.fromkeys(cites + URL_RE.findall(text)))
            named = brands_named(text, cfg["brands"])
            if via_or and cfg.get("auto_brands"):
                named = canon(named + extract_names(text, key, extractor, cap), cfg)
            answers.append({"query": q, "engine": engine, "model": model,
                            "mentioned": named, "citations": cites, "answer": text})
            print(f"  {engine:<10} {q[:50]:<50} {len(named)} named, ${SPENT['usd']:.4f} so far", file=sys.stderr)
            time.sleep(cfg.get("pause_seconds", 1))
    return answers


def run_mock(cfg, seed):
    """Plausible sample data for demos. Not real AI answers."""
    rnd = random.Random(seed)
    names = [b["name"] for b in cfg["brands"]]
    weight = {n: w for n, w in zip(names, cfg.get("mock_weights", [1] * len(names)))}
    sources = cfg.get("mock_sources", [])
    answers = []
    for engine in cfg["engines"]:
        for q in cfg["queries"]:
            k = rnd.randint(2, 4)
            pool = names[:]
            picked = []
            while pool and len(picked) < k:
                n = rnd.choices(pool, [weight[p] for p in pool])[0]
                picked.append(n)
                pool.remove(n)
            cites = rnd.sample(sources, k=min(len(sources), rnd.randint(0, 3))) if sources else []
            answers.append({"query": q, "engine": engine, "mentioned": picked,
                            "citations": cites, "answer": ""})
    return answers


def share(answers, brand):
    total = sum(len(a["mentioned"]) for a in answers)
    return round(sum(brand in a["mentioned"] for a in answers) / total, 4) if total else 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--out", default="out")
    ap.add_argument("--mock", action="store_true", help="write sample data, no API calls")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-cost", type=float, default=0.50,
                    help="stop before spending more than this many US dollars on this run (OpenRouter)")
    ap.add_argument("--list-models", action="store_true",
                    help="print current OpenRouter model ids for the four engines and exit")
    args = ap.parse_args()
    if args.list_models:
        list_openrouter_models(["openai", "google", "perplexity", "anthropic"])
        return

    cfg = json.load(open(args.config))
    os.makedirs(args.out, exist_ok=True)
    try:
        answers = run_mock(cfg, args.seed) if args.mock else run_real(cfg, args.max_cost)
    except BudgetExceeded as e:
        sys.exit(f"Stopped: {e}. Nothing written. Raise --max-cost to continue.")
    today = dt.date.today().isoformat()

    hist_path = os.path.join(args.out, "history.json")
    history = json.load(open(hist_path)) if os.path.exists(hist_path) else []
    if args.mock and not history:
        rnd = random.Random(args.seed + 1)
        s = 0.06
        for w in range(7, 0, -1):
            s = max(0.02, s + rnd.uniform(-0.01, 0.025))
            history.append({"date": (dt.date.today() - dt.timedelta(weeks=w)).isoformat(),
                            "share": round(s, 4)})
    history = [h for h in history if h["date"] != today]
    history.append({"date": today, "share": share(answers, cfg["client"])})
    json.dump(history, open(hist_path, "w"), indent=2)

    seen = [b["name"] for b in cfg.get("brands", [])]
    for a in answers:
        for n in a["mentioned"]:
            if n not in seen:
                seen.append(n)
    if cfg["client"] not in seen:
        seen.insert(0, cfg["client"])
    result = {
        "niche": cfg["niche"], "client": cfg["client"],
        "brands": seen,
        "engines": cfg["engines"], "queries": cfg["queries"],
        "run_date": today, "sample": bool(args.mock),
        "answers": answers, "history": history[-12:],
        "fixes": cfg.get("fixes", []),
    }
    path = os.path.join(args.out, "results.json")
    json.dump(result, open(path, "w"), indent=2, ensure_ascii=False)
    result["cost_usd"] = round(SPENT["usd"], 4)
    json.dump(result, open(path, "w"), indent=2, ensure_ascii=False)
    print(f"{len(answers)} answers, {cfg['client']} named in "
          f"{sum(cfg['client'] in a['mentioned'] for a in answers)}, share of voice "
          f"{share(answers, cfg['client']):.0%}, cost ${SPENT['usd']:.4f}. Wrote {path}")


if __name__ == "__main__":
    main()
