# Examples

Concrete queries against the Agentic Analytics Service. Start the server first:

```bash
uvicorn src.app.main:app --reload --port 8000
```

All examples use `curl`; the same requests work from the interactive docs at
http://localhost:8000/docs.

Throughout, we use this **sales** dataset:

```json
[
  {"region": "north", "product": "widget", "revenue": 100, "units": 10},
  {"region": "north", "product": "gadget", "revenue": 250, "units": 5},
  {"region": "south", "product": "widget", "revenue": 80,  "units": 8},
  {"region": "south", "product": "gadget", "revenue": 300, "units": 6},
  {"region": "south", "product": "widget", "revenue": 120, "units": 12}
]
```

---

## 0. Ingest the dataset

Every example below assumes you've created the dataset and captured its id.

```bash
DATASET_ID=$(curl -s -X POST localhost:8000/datasets \
  -H 'content-type: application/json' \
  -d '{
    "name": "sales",
    "rows": [
      {"region": "north", "product": "widget", "revenue": 100, "units": 10},
      {"region": "north", "product": "gadget", "revenue": 250, "units": 5},
      {"region": "south", "product": "widget", "revenue": 80,  "units": 8},
      {"region": "south", "product": "gadget", "revenue": 300, "units": 6},
      {"region": "south", "product": "widget", "revenue": 120, "units": 12}
    ]
  }' | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

echo "dataset: $DATASET_ID"
```

### …or ingest a CSV instead

```bash
curl -s -X POST "localhost:8000/datasets/csv?name=sales" \
  -H 'content-type: text/plain' --data-binary @examples/sales.csv
```

Cell types are inferred (numbers, booleans, blanks → null). Prefer the terminal?
Skip the server entirely: `python -m src.cli ask examples/sales.csv "..."`.

The create response includes the inferred schema:

```json
{
  "id": "…",
  "name": "sales",
  "rows": 5,
  "columns": ["region", "product", "revenue", "units"],
  "schema": {"region": "categorical", "product": "categorical",
             "revenue": "numeric", "units": "numeric"}
}
```

---

## 1. Just ask in plain language (`/agents/analytics/ask`)

The friendliest surface. Write the request the way you'd say it, and the service
translates it into a plan and runs it — no JSON steps to hand-write.

```bash
curl -s -X POST localhost:8000/agents/analytics/ask \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"query\": \"filter to south then sum revenue per product\"}"
```

The response echoes the **translated plan** so you can see exactly what it did,
alongside the result:

```json
{
  "query": "filter to south then sum revenue per product",
  "plan": [
    {"tool": "filter",    "params": {"column": "region", "op": "eq", "value": "south"}},
    {"tool": "aggregate", "params": {"group_by": "product", "agg": "sum", "metric": "revenue"}}
  ],
  "result": [{"product": "gadget", "sum": 300}, {"product": "widget", "sum": 200}]
}
```

Notice it resolved the bare word **"south"** to `region = "south"` on its own,
using the dataset's actual values.

### Phrasings the local translator understands

| You write… | It becomes |
|------------|-----------|
| `filter to south then sum revenue per product` | filter → aggregate(sum) |
| `only north` / `region is south` | filter (eq) |
| `where revenue > 100` / `revenue greater than 100` / `units under 8` | filter (gt/gt/lt) |
| `revenue at least 250` | filter (gte) |
| `average revenue by region` / `total revenue per product` | aggregate (mean/sum) |
| `count by region` | aggregate (count) |
| `top 3 by revenue` / `bottom 2 by units` | top_n (desc / asc) |
| `describe revenue` / `summary` | describe |
| `show schema` | schema |
| `correlation between revenue and units` | correlation |

Chain steps with **`then`**, `;`, or `,`. Plain `and` is left alone so
`revenue and units` stays a single correlation clause.

### See the plan without running it (dry run)

Pass `"run": false` to translate only — handy for learning the mapping or
building a plan you'll tweak by hand:

```bash
curl -s -X POST localhost:8000/agents/analytics/ask \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"query\": \"average revenue by region\", \"run\": false}"
# -> {"plan": [{"tool": "aggregate", "params": {"group_by": "region", "agg": "mean", "metric": "revenue"}}]}
```

If a phrase can't be understood you get a `422` with a hint on accepted forms.

---

The sections below show the **explicit plan JSON** the translator produces — use
these when you want full control, or as the target format for a custom/LLM
translator.

## 2. Profile the data (`describe`)

> *"What do my columns look like — ranges, averages, most common values?"*

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [{\"tool\": \"describe\"}]}"
```

Returns per-column stats — numeric columns get `mean`/`median`/`min`/`max`/`stdev`,
categorical columns get `unique`/`top`/`top_count`.

---

## 3. Revenue by region (`aggregate`)

> *"Total revenue per region, biggest first."*

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [{\"tool\": \"aggregate\",
                   \"params\": {\"group_by\": \"region\", \"metric\": \"revenue\", \"agg\": \"sum\"}}]}"
```

```json
"result": [{"region": "south", "sum": 500}, {"region": "north", "sum": 350}]
```

Swap `"agg"` for `mean`, `median`, `min`, `max`, or `count` (count ignores the metric).

---

## 4. Best-selling rows (`top_n`)

> *"Show me the 3 highest-revenue line items."*

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [{\"tool\": \"top_n\", \"params\": {\"column\": \"revenue\", \"n\": 3}}]}"
```

Because `top_n` is a **transform**, chain a terminal step after it to summarize
the survivors — see example 5. Add `"ascending": true` for the *lowest* values.

---

## 5. Filter to a segment, then aggregate (multi-step plan)

> *"Within the south region only, what's total revenue per product?"*

This is the core agent pattern: a `filter` narrows the working set, and the next
step operates on just those rows.

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [
         {\"tool\": \"filter\",    \"params\": {\"column\": \"region\", \"op\": \"eq\", \"value\": \"south\"}},
         {\"tool\": \"aggregate\", \"params\": {\"group_by\": \"product\", \"metric\": \"revenue\", \"agg\": \"sum\"}}
       ]}"
```

```json
{
  "steps": 2,
  "rows_in": 5,
  "trace": [
    {"step": 0, "tool": "filter", "rows_remaining": 3},
    {"step": 1, "tool": "aggregate",
     "result": [{"product": "gadget", "sum": 300}, {"product": "widget", "sum": 200}]}
  ],
  "result": [{"product": "gadget", "sum": 300}, {"product": "widget", "sum": 200}]
}
```

The `trace` shows how the working set shrank at each step — useful for debugging
a plan.

---

## 6. High-value orders, described (`filter` → `describe`)

> *"For orders over $100, what does revenue look like?"*

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [
         {\"tool\": \"filter\",   \"params\": {\"column\": \"revenue\", \"op\": \"gt\", \"value\": 100}},
         {\"tool\": \"describe\", \"params\": {\"columns\": [\"revenue\", \"units\"]}}
       ]}"
```

Filter operators: `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `contains`
(`contains` does substring/membership tests, e.g. text columns).

---

## 7. Relationship between two metrics (`correlation`)

> *"Do revenue and units move together?"*

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze \
  -H 'content-type: application/json' \
  -d "{\"dataset_id\": \"$DATASET_ID\",
       \"plan\": [{\"tool\": \"correlation\", \"params\": {\"col_a\": \"revenue\", \"col_b\": \"units\"}}]}"
```

Returns a Pearson coefficient in `[-1, 1]`, or `null` when there isn't enough
varying numeric data to define one.

---

## 8. Inspect and manage datasets

```bash
# List every dataset with row counts and schemas
curl -s localhost:8000/datasets

# Peek at the first N rows of one dataset
curl -s "localhost:8000/datasets/$DATASET_ID?limit=3"

# Discover what the analytics agent can do
curl -s localhost:8000/agents

# Delete a dataset when you're done
curl -s -X DELETE "localhost:8000/datasets/$DATASET_ID" -o /dev/null -w "%{http_code}\n"
```

---

## Error handling

The service returns clear HTTP errors you can rely on:

| Situation | Status | Example |
|-----------|--------|---------|
| Unknown dataset id | `404` | `analyze` / `GET` with a bad id |
| Malformed plan step | `400` | `aggregate` with no `group_by`, unknown `tool`, bad `op` |
| Invalid request body | `422` | missing `name` when creating a dataset |

A `400` body names the offending step, e.g.:

```json
{"detail": "step 0 ('aggregate'): 'group_by'"}
```

---

## Swapping in an LLM translator

Plain-language queries (example 1) are handled today by a **local, deterministic
translator** — `RuleBasedTranslator` in [translator.py](src/agents/translator.py).
It needs no API key and resolves bare terms against the dataset's real values.

Every plan in this doc is just JSON — an ordered list of `{tool, params}` steps —
so an LLM translator is a drop-in alternative, not a rewrite. It implements the
same `Translator` protocol:

```python
class Translator(Protocol):
    def translate(self, query: str, dataset: Dataset) -> list[dict]: ...
```

An LLM-backed implementation would prompt a model to emit that same step list
(the rule-based output doubles as few-shot examples and as regression fixtures),
then hand it to the unchanged `AnalyticsAgent` executor. Pass it explicitly via
`translate(query, dataset, translator=MyLLMTranslator())`, or set it as the
app's `default_translator`. The deterministic path stays as an offline fallback
and keeps the test suite fast and API-key-free.

---

## New in 0.3: joins, time-series, charts, receipts, rigor & a semantic layer

### Joins across datasets

```bash
curl -s -X POST localhost:8000/agents/analytics/analyze -H 'content-type: application/json' -d '{
  "dataset_id": "<sales_id>",
  "plan": [
    {"tool": "join", "params": {"right_dataset_id": "<leads_id>", "on": "region", "how": "left"}},
    {"tool": "aggregate", "params": {"group_by": "lead", "metric": "revenue", "agg": "sum"}}
  ]
}'
```

`join` is a transform: pass either a `right_dataset_id` (resolved from the store)
or inline `right` rows. Overlapping non-key columns from the right are suffixed.

### Time-series (plain language)

| Ask | Plan step |
|-----|-----------|
| `monthly revenue` | `resample` (`freq: month`, `agg: sum`) |
| `weekly order count` | `resample` (`freq: week`, `agg: count`) |
| `3-month rolling average of revenue` | `rolling` (`window: 3`, `agg: mean`) |
| `revenue month over month` | `period_over_period` (adds `delta`, `pct_change`) |

### Charts

Append `… as a bar chart` (or `line`/`area`/`point`) and the run's `result`
becomes a Vega-Lite spec:

```bash
curl -s -X POST localhost:8000/agents/analytics/ask -d '{
  "dataset_id": "<id>", "query": "sum revenue per product then as a bar chart"}'
```

### Reproducible receipts

Every run returns a `receipt` (input/plan/result hashes + engine version). Prove
a number later:

```bash
# Re-run the same plan and confirm nothing drifted.
curl -s -X POST localhost:8000/receipts/reproduce -d '{
  "dataset_id": "<id>", "plan": [...], "receipt": {...}}'   # -> {"reproduced": true, "checks": {...}}
```

Set `AAS_SIGNING_SECRET` to HMAC-sign receipts; verify with `POST /receipts/verify`.

### Automatic rigor findings

Terminal steps attach `findings` to their trace entry when a number is fragile —
`small_sample`, `outliers`, `concentration`, `multiple_comparisons`, and
`simpsons_paradox` (a mean ranking that reverses once you control for a
confounder). Nothing to enable; it's on by default.

### Semantic layer

```bash
# Pin "active_revenue" = sum(revenue) excluding refunds — once.
curl -s -X POST localhost:8000/semantic/metrics -d '{
  "name": "active_revenue", "column": "revenue", "agg": "sum",
  "filters": [{"tool": "filter", "params": {"column": "status", "op": "ne", "value": "refunded"}}]}'

# Now every query understands it, and echoes which definition/version it used.
curl -s -X POST localhost:8000/agents/analytics/ask -d '{
  "dataset_id": "<id>", "query": "active_revenue by region"}'
```

Definitions are versioned; `GET /semantic/history` shows every change.
