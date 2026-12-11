#!/usr/bin/env python3
"""Clean a run's results.json and write data-based fixes.
Removes platforms, directories and publications that the name extractor picked up
(they aren't competitors), then writes three fixes from the actual answers and citations.
  python3 finalize.py runs/circus-ppc/results.json"""
import json, collections, re, sys
STOP = re.compile(r"^(clutch(\.co)?|linkedin|google( maps| ads( scripts)?| partners?( directory)?| premier partner| reviews| business profile)?|upwork|peopleperhour|fiverr|freelancer(\.com)?|malt|yell|thomson local|freeindex|agency spotter|designrush|upcity|trustpilot|sortlist|the manifest|semrush|bark|checkatrade|rated people|mybuilder|trustatrader|klaviyo|shopify|meta|facebook|instagram|tiktok|align technology|invisalign.*|bda|british dental association|brightonseo|ppc hero|search engine (journal|land)|chatgpt|openai|hubspot|wordpress|amazon|etsy|reddit|youtube|microsoft( ads)?|bing|microsoft advertising|ga4|google analytics( 4)?|sa360|search ads 360|looker studio|taste of the west|meta business partners?|premier partner|searchleeds|searchnorwich|goodfirms|yunojuno|ppc conferences?|conferences?)$|chamber|council|growth hub|directory|association|federation|institute", re.I)
DIRS = ("clutch", "manifest", "sortlist", "semrush", "designrush", "upcity", "goodfirms", "agencynetwork", "agencyspotter")

def host(u):
    return u.split('/')[2].replace('www.', '') if '://' in u else u

def main(f):
    d = json.load(open(f)); c = d['client']; A = d['answers']
    for a in A:
        a['mentioned'] = [m for m in a['mentioned'] if m == c or not STOP.search(m.strip())]
    seen = [c]
    for a in A:
        for m in a['mentioned']:
            if m not in seen: seen.append(m)
    d['brands'] = seen
    cnt = collections.Counter(b for a in A for b in a['mentioned']); tot = sum(cnt.values()) or 1
    d['history'] = [{'date': d['run_date'], 'share': round(cnt[c] / tot, 4)}]
    own = re.sub(r'[^a-z]', '', c.lower())[:6]
    is_own = lambda h: own in h.replace('-', '').replace('.', '')
    cites = collections.Counter(host(u) for a in A for u in a['citations'])
    third = [h for h, _ in cites.most_common() if not is_own(h)]
    dirs = [h for h in third if any(k in h for k in DIRS)][:2]
    ownc = sum(n for h, n in cites.items() if is_own(h))
    rivals = [b for b, _ in cnt.most_common() if b != c][:3]
    by = {e: sum(c in a['mentioned'] for a in A if a['engine'] == e) for e in d['engines']}
    others = sum(v for k, v in by.items() if k != 'Perplexity')
    n = len(d['queries']); total = sum(by.values())
    if total == 0:
        first = {"title": "Get into the answers at all",
                 "why": f"None of the four AI tools named {c} in {len(A)} answers to questions your buyers ask. They rely on what is written about you across the web, so the next two fixes are where to start."}
    elif others == 0:
        first = {"title": "Close the gap in ChatGPT, Gemini and Claude",
                 "why": f"Only Perplexity, which searches the live web, named {c} ({by.get('Perplexity', 0)} of {n} answers). The other three named you in none of {3 * n} answers. They rely on what is written about you across the web, so the next two fixes are what move them."}
    else:
        first = {"title": "Turn occasional mentions into regular ones",
                 "why": f"{c} was named in {total} of {len(A)} answers. The fixes below target the sources these tools quote most."}
    fx = [first]
    fx.append({"title": "Strengthen your directory profiles",
               "why": (f"{' and '.join(dirs)} {'were' if len(dirs) > 1 else 'was'} among the most cited sources in these answers. " if dirs else "Review and directory profiles are among the most cited sources in answers like these. ")
                      + "A complete profile with recent client reviews that name your services and town gives AI tools something to quote."})
    fx.append({"title": "Answer the exact questions on your own site",
               "why": (f"Your site was cited {ownc} time{'s' if ownc != 1 else ''} when Perplexity found you, so it works once it is found. " if ownc else "Your own site was not cited in any answer. ")
                      + "Add a page that answers these questions directly, with your location, packages and named results, so the models can match you to them."
                      + (f" Named instead of you: {', '.join(rivals)}." if rivals else "")})
    d['fixes'] = fx
    json.dump(d, open(f, 'w'), indent=2, ensure_ascii=False)
    return dict(client=c, named=sum(c in a['mentioned'] for a in A), by=by, share=round(100 * cnt[c] / tot), rivals=rivals, queries=d['queries'])

if __name__ == '__main__':
    for f in sys.argv[1:]:
        print(json.dumps(main(f)))
