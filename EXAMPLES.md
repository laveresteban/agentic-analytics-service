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

## 1. Profile the data (`describe`)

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

## 2. Revenue by region (`aggregate`)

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

## 3. Best-selling rows (`top_n`)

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

## 4. Filter to a segment, then aggregate (multi-step plan)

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

## 5. High-value orders, described (`filter` → `describe`)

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

## 6. Relationship between two metrics (`correlation`)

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

## 7. Inspect and manage datasets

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

## Where an LLM fits

Each plan above is just JSON: an ordered list of `{tool, params}` steps. A
natural-language question like *"total revenue per product in the south"* maps
directly onto the example-4 plan. The roadmap's **LLM planner** would generate
that JSON from the question, while this same executor runs it — so the
deterministic examples here double as the planner's target format and its test
fixtures.
