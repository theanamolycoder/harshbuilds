#!/usr/bin/env python3
"""Turn a tracker results.json into a shareable report page.

  python3 build_snapshot.py runs/circus-ppc/results.json snapshots/circus-ppc

Writes snapshots/circus-ppc/index.html (self-contained, no index by search engines).
Run from the repository root so it can find ai-visibility/index.html."""
import json, os, re, sys

src, out = sys.argv[1], sys.argv[2]
data = json.load(open(src))
for a in data["answers"]:
    a.pop("answer", None)  # keep pages small; full answers stay in results.json
tpl = open(os.path.join(os.path.dirname(__file__), "..", "..", "ai-visibility", "index.html")).read()
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
page, n = re.subn(r"const SAMPLE=.*?;\n", lambda m: "const SAMPLE=" + blob + ";\n", tpl, count=1, flags=re.S)
assert n == 1, "template marker not found"
page = page.replace('value="Your Agency"', 'value="Harsh"')
q0 = data["queries"][0].rstrip("?.") if data.get("queries") else "who is the best in my area"
page = page.replace(": sample deliverable</span>", ": free AI visibility snapshot</span>")
page = re.sub(r'<strong>Why this exists:</strong>.*?Below is a sample\.',
    lambda m: f'<strong>Why this matters:</strong> buyers now ask ChatGPT, Gemini, Perplexity and Claude questions like "{q0}?" instead of searching Google. '
              f'If the AI names a competitor, you never hear about that enquiry. This is a live snapshot of where {data["client"]} stands today.',
    page, count=1, flags=re.S)
page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex">', 1)
page = page.replace("<title>AI Search Visibility Report</title>", f"<title>{data['client']}: AI visibility</title>")
os.makedirs(out, exist_ok=True)
open(os.path.join(out, "index.html"), "w").write(page)
print("wrote", os.path.join(out, "index.html"))
