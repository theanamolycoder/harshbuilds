# AI search visibility tracker

Asks ChatGPT, Gemini, Perplexity and Claude the same buyer questions every week, records which businesses each answer names and which pages it cites, and writes `results.json`. Load that file into the report page (`/ai-visibility/`, "Load results.json") to get a white-label report.

## Try it without API keys

```bash
python3 tracker.py config.example.json --out out --mock
```

This writes sample data, the same kind the live demo page shows.

## Run it for real

1. Copy `config.example.json` to `client-name.json`. Set the niche, the client, 4 to 6 competitors (with the short names people use), and 8 to 12 questions a real customer would ask.
2. Under `models`, replace each `SET-A-CURRENT-...` value with a current model name from that provider's docs.
3. Set the keys for the engines you want. An engine without a key is skipped.

```bash
export OPENAI_API_KEY=...  GEMINI_API_KEY=...  PERPLEXITY_API_KEY=...  ANTHROPIC_API_KEY=...
python3 tracker.py client-name.json --out runs/client-name
```

4. Run it weekly with the same `--out` folder. `history.json` builds up the trend line.
5. Write the three `fixes` for the client yourself after reading the answers. They're the part the agency pays for.

## Costs and limits

- 8 questions × 4 engines = 32 API calls per client per week. Check each provider's current prices and build them into what you charge.
- API answers can differ from what people see in the consumer apps, which add web search, location and personalisation. Only Perplexity searches the web by default here. Report a trend over several weeks, never a ranking guarantee.
- Don't put client personal data in the questions.
