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
Engines without a key are skipped. Model names are set in config.json.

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


def post(url, headers, body, timeout=90):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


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


def run_real(cfg):
    answers = []
    for engine, (fn, env) in ENGINES.items():
        if engine not in cfg["engines"]:
            continue
        key = os.environ.get(env)
        model = cfg["models"].get(engine)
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
            answers.append({"query": q, "engine": engine,
                            "mentioned": brands_named(text, cfg["brands"]),
                            "citations": cites, "answer": text})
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
    args = ap.parse_args()

    cfg = json.load(open(args.config))
    os.makedirs(args.out, exist_ok=True)
    answers = run_mock(cfg, args.seed) if args.mock else run_real(cfg)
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

    result = {
        "niche": cfg["niche"], "client": cfg["client"],
        "brands": [b["name"] for b in cfg["brands"]],
        "engines": cfg["engines"], "queries": cfg["queries"],
        "run_date": today, "sample": bool(args.mock),
        "answers": answers, "history": history[-12:],
        "fixes": cfg.get("fixes", []),
    }
    path = os.path.join(args.out, "results.json")
    json.dump(result, open(path, "w"), indent=2, ensure_ascii=False)
    print(f"{len(answers)} answers, {cfg['client']} share of voice "
          f"{share(answers, cfg['client']):.0%}. Wrote {path}")


if __name__ == "__main__":
    main()
