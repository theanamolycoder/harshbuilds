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
page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex">', 1)
page = page.replace("<title>AI Search Visibility Report</title>", f"<title>{data['client']}: AI visibility</title>")
os.makedirs(out, exist_ok=True)
open(os.path.join(out, "index.html"), "w").write(page)
print("wrote", os.path.join(out, "index.html"))
