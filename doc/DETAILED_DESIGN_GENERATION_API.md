# Detailed design: the generation API

- Repository: `id774/sizu-writer`
- Version: v1.0
- Written: 2026-08-05
- First endpoint supported: Sakura AI Engine
- Protocol: OpenAI-compatible Chat Completions

This document takes [`BASIC_DESIGN.md`](BASIC_DESIGN.md) down to the level the
generation path is actually implemented at. It covers the settings, the
provider layer, the response modes, the error mapping and the tests. Everything
outside the generation path — the screens, the formatter, the prompt policy —
is unchanged and stays in the basic design.

---

## 1. Purpose

sizu-writer must not assume that the endpoint it talks to belongs to OpenAI.
Any service speaking the OpenAI-compatible Chat Completions API is a candidate,
and which one answers is a decision of the deployment, stated explicitly.

The first service supported this way is Sakura AI Engine.

The design holds these conditions:

1. sizu-writer runs without an OpenAI API key.
2. A Sakura AI Engine account token authenticates against that service's
   OpenAI-compatible Chat Completions API.
3. An unnamed endpoint is never filled in with OpenAI's.
4. One generation uses one API route, and never falls back to another.
5. Differences between compatible endpoints are configured, not guessed.
6. A limited request allowance is not spent on retries nobody asked for.
7. The existing body generation, title generation, JSON validation, error
   screens, CLI and web UI keep their responsibilities.

## 2. Background

Before this design, sizu-writer read `OPENAI_API_KEY`, `OPENAI_BASE_URL`,
`OPENAI_MODEL`, `OPENAI_TIMEOUT`, `OPENAI_MAX_RETRIES` and
`OPENAI_TEMPERATURE`. Setting a base URL was already enough to reach a
compatible endpoint, so the transport was close to what was needed. Six things
were not:

1. The names read as OpenAI's, blurring the difference between the company's
   service and the protocol its SDK speaks.
2. A blank `OPENAI_BASE_URL` meant OpenAI, so a deployment could address an
   endpoint without ever naming it.
3. `response_format={"type": "json_object"}` was always sent, which rules out a
   compatible endpoint or a model that refuses the parameter.
4. The SDK default of two retries turned one screen action into up to three
   requests.
5. The transport and the validation of a draft shared `generator.py`, so adding
   a second protocol would have touched both.
6. Even for a deployment never calling OpenAI, the settings, the log and the
   documents read as though OpenAI were the default.

Sakura AI Engine offers an OpenAI-compatible Chat Completions API and
authenticates with an account token used as a Bearer token. Current plan limits,
rate limits and model availability are service-owned information. Consult the
[official Sakura AI Engine documentation](https://manual.sakura.ad.jp/cloud/manual-ai-engine.html)
and the control panel for their current values instead of copying them into this
design.

## 3. Design decisions

### 3.1 The SDK is not the endpoint

The `openai` package stays as the client. Using it and talking to OpenAI the
company are separate facts, and only the first is true by default. Setting
names, module names and log lines therefore say `GENERATION_*` and
`openai-compatible`, never "OpenAI" as a synonym for "the endpoint".

The service that answers is decided by `GENERATION_BASE_URL` alone.

### 3.2 The endpoint is required

`GENERATION_BASE_URL` has no default. An empty value is a configuration error,
refused when the web process starts and before a CLI subcommand runs. It is
never completed into OpenAI's URL.

A deployment that does want OpenAI writes `https://api.openai.com/v1`, like any
other endpoint.

### 3.3 The backend is named

`GENERATION_BACKEND` is required, and one value is accepted.

| Value | Meaning |
| --- | --- |
| `openai-compatible` | Speak the OpenAI-compatible Chat Completions API |

A future Anthropic-compatible Messages API would be a new value and a new
provider module. An unknown value is refused. It is never read as the default
one.

### 3.4 No automatic fallback

An authentication failure, a rate limit, a timeout or an unusable answer from
the configured endpoint does not cause a request to a different one.

One generation corresponds to one API route, which keeps five questions
answerable after the fact:

- which endpoint received the memo
- which model answered
- how many requests were made
- whose allowance they counted against
- whose failure ended the run

### 3.5 Compatibility differences are settings

Nothing is inferred from a model name or a URL. How a structured answer is
asked for is stated by `GENERATION_RESPONSE_MODE`.

| Value | Sent to the API | Answer accepted when |
| --- | --- | --- |
| `json-object` | `response_format={"type":"json_object"}` | the whole answer parses as a JSON object |
| `prompt-json` | nothing extra | the whole answer, or the inside of one outer code fence, parses as a JSON object |

There is no `auto`. Sending `json-object`, having it refused and retrying with
`prompt-json` would make one generation cost two requests, which is exactly
what a plan counting requests punishes.

### 3.6 Retries are budgeted

`GENERATION_MAX_RETRIES` defaults to `0`, so one screen action or one CLI run
is normally one SDK request. An operator who wants resilience against a
transient network failure raises it deliberately, and revisits the outer
timeouts at the same time (section 12).

---

## 4. Scope

**In scope.** Switching the OpenAI-compatible endpoint. Sakura AI Engine
account token authentication. The structured response mode. Configuration
validation. Separation of the transport. Response normalization. Error
classification. Logging. Unit tests, and the README, `.env.example`, design
documents and version history.

**Out of scope.** The Anthropic-compatible Messages API. The Responses API. The
RAG API. Embeddings. Speech to text. Text to speech. Sending to several
endpoints at once. Automatic fallback. Automatic comparison of models. Storing
a monthly request count locally. Computing a charge. Managing a Sakura AI
Engine subscription. Posting to the publishing site, and entering a token in
the browser.

---

## 5. External facts

### 5.1 Sakura AI Engine

The OpenAI-compatible Chat Completions resource is:

```text
https://api.ai.sakura.ad.jp/v1/chat/completions
```

The value handed to the SDK as `base_url` stops before the resource name:

```text
https://api.ai.sakura.ad.jp/v1
```

The account token issued in the control panel is shaped:

```text
<UUID>:<secret>
```

The whole string, colon included, becomes the `api_key` of the client, and the
SDK sends it as:

```text
Authorization: Bearer <UUID>:<secret>
```

### 5.2 Request accounting

`GENERATION_MAX_RETRIES=0` means each normal application operation makes one
request. Provider plan limits and rate limits are external current information
and are not repeated here. For Sakura AI Engine, consult the
[official documentation](https://manual.sakura.ad.jp/cloud/manual-ai-engine.html)
and the control panel for those limits. In sizu-writer:

| Action | Requests |
| --- | ---: |
| Generating a body and its titles | 1 |
| Regenerating titles for a finalized post body | 1 |
| One SDK retry | 1 more |
| A resubmission in the browser | 1 each |

Even at `GENERATION_MAX_RETRIES=0`, a connection dropped at the wrong moment
leaves it unknowable locally whether the service accepted the request. Local
success counts are an estimate. The control panel is the record.

### 5.3 Model names

No active default model is shipped. `.env.example` ships `GENERATION_MODEL=`
blank, and `Config.generation_model` defaults to empty. The setting stays
required at runtime.

Concrete model names may appear in comments and worked examples when it is
clear that they are examples rather than active defaults. `.env.example`
keeps a commented worked example next to the blank active setting, and this
document and README carry worked examples of their own (for instance the
Kimi K3 endpoint example, `GENERATION_MODEL=kimi-k3`). An example names one
endpoint configuration at the time it was written, not an endpoint's full
catalogue. When the endpoint changes the models it offers, the example itself
may need a documentation update, but that is separate from shipping an active
default.

Models are added, renamed and withdrawn on the endpoint's own schedule. Read
the name to actually use off the endpoint's current list of available models
and put it in `GENERATION_MODEL`. For Sakura AI Engine, verify the model and
its plan availability in the current control panel and the
[official Sakura AI Engine documentation](https://manual.sakura.ad.jp/cloud/manual-ai-engine.html).
This repository does not maintain an exhaustive copy of a model or plan
catalogue.

---

## 6. Composition

```text
[browser]
    |
    v
[Apache] -> [gunicorn] -> [Flask app.py]
                              |
                              v
                    [sizu_writer/generator.py]
                              |  messages, and the object it expects back
                              v
                 [sizu_writer/providers/__init__.py]
                              |  chosen by GENERATION_BACKEND
                              v
              [sizu_writer/providers/openai_compatible.py]
                              |  HTTPS
                              v
                     [GENERATION_BASE_URL]
                              |
                              +-- Sakura AI Engine
                              +-- OpenAI
                              +-- any other OpenAI-compatible API
```

One process addresses one endpoint, fixed at startup. Neither the endpoint, the
model nor the token can be changed from a screen.

`app.py` sets a request-scoped diagnostic reference in
`sizu_writer/diagnostics.py` before generation runs. The provider does not log
a failure itself. It raises a `SizuWriterError` carrying a sanitized
diagnostic, and `app.py` logs it once, next to the same reference id read
from `sizu_writer/diagnostics.py`. The memo, the prompt and the completion
data never pass through that module, and the generator and provider
interfaces are unchanged by it.

Before any of this diagram runs, a `POST /generate` passes through a
same-origin guard:

```text
request reference
-> if REQUIRE_SAME_ORIGIN is enabled:
     require one http/https Origin
     parse and validate it
     compare Origin netloc case-insensitively with request.host
     reject 400 on missing / invalid / foreign
-> parse form
-> validate memo / Direction
-> generate
```

Scheme equality is deliberately not a requirement: Apache terminates TLS in
front of gunicorn, so the backend request is plain HTTP even when the
browser's Origin is `https`. A refused request never reaches
`sizu_writer/generator.py`, so it makes no calls to
`sizu_writer/providers/` and sends no requests to `GENERATION_BASE_URL`. This
check is Web-only: `cli.py` calls `sizu_writer/generator.py` directly and
never passes through `app.py` or this guard. With `REQUIRE_SAME_ORIGIN=off`
this diagram is reached exactly as it was before this guard existed, and the
request payload sent to the endpoint, the response mode, the retry count and
the timeouts are all unaffected by it either way.

---

## 7. Layout

```text
.
├── app.py
├── cli.py
├── config.py
├── .env.example
├── sizu_writer/
│   ├── __init__.py
│   ├── diagnostics.py             request-scoped diagnostic reference
│   ├── errors.py
│   ├── generator.py
│   ├── formatter.py
│   ├── prompts.py
│   └── providers/
│       ├── __init__.py            the choice, CompletionResult, the log line
│       └── openai_compatible.py   the SDK call and its failures
├── tests/
│   ├── test_config.py
│   ├── test_generator.py
│   └── test_openai_compatible_provider.py
└── doc/
    ├── REQUIREMENTS.md
    ├── BASIC_DESIGN.md
    ├── DETAILED_DESIGN_GENERATION_API.md   this document
    ├── PROMPTS.md
    ├── DEPLOYMENT.md
    ├── POLICY.md
    └── VERSIONS
```

---

## 8. Settings

### 8.1 The variables

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `GENERATION_BACKEND` | yes | none | `openai-compatible` only |
| `GENERATION_API_TOKEN` | yes | none | API key or Bearer token of the endpoint |
| `GENERATION_BASE_URL` | yes | none | Base URL. Required so that no endpoint is implied |
| `GENERATION_MODEL` | yes | none | Model name as the endpoint spells it |
| `GENERATION_RESPONSE_MODE` | no | `prompt-json` | `json-object` or `prompt-json` |
| `GENERATION_TIMEOUT` | no | `120` | Seconds for each connect, write, read and pool wait of an SDK request attempt |
| `GENERATION_MAX_RETRIES` | no | `0` | Retry attempts the SDK may make after the initial request |
| `GENERATION_TEMPERATURE` | no | not sent | Sent only when set |
| `MAX_OUTPUT_TOKENS` | no | `6000` | Upper bound of one answer |
| `MAX_INPUT_CHARS` | no | `4000` | Upper bound of the input field |
| `MAX_POLICY_CHARS` | no | `2000` | Upper bound of the optional Web Direction field |
| `REQUIRE_SAME_ORIGIN` | no | `on` | Require the Web generation form Origin authority to match the request Host |
| `MAX_ALT_TITLES` | no | `4` | Alternative titles kept |
| `PROMPT_DIR` | no | `prompts` | Where the prompts live |
| `LOG_LEVEL` | no | `INFO` | Level of the application log |
| `PORT` | no | `8090` | Development-server and Procfile gunicorn port. Bundled deployment examples use explicit matching values |

`PORT` does not interpolate into `deploy/sizu-writer.service` or
`deploy/sizu-writer.conf`. Those examples use explicit matching ports by design.
An operator choosing another deployment port changes both examples consistently.
The `Procfile` reads `PORT` through the shell fallback `${PORT:-8090}`, so an
unset `PORT` still binds gunicorn to the documented default of 8090 instead of
an empty bind address.

### 8.2 Sakura AI Engine

```env
GENERATION_BACKEND=openai-compatible
GENERATION_API_TOKEN=<UUID>:<secret>
GENERATION_BASE_URL=https://api.ai.sakura.ad.jp/v1
GENERATION_MODEL=
GENERATION_RESPONSE_MODE=prompt-json
GENERATION_TIMEOUT=120
GENERATION_MAX_RETRIES=0
GENERATION_TEMPERATURE=
```

### 8.3 OpenAI

```env
GENERATION_BACKEND=openai-compatible
GENERATION_API_TOKEN=<OpenAI API key>
GENERATION_BASE_URL=https://api.openai.com/v1
GENERATION_MODEL=<model>
GENERATION_RESPONSE_MODE=json-object
GENERATION_MAX_RETRIES=0
```

OpenAI is one explicit endpoint among several, not a privileged default.

### 8.4 The legacy settings

`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_TIMEOUT`,
`OPENAI_MAX_RETRIES` and `OPENAI_TEMPERATURE` are refused. A process finding
one of them present — even exported and empty — stops and names its
replacement:

```text
OPENAI_API_KEY is no longer supported. Use GENERATION_API_TOKEN instead.
```

The value is not quoted in the message. There is no translation, no aliasing
and no precedence rule, for four reasons:

1. A mixture of old and new settings would leave the endpoint to be guessed.
2. A stale `OPENAI_API_KEY` in a shell must not be picked up silently.
3. The path back to OpenAI's default URL has to be closed completely.
4. The break belongs in the open, and refusing the old settings by name is
   what puts it there — not the version number.

---

## 9. `config.py`

### 9.1 `Config`

```python
@dataclass
class Config:
    generation_backend: str = ""
    generation_api_token: str = field(repr=False, default="")
    generation_base_url: str = ""
    generation_model: str = ""
    generation_response_mode: str = "prompt-json"
    generation_timeout: float = 120.0
    generation_max_retries: int = 0
    generation_temperature: Optional[float] = None
    max_output_tokens: int = 6000
    max_input_chars: int = 4000
    max_policy_chars: int = 2000
    require_same_origin: bool = True
    max_alt_titles: int = 4
    prompt_dir: str = "prompts"
    log_level: str = "INFO"
    port: int = 8090
```

`generation_api_token` carries `repr=False`, so it appears in no log line and
no exception rendering. `Config.endpoint_host` exposes the host of the base
URL, which is what the log needs and all it needs.

### 9.2 Two stages

```python
def load_config() -> Config
def validate_generation_config(config: Config) -> None
```

`load_config()` converts the environment into typed values and refuses one that
is malformed on its own terms. `validate_generation_config()` refuses a
configuration that cannot address an endpoint. Both raise `ConfigError`, a
subclass of `ValueError`.

| Checked by `load_config()` | Condition |
| --- | --- |
| the legacy `OPENAI_*` variables | none is present |
| `GENERATION_RESPONSE_MODE` | `json-object` or `prompt-json` |
| `GENERATION_TIMEOUT` | a finite number greater than zero |
| `GENERATION_MAX_RETRIES` | a whole number, zero or more |
| `GENERATION_TEMPERATURE` | unset, or a number |
| `MAX_OUTPUT_TOKENS`, `MAX_INPUT_CHARS`, `MAX_POLICY_CHARS` | a whole number greater than zero |
| `MAX_ALT_TITLES` | a whole number, zero or more |
| `PORT` | a whole number from 1 to 65535 |
| `LOG_LEVEL` | unset, empty or whitespace-only, or one of the accepted levels |
| `REQUIRE_SAME_ORIGIN` | blank/default, or `1`/`0`, `true`/`false`, `yes`/`no`, `on`/`off` case-insensitively |

| Checked by `validate_generation_config()` | Condition |
| --- | --- |
| `GENERATION_BACKEND` | present, and one of the known backends |
| `GENERATION_API_TOKEN` | present, and free of whitespace |
| `GENERATION_BASE_URL` | present, and a usable base URL |
| `GENERATION_MODEL` | present |

A base URL is refused when it is empty, contains embedded whitespace, cannot be
parsed as a URL, uses `http`, is not an absolute `https` URL, has no host,
carries user information, carries a query or a fragment, has an empty, zero,
non-numeric or out-of-range explicit port, or ends with `/chat/completions` —
the SDK appends the resource path itself. URL parsing and host/port parsing
failures are converted to `ConfigError`. A raw parser `ValueError` does not
escape configuration validation.

`LOG_LEVEL` is matched case-insensitively against `CRITICAL`, `FATAL`,
`ERROR`, `WARNING`, `WARN`, `INFO`, `DEBUG` and `NOTSET`. An unset, empty or
whitespace-only value falls back to `INFO`. Any other value is refused rather
than read as `INFO`, the same as every other malformed setting.

### 9.3 When each runs

- `app.py` calls both while it is imported, so a worker that cannot address an
  endpoint never starts and systemd shows the message.
- `cli.py` calls `load_config()`, applies `--model`, `--prompt-dir` and
  `--timeout`, then calls `validate_generation_config()` before reading the
  input. `--model` can therefore stand in for a missing `GENERATION_MODEL`. It
  is trimmed of surrounding whitespace, and an explicit value that is blank
  once trimmed is refused rather than treated as no override. `--timeout` is
  checked where it is applied, under the same finite-positive rule
  `load_config()` has already applied to `GENERATION_TIMEOUT`, because the
  override lands after that check has run.
- `cli.py --version` reaches neither: argparse answers and exits first.
- The unit tests construct `Config` directly and need no credentials.

---

## 10. The provider layer

### 10.1 `sizu_writer/providers/__init__.py`

```python
@dataclass
class CompletionResult:
    content: str
    model: str = ""
    finish_reason: str = ""
    request_id: str = ""
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    elapsed_seconds: Optional[float] = None


class GenerationProvider(Protocol):
    def complete(self, messages: List[Dict[str, str]],
                 config: Config) -> CompletionResult:
        ...


BACKENDS = {"openai-compatible": _openai_compatible}


def build_provider(config: Config) -> GenerationProvider:
    ...
```

`build_provider()` looks the backend up in `BACKENDS` and raises
`InternalError` when it is absent. Reaching that point means `BACKENDS` and
`GENERATION_BACKENDS` in `config.py` disagree, which is a fault of this
repository rather than of the operator — the operator's mistake was already
refused, by name, at startup.

The registry holds loaders rather than classes, so importing the package does
not import an SDK a deployment may not need.

`log_response()` writes the one INFO line of section 13.

### 10.2 Adding a backend

Three steps, and nothing else in the repository changes:

1. Write `sizu_writer/providers/<name>.py` with a class exposing
   `complete(messages, config) -> CompletionResult`, raising the `Upstream*`
   errors of `sizu_writer/errors.py`.
2. Register a loader for it in `BACKENDS`.
3. Add the value to `GENERATION_BACKENDS` in `config.py`.

`generator.py` is untouched by this, which is the point of `CompletionResult`:
what a body and its titles have to look like is not a property of the wire
protocol, so a second protocol must not be able to weaken it.

A backend whose request shape differs enough to need settings of its own adds
them as new `GENERATION_*` variables. It does not reinterpret an existing one,
because a setting that means different things per backend cannot be validated
in `config.py`.

---

## 11. `openai_compatible.py`

### 11.1 The client

```python
OpenAI(
    api_key=config.generation_api_token,
    base_url=config.generation_base_url,
    timeout=config.generation_timeout,
    max_retries=config.generation_max_retries,
    http_client=DefaultHttpxClient(
        follow_redirects=False,
        event_hooks={"response": [_drop_redirect_retry_hint]},
    ),
)
```

The injected HTTP client never follows a redirect, including one to the same
host, because the request carries the memo and the token and only the
configured URL may receive them. `_drop_redirect_retry_hint()` is the response
hook. For a status from 300 up to 399 it deletes the `x-should-retry` header,
so that an endpoint cannot make the SDK retry a redirect, and it leaves every
other status and header alone.

`base_url` is passed unconditionally, including when it is empty. `config.py`
has already refused an empty one. Passing it anyway keeps the guarantee local,
so that the endpoint compiled into the SDK cannot be reached by any path.

### 11.2 The request

```python
request = {
    "model": config.generation_model,
    "messages": messages,
    "max_tokens": config.max_output_tokens,
}
```

`temperature` is added only when `GENERATION_TEMPERATURE` is set.
`response_format={"type": "json_object"}` is added only under `json-object`.
`stream` is never sent.

### 11.3 The call

`client.chat.completions.create(**request)` runs once per `complete()`. There
is no retry loop of our own. Retries are the SDK's, bounded by
`GENERATION_MAX_RETRIES`.

The client is built for each `complete()` call and closed in a `finally` block,
so its connection pool is released after a success and after every failure.
A redirect is returned by the SDK as an `APIStatusError` carrying the 3xx
status, and `_failure_diagnostic()` reports it as an `UpstreamStatusError`
like any other status. Neither the `Location` header nor the response body
reaches the diagnostic.

### 11.4 The answer

| SDK response | `CompletionResult` |
| --- | --- |
| `choices[0].message.content` | `content` |
| `response.model` | `model`, falling back to `GENERATION_MODEL` |
| `choices[0].finish_reason` | `finish_reason` |
| `response.id` | `request_id` |
| `response.usage.prompt_tokens` | `prompt_tokens` |
| `response.usage.completion_tokens` | `completion_tokens` |
| `response.usage.total_tokens` | `total_tokens` |

A compatible endpoint may report no usage and no id. A draft is usable without
them, so a missing count is carried as `None` rather than treated as a failure.
The finish reason is not optional in the same way: `choices[0].finish_reason`
must be a string and non-blank once stripped, or the answer is refused before
its value is even checked against the truncation list below.

`InvalidResponseError` is raised when there is no choice, when the content is
not a string, when it is empty, when `finish_reason` is missing, `None`, not a
string, or blank, or when the finish reason says the output limit was reached.
The JSON itself is read one layer up, in `generator.py`, and fails the same
way.

### 11.5 Finish reasons

```text
length
max_tokens
```

Both mean a truncated body, which is not offered as a draft. The list is
explicit: a different non-empty value remains unchanged in the
`CompletionResult`. In the log, `stop` is recorded as `stop` and any other
value is recorded as `other`. Unknown non-empty finish reasons are not
reclassified as truncation.

A response whose finish reason is missing or blank is refused before it
reaches this list, as an invalid response rather than a truncated one — see
11.4. An unknown non-empty reason is still not guessed at: it passes this
check and is kept as itself on the `CompletionResult`.

---

## 12. `generator.py`

### 12.1 What it does

1. Assemble the messages for a body or for titles, from an optional trailing
   `direction` argument (default `""`) together with the memo and, for title
   regeneration, the finalized post body.
2. Call `GenerationProvider.complete()` once, whether or not a direction was
   given: a nonblank direction changes what the messages say, never how many
   requests are made.
3. Read the whole answer as the JSON object allowed by the configured response mode.
4. For body generation, validate the raw `body_markdown`, normalize it
   mechanically, and refuse it if normalization leaves no usable body.
5. Validate the title fields, including the required `alternative_titles` list,
   then drop blank and duplicate candidates and keep at most `MAX_ALT_TITLES`.
6. Return a `Draft`. Title regeneration keeps the already finalized post body
   unchanged, whatever the direction says.

It handles no HTTP client, no authentication, no base URL and no SDK exception.

### 12.2 Reading the answer

```python
def _payload(content: str, response_mode: str) -> Dict[str, Any]
```

Under `json-object`, `json.loads()` is applied to the whole answer.

Both modes use standard JSON syntax. Python's decoder extensions `NaN`,
`Infinity` and `-Infinity` are refused through `parse_constant`. Accepting
them merely because the standard-library decoder recognizes them would widen
the endpoint contract beyond JSON.

Under `prompt-json`, one of two shapes is accepted:

1. the whole answer is the object, or
2. the whole answer is a single code fence whose entire inside is the object.

Accepted:

````text
```json
{
  "body_markdown": "...",
  "primary_title": "...",
  "alternative_titles": []
}
```
````

Refused:

````text
Here is the result.

```json
{...}
```
````

Refused:

```text
Some words
{...}
```

There is no code that takes the first `{` and the last `}` out of free text.
The heuristic that reads an object out of prose is the same one that lets an
opening remark become the first line of a post, and an endpoint that explains
itself before answering is misconfigured — reading past the explanation would
hide that.

### 12.3 The schema

Body generation asks for:

```json
{
  "body_markdown": "string",
  "primary_title": "string",
  "alternative_titles": ["string"]
}
```

Title regeneration asks for the same object without `body_markdown`.

Body generation first requires raw `body_markdown` to be a non-empty string,
then runs the mechanical body normalization and refuses the answer again if
nothing usable remains. Both generation modes require a non-empty
`primary_title` and the `alternative_titles` field itself. That field must be a
list containing strings only. Blank alternatives, duplicates and repeats of the
primary title are dropped, and at most `MAX_ALT_TITLES` are kept. Title
regeneration does not normalize or rewrite the already finalized post body.

---

## 13. Logging

### 13.1 INFO

One line per answer:

```text
generation response: backend=openai-compatible endpoint_host=api.ai.sakura.ad.jp
request_id=present model=... finish_reason=stop prompt_tokens=... completion_tokens=...
total_tokens=... elapsed=... timeout=...
```

All log field values are kept single-line. The backend, endpoint host,
configured model and SDK exception class are retained as metadata atoms only
when their type is exactly `str`, their length is 1 to 128 characters, they
start with an ASCII letter or digit, and every later character is an ASCII
letter, digit, `.`, `_`, `:`, `/`, `@`, `+` or `-`. Any other atom appears as
`-`.

The logged model comes from `GENERATION_MODEL`, not the response. The upstream
request id is `present` for a nonempty exact string and `-` otherwise. The
finish reason is `stop` for the exact string `stop` and `other` otherwise.
Raw upstream request ids, model names and finish reasons are never logged.
Usage counters are recorded only for exact integers from 0 to 2^63 - 1.
Invalid counters appear as `None`. Elapsed seconds and timeout are recorded
only as finite nonnegative floats or bounded nonnegative integers. Others
appear as `-`.

These restrictions apply at the log boundary, not to `CompletionResult`.

`elapsed` is the wall-clock time measured on this side around the SDK
`create()` call and rounded to a tenth. With `GENERATION_MAX_RETRIES=0` it
covers the single request attempt. With retries enabled it may include several
request attempts and SDK-controlled waits between them. `GENERATION_TIMEOUT`
is applied to each wait inside an attempt, so the two fields are not the same
kind of bound and `elapsed` may exceed `timeout`.

Never recorded, at any level: the API token, the memo, the optional Direction,
the generated body, the titles, the prompts, the `Authorization` header and
the answer itself.

### 13.2 ERROR

A failed provider operation is not logged by the provider. `_create()` and
`_result()` catch the SDK's timeout, connection and status failures and the
provider's own response validation failures, and raise the matching
`SizuWriterError` subclass (`UpstreamTimeoutError`, `UpstreamConnectionError`,
`UpstreamStatusError`, `InvalidResponseError`) carrying a sanitized diagnostic
string built by `_failure_diagnostic()`:

```text
generation failure: backend=... endpoint_host=... model=... error=... status=... request_id=present elapsed=... timeout=...
```

`error` is the SDK exception's class name, not its raw message, passed
through the same metadata atom rule as INFO fields. `status` is an exact
integer from 100 to 599, or `-`. The `request_id` field indicates only the
presence of a nonempty upstream string. It is `present` or `-`, never the
identifier itself. Backend, host and the configured model retain the same
single-line atom checks as on success. With the shipped zero-retry default,
`elapsed` close to `timeout` is useful operational context. With retries
enabled, elapsed may also contain earlier attempts and retry waits, so the
pair alone does not identify the failing attempt or distinguish endpoint
slowness from a connection failure.

The entry point that catches the error — `app.py`'s `errorhandler(SizuWriterError)`
for the Web application, `cli.py`'s `except SizuWriterError` for the command
line — logs this diagnostic exactly once, as one `ERROR` (or `INFO` for a
400) record: `type(error).__name__`, the request reference from
`sizu_writer/diagnostics.py` (the Web application only. The field is absent
outside a Web request) and `error.diagnostic or error.user_message`. The
provider raising the error and the entry point logging it never both log the
same failure, so there is exactly one record per failure rather than one from
the provider and a second from the caller.

Neither the provider's diagnostic string nor the entry point's log line ever
contains the raw SDK exception message, an upstream response body, the API
token, the memo, the prompt, the generated body or the title. The status is
worth carrying even though the screen never distinguishes it: 401 is a token
to replace, 403 a plan that does not cover the model, 429 a rate limit or an
exhausted monthly allowance, and only the log can say which happened.

### 13.3 Usage

Local success counts are an operational estimate. The authoritative remaining
allowance is the endpoint's own control panel. No monthly counter is written to
a file or a database, because the server holds no state — a property this
version keeps.

---

## 14. Errors

### 14.1 What the user sees

Unchanged from the first design. No message names the endpoint, the model or
the cause.

| Exception | Condition | HTTP |
| --- | --- | ---: |
| `UpstreamConnectionError` | DNS, TLS or connection failure | 502 |
| `UpstreamTimeoutError` | an SDK request attempt times out | 504 |
| `UpstreamStatusError` | an HTTP 4xx or 5xx response | 502 |
| `InvalidResponseError` | bad JSON, a missing field, a truncated answer | 502 |
| `InternalError` | a configuration or implementation failure | 500 |

### 14.2 Statuses to expect

| Status | In the log |
| --- | --- |
| 401 | the token is not valid |
| 403 | the plan or the permissions refuse the request |
| 429 | a rate limit, or the monthly allowance is used up |
| 500 | the endpoint failed internally |
| 504 | the endpoint timed out on its own side |
| 301, 302, 303, 307, 308 | the endpoint redirected the request, which is refused and not followed |

### 14.3 Configuration errors

Refused before any request:

```text
GENERATION_BACKEND is 'sakura'. Specify a supported value: openai-compatible.
GENERATION_BASE_URL is required.
GENERATION_BASE_URL must use https.
GENERATION_RESPONSE_MODE is 'auto'. It must be one of the following values: json-object, prompt-json.
GENERATION_MAX_RETRIES is -1. It must be zero or a positive integer.
```

No message quotes a secret.

---

## 15. Timeouts

| Layer | Default |
| --- | ---: |
| `GENERATION_TIMEOUT` | 120s |
| gunicorn `--timeout` | 240s |
| Apache `ProxyTimeout` | 300s |

`GENERATION_TIMEOUT` is passed to the SDK as a single number, which applies it
to the connect, write, read and pool waits separately. The read wait is the time
spent waiting for the next piece of the response, so it is not a limit on the
time the whole answer takes. With `GENERATION_MAX_RETRIES=0` there is no retry
wait. Raising the retries adds attempts, the SDK's backoff and any accepted
`Retry-After`, and slow chunks lengthen an attempt as well. No product of the
timeout and the retry count is a bound on the operation, and none is used as an
expected run time.

The gunicorn and Apache timeouts are sized from the time the endpoint is
observed to take, with operational margin. Retry-delay constants are not
duplicated here because they belong to the installed SDK version and the
upstream response.

---

## 16. Security

- `.env` holds the token, is mode `600`, and is not in Git.
- `GENERATION_API_TOKEN` and `GENERATION_BASE_URL` appear in no HTML,
  JavaScript, hidden input, cookie, response header, error page or copyable
  area. The model name is not a credential: `Draft.model` is shown on the
  result page as supporting information, while error pages still do not expose
  it.
- The endpoint comes from the server environment only. No form field names a
  URL, so there is no path by which someone could have the server relay a
  request to a service of their choosing.
- Only `https` is accepted. If a local compatible endpoint is ever needed for
  development, that requirement gets its own design. This version adds no
  `ALLOW_INSECURE_GENERATION_URL` escape hatch.
- The token format is documented as `<UUID>:<secret>` but not enforced by a
  regular expression. Checking a colon count would make sizu-writer reject a
  format change the service is entitled to make. Only presence, surrounding
  whitespace and the absence of a line break are checked.
- The optional Web Direction is held to the same boundary as the memo: no
  server-side persistence, no session, no log entry at any level, sent only to
  the configured generation endpoint when a request is made.
- Web `POST /generate` is protected by a default-on Origin authority check.
- The check is performed before form parsing and before generation.
- The accepted authority is exact `host[:port]` equality with `request.host`,
  case-insensitively. Scheme is deliberately not compared because TLS
  terminates at Apache.
- The bundled Apache configuration already preserves Host with
  `ProxyPreserveHost On`.
- Missing, null, malformed, user-info-bearing, path/query/fragment-bearing and
  foreign Origins are refused.
- The refusal records only one fixed reason and the request reference. Raw
  Origin, Host and form content are not logged.
- `REQUIRE_SAME_ORIGIN=off` is an explicit controlled-client escape hatch, not
  an API, authentication or CORS feature.

---

## 17. CLI

The commands are unchanged:

```sh
.venv/bin/python cli.py generate --text "MEMO"
.venv/bin/python cli.py generate --input memo.txt
.venv/bin/python cli.py generate --input memo.txt --json
.venv/bin/python cli.py titles --input memo.txt --body draft.md
```

`--model` overrides `GENERATION_MODEL` and `--timeout` overrides
`GENERATION_TIMEOUT`, for one invocation. There is no option for the token or
the base URL: a command line is readable through `ps` and in a shell history,
and one of those two is a secret while the other is a decision that belongs to
the deployment. There is likewise no `--direction` option: the optional Web
Direction is a Web-only concept, and every CLI invocation calls
`generate_draft()` and `regenerate_titles()` with the default empty direction.

No connection-test subcommand is added. The smallest real generation already
exercises the authentication, the model, the structured answer and the
validation:

```sh
.venv/bin/python cli.py generate --text "A short connection check."
```

A `Draft` is the success condition, not an HTTP 200.

---

## 18. Web UI

Unchanged. The endpoint, the model and the remaining allowance are not shown,
because the configuration is information for the operator, the allowance is not
readable from the API, a model name must not end up in a copyable area, and the
screens offer no way to switch endpoints.

The error id's display format is unchanged as well. What changed is only where
it comes from: it is established once, in the request scope, before generation
runs, and the same value is what the error handler's single log record and the
error page both use. The provider no longer logs on its own. It only raises
the error the handler logs (section 13.2).

---

## 19. Tests

`tests/test_config.py` covers the defaults, the retry default of zero, the
token kept out of `repr()`, the refusal of an unknown or missing backend, a
missing token, a missing or `http` or resource-carrying base URL, a missing
model, an unknown response mode, a negative retry count, a non-positive
timeout, the accepted `LOG_LEVEL` values and their case-insensitive
normalization, the refusal of an unknown `LOG_LEVEL`, the legacy variables,
the absence of secrets from every message, the `MAX_POLICY_CHARS` default,
override and invalid-value refusal, the static `Procfile` contract that it
falls back to the documented default port of 8090 when `PORT` is unset, and
`REQUIRE_SAME_ORIGIN`'s strict boolean parsing: the enabled-by-default value,
the accepted `1`/`0`, `true`/`false`, `yes`/`no`, `on`/`off` forms
case-insensitively, a blank value read as the enabled default, and the
refusal of an unknown one.

`tests/test_openai_compatible_provider.py` covers the token and base URL
reaching the SDK, `max_retries=0`, `response_format` under each mode,
`temperature` sent only when set, the model and `max_tokens`, normalization of
a good answer, an answer without usage, the refusal of a missing choice, an
empty content and a truncated answer, the mapping of a timeout, a connection
failure and 401, 403, 429 and 500, and the token staying out of the log. It
also covers the refusal of a missing, `None`, empty or whitespace-only finish
reason, an unknown non-empty finish reason surviving unchanged onto the
`CompletionResult`, raw upstream error text staying out of the failure
diagnostic carried on the raised exception, and that the provider itself
never logs the failure — `sizu_writer.providers.openai_compatible`'s logger is
asserted not called on every mapped failure.
It also verifies that the configured model, fixed finish reason class and
request id presence replace free-form upstream strings in logs, including
strings that satisfy the atom format. Malformed usage counters, invalid HTTP
statuses and invalid measurements cannot create forged log fields or lines.

`tests/test_web.py` additionally covers a single request reference: the same
id the Web application establishes before calling into generation is what a
failed generation observes through `sizu_writer/diagnostics.py`, what the
error page shows, and what the application error log records, that id is no
longer readable once the request has finished, and that exactly one `app`
logger record is written per failure — a known `SizuWriterError` and an
unexpected exception alike. An unexpected exception's log record carries its
class name and `traceback.format_tb()` stack frames and never `str(error)`,
`repr(error)` or a value passed through the exception, and the rendered page
never carries that raw message either.

`tests/test_web.py` also covers the default-on same-origin Origin guard: a
`POST /generate` whose Origin authority matches `request.host` is accepted
and reaches `generate_draft()`/`regenerate_titles()`, including an `https://`
Origin against a same-host request pinning that the scheme is validated but
never compared to `request.scheme`. A request with no Origin, a malformed one
(`null`, a non-`http(s)` scheme, one carrying userinfo, a path, a query, a
fragment or embedded whitespace), a foreign host or a foreign explicit port
is refused with status 400 before either generation function is called. The
rejection page and its one `app` INFO log record carry none of the submitted
form values and none of the raw Origin header. `REQUIRE_SAME_ORIGIN=False`
restores the pre-guard behavior for both a same-origin and a foreign
request. A non-`/generate` route such as `POST /healthz` keeps its own
status (405) rather than being intercepted by the guard, and a foreign
Origin is refused before an oversized form is parsed, while a same-origin
oversized request still answers 413.

`tests/test_generator.py` covers building a `Draft` from a `CompletionResult`,
both response modes, a fenced answer, the refusal of prose around the object,
the absence of any fragment extraction, a missing body, a missing primary
title, the deduplication of alternatives, `MAX_ALT_TITLES`, the body
surviving a title regeneration, an optional direction argument reaching both
prompt builders while defaulting to blank for a caller that omits it, an
existing `notices` list reaching `Draft.notices` unchanged through
`regenerate_titles()` while a caller that omits it gets an empty list, and
that `generator.logger` is not called for an `InvalidResponseError` — the
reason is carried on `error.diagnostic` instead.

`tests/test_prompts.py` covers `load_prompt()` diagnostics the same way: a
missing, unreadable, empty, blank or non-UTF-8 prompt file raises
`InternalError` with the path and the reason on `error.diagnostic`, and
`sizu_writer.prompts`'s logger is asserted not called for each case.

`tests/test_cli.py` covers the command line side of the settings: the `--model`
and `--timeout` overrides reaching the generation, a `--timeout` that is not
positive or not finite and a whitespace-only `--model` being refused before a
request is made, a `--model` override trimmed of surrounding whitespace, an
empty memo being refused the same way, a configuration that cannot address an
endpoint ending the run with exit code 1, and exactly one `cli` logger record
carrying the failure's class name and `error.diagnostic or error.user_message`
for a `SizuWriterError` raised anywhere in the call — a library module never
logs the same failure a second time.

The suite uses no network and no token. Testing against the real Sakura AI
Engine is a manual acceptance step, and no live token is put into CI.

---

## 20. Manual acceptance

### 20.1 Before starting

A Sakura Internet member ID, a Sakura Cloud project, completed phone
verification, a registered payment method, the free plan for foundational
models selected, an issued account token, and a model name from the list of
available models that the free allowance covers.

### 20.2 The settings

```sh
cp .env.example .env
chmod 600 .env
$EDITOR .env
```

Confirm the settings exist without printing the secret:

```sh
.venv/bin/python - <<'PY'
from config import load_config, validate_generation_config

config = load_config()
validate_generation_config(config)

print("backend:", config.generation_backend)
print("base_url:", config.generation_base_url)
print("model:", config.generation_model)
print("token configured:", bool(config.generation_api_token))
print("response mode:", config.generation_response_mode)
print("max retries:", config.generation_max_retries)
PY
```

Expected:

```text
backend: openai-compatible
base_url: https://api.ai.sakura.ad.jp/v1
model: <configured model>
token configured: True
response mode: prompt-json
max retries: 0
```

### 20.3 The CLI

```sh
.venv/bin/python cli.py generate \
  --text "子どもと歩いていて、同じ道でも急いでいる日とそうでない日では見えるものが違うと思った。"
```

Check these points. The exit status is 0. The primary title, the alternatives
and the body are printed. No JSON, explanation or editing note is inside the
body. The log names `api.ai.sakura.ad.jp` as the endpoint host. No token
appears in the log. The application made one API call, and the control panel
shows the usage increase.

### 20.4 The screens

```sh
.venv/bin/python app.py
```

Check these points. The input screen renders. A body and titles can be
generated. The titles alone can be regenerated, and the body does not change
when they are. The body and each title copy separately. No endpoint
information or token appears in the HTML. A 429 exposes nothing internal. The
reference id on the error screen finds the log entry.

### 20.5 That OpenAI is not contacted

With the Sakura settings: `GENERATION_BASE_URL` is
`https://api.ai.sakura.ad.jp/v1`. No OpenAI API key is configured. No `OPENAI_*`
variable is set — the process would refuse to start if one were. The log names
`api.ai.sakura.ad.jp`, and where traffic can be audited, no connection to
`api.openai.com` occurs.

---

## 21. Done when

1. sizu-writer runs with no OpenAI API key.
2. A Sakura account token authenticates.
3. Generation requests go to `https://api.ai.sakura.ad.jp/v1` and nowhere else.
4. A `Draft` with a body and titles is produced.
5. Regenerating the titles keeps the body.
6. `GENERATION_MAX_RETRIES=0` means one SDK call per operation.
7. An unknown backend, an empty base URL and a legacy `OPENAI_*` variable are all
   refused before a request.
8. `json-object` and `prompt-json` are both selectable.
9. No JSON is extracted out of free text.
10. The token, the memo, the body and the titles stay out of the log.
11. The unit suite passes with no network.
12. The CLI and the screens pass the manual acceptance.
13. The control panel shows the usage increase.
14. No traffic reaches `api.openai.com`.

---

## 22. Why this shape

Sakura AI Engine is not built into the code as a backend of its own. It is
reached as what it is: an explicitly configured OpenAI-compatible endpoint.

That keeps the diff against the first design small, reuses the `openai` package
as a transport, removes the need to contact OpenAI at all, lets every other
compatible service use the same settings, shares the body and title validation
across all of them, isolates the differences that remain into named settings
like `GENERATION_RESPONSE_MODE`, and leaves `providers/` as the place a
genuinely different protocol would go.

"OpenAI-compatible" is not read as "behaves identically". Which parameters are
accepted, which finish reasons come back and how reliably a structured answer
arrives all vary. Those differences are settled by settings, logs, tests and a
manual acceptance run — not hidden behind a guess or a silent retry.

---

## 23. References

1. id774, `sizu-writer` — https://github.com/id774/sizu-writer
2. id774, "ai-digest v1.1 をリリースして Anthropic 互換 API と外部入力の扱いを改善した" —
   https://qiita.com/ynakayama/items/beadd112dbf4788daa20
3. id774, "さくらの AI Engine の Anthropic 互換 API で ai-digest を動かす" —
   https://qiita.com/ynakayama/items/d486fc70c8a29f5f765c
4. Sakura Internet, Sakura AI Engine, how to use — https://manual.sakura.ad.jp/cloud/ai-engine/02-howto.html
5. Sakura Internet, Sakura AI Engine, service basics —
   https://manual.sakura.ad.jp/cloud/ai-engine/01-basics.html
6. Sakura Internet, Sakura AI Engine, operation guide —
   https://manual.sakura.ad.jp/cloud/ai-engine/03-operation-guide.html
7. Sakura Internet, Sakura AI Engine, Inference API —
   https://manual.sakura.ad.jp/api/cloud/ai-engine/inference.html
8. Sakura Internet, on the use of closed models —
   https://manual.sakura.ad.jp/cloud/ai-engine/06-closed-model.html
