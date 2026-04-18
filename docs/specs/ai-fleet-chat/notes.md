# ai-fleet-chat — implementation notes

Appended by implementer/debugger. One section per task.

## T01 notes

### What I did

- Added the two new deps via `cd backend && uv add pydantic-ai
  google-cloud-aiplatform`. Lockfile updated; the import smoke test
  `uv run python -c "import pydantic_ai, google.cloud.aiplatform;
  print('ok')"` prints `ok`. Versions resolved: `pydantic-ai==1.87.0`,
  `pydantic-ai-slim==1.87.0`, plus the rest of the dep tree
  `google-cloud-aiplatform` already pulled in (visible in the `uv add`
  log). Standing authorization in spec.md change log covers the
  `uv add` (skips the CLAUDE.md "human-gated" rule).
- Added `VERTEX_AI_PROJECT_ID: str | None = None` and
  `VERTEX_AI_LOCATION: str = "europe-west4"` to `app/core/config.py`
  under the existing observability block. Both non-secret, direct from
  env per ADR-0016. Default location pins `europe-west4` per ADR-0024.
- Created the chat module skeleton under
  `backend/app/modules/chat/`: `__init__.py` (package marker with
  ADR-0024 summary), `schemas.py` (T02 placeholder), `tools.py` (T03
  placeholder), `agent.py` (T04 placeholder). All three placeholders
  ship as docstring-only modules so T02/T03/T04 can populate them
  without touching the package marker.
- `routes.py` ships a minimum `POST /chat` handler behind
  `current_active_user` (ADR-0007) that returns a `StreamingResponse`
  with `media_type="application/x-ndjson"` and emits two byte-stable
  lines: a placeholder `text` frame + a `done` terminator. The router
  is **NOT** wired into `app/api/main.py` — that lands in T04 alongside
  the real handler.
- Wrote the failing TDD test
  `tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame`.
  It mounts the chat router on a throwaway `FastAPI()` instance at
  `/api/v1`, overrides `current_active_user` with a no-op, and asserts:
  (a) HTTP 200, (b) `application/x-ndjson` content-type, (c) at least
  one `text` frame, (d) a `done` terminator that is the last frame, (e)
  the joined `text`-frame body contains at least one of seven natural-
  English markers (` the `, ` a `, ` is `, ` are `, ` fleet `,
  ` vehicle`, ` registered`). Wiring (a)–(d) pass at T01; (e) fails on
  content because the placeholder string is `<T01 placeholder —
  populated in T04>` which contains none of those markers. T04 will
  flip the test green without modifying the test.

### Verified GCP / ADC state (T01 pre-flight)

Pre-flight already done by the orchestrator. Recorded here for future
readers.

```
$ gcloud config get-value project
project-9a612317-f581-462d-8ec

$ gcloud auth list --filter=status:ACTIVE --format='value(account)'
tech@autointel.lt

$ gcloud services list --enabled --filter='aiplatform.googleapis.com' \
    --format='value(NAME)'
aiplatform.googleapis.com
```

So `gcloud auth application-default login` is **already done** (ADC
issued to `tech@autointel.lt`), the project is pinned to
`project-9a612317-f581-462d-8ec`, and the Vertex AI service is
**already enabled**. T01 did NOT re-run any `gcloud` command — there
was nothing to do.

### Vertex AI model discovery — `gemini-2.5-pro`, NOT `gemini-1.5-pro`

ADR-0024 says "Gemini Pro" generically. At T01 implementation time
(2026-04-28), the only Gemini Pro models available in `europe-west4`
are `gemini-2.5-pro` and `gemini-2.5-flash`. **`gemini-1.5-pro` is
NOT available** in `europe-west4` anymore — Google's per-region model
lifecycle deprecated 1.5 there.

Live curl smoke test that confirmed `gemini-2.5-pro` works under our
ADC + project + region:

```
$ curl -sS -X POST \
  "https://europe-west4-aiplatform.googleapis.com/v1/projects/project-9a612317-f581-462d-8ec/locations/europe-west4/publishers/google/models/gemini-2.5-pro:generateContent" \
  -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"contents":[{"role":"user","parts":[{"text":"Reply with exactly the four characters: ok!!"}]}],"generationConfig":{"maxOutputTokens":20}}'

{
  "candidates": [
    {
      "content": {"role": "model"},
      "finishReason": "MAX_TOKENS"
    }
  ],
  "usageMetadata": {
    "promptTokenCount": 9,
    "totalTokenCount": 26,
    "trafficType": "ON_DEMAND",
    "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 9}],
    "thoughtsTokenCount": 17
  },
  "modelVersion": "gemini-2.5-pro",
  "createTime": "2026-04-28T15:30:49.567410Z",
  "responseId": "qdLwafLQIuuM6dgPnarzqQc"
}
```

200 OK with usage metadata and `"modelVersion": "gemini-2.5-pro"`
proves the auth + region + model triple works. The empty `parts`
under `content` is a side-effect of `maxOutputTokens=20` being too
small to fit a thinking trace + answer; not relevant to the smoke
goal (the goal was "Vertex AI accepts our credentials"). T04 should
configure a higher `maxOutputTokens` and disable extended thinking
for short answers.

**T04 must pin `gemini-2.5-pro` as the model name** (not
`gemini-1.5-pro`). Recording it here so T04's implementer doesn't
have to re-discover it.

### Settings decision — separate `VERTEX_AI_*` fields, NOT alias to `GCP_PROJECT_ID`

The orchestrator suggested "alias `VERTEX_AI_PROJECT_ID` to read from
`GCP_PROJECT_ID`" if `.env` already had it. Inspection of `.env`:

```
$ grep -E '^GCP_' .env
#GCP_PROJECT_ID=
GCP_REGION=europe-west4
```

`GCP_PROJECT_ID` is **commented out** in `.env` — the orchestrator's
note that ".env already has `GCP_PROJECT_ID=...` per the project_gcp
memory" is **stale**. Only `GCP_REGION=europe-west4` is set.

Decision: keep `VERTEX_AI_PROJECT_ID` and `VERTEX_AI_LOCATION` as
**separate, dedicated settings** with `VERTEX_AI_PROJECT_ID: str |
None = None` (default `None`). No alias plumbing. Rationale:

- `None` falls back to ADC's default project resolution
  (`gcloud config get-value project`), which is already correct
  (`project-9a612317-f581-462d-8ec`). No env var write is needed for
  local dev.
- A dedicated field leaves room for a future deploy spec to point
  Vertex AI at a different GCP project than the rest of the app
  (e.g., shared-LLM project pattern) without re-plumbing.
- Aliasing to `GCP_PROJECT_ID` would have meant adding `GCP_PROJECT_ID`
  to `Settings`, which is currently absent — a larger change than the
  T01 boundary allows.

Future deploy work (Cloud Run identity story, deferred per ADR-0024)
will set `VERTEX_AI_PROJECT_ID` explicitly via Secret Manager / env;
local dev needs no `.env` change.

### Accept verification

Both Accept clauses from `docs/specs/ai-fleet-chat/tasks.md` § T01
satisfied:

```
$ cd backend && uv run pytest backend/tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame -v
...
FAILED tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame
AssertionError: text frame body must look like a real LLM answer (contain
at least one of (' the ', ' a ', ' is ', ' are ', ' fleet ', ' vehicle',
' registered')); got '<t01 placeholder — populated in t04>'

$ cd backend && uv run python -c "import pydantic_ai, google.cloud.aiplatform; print('ok')"
ok
```

The test failure is **on the content assertion**, not on import / 404 /
wrong content type — wiring assertions (200, NDJSON, text+done frames,
done is last) all passed. T01 RED-state contract met.

### Surprises / decisions worth remembering

- `pydantic-ai` 1.87.0 pulls a large dep tree (`opentelemetry-*`
  downgrades, `temporalio`, `boto3` via `s3transfer`, full provider
  SDKs for OpenAI/Mistral/xAI/etc.). That's expected for the full
  `pydantic-ai` package; if size becomes an issue T04 can switch to
  `pydantic-ai-slim` + only the Vertex extras. Not changing it now —
  out of T01 boundary.
- `mypy app/core/config.py app/modules/chat/` is clean (`Success: no
  issues found in 6 source files`). The per-file mypy gate is the
  signal — `make check-backend` runs all of ruff + mypy + vulture +
  deptry + pytest end-to-end and is the spec-end gate (T11), not the
  per-task gate (lean Tier 1).
- `vulture` will likely flag the placeholder-only `agent.py` /
  `tools.py` / `schemas.py` modules as "unused"; T02/T03/T04 populate
  them within days, so T11's `make check-backend` run will see them
  as imported. If `vulture` blocks intermediate tasks, the right move
  is to add `# noqa: vulture` markers, not to delete the placeholders.

### Attempts log

- **Attempt 1 — succeeded.** Single pass. Wiring + dep + test all
  green-on-RED on the first run.
