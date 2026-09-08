# Context Forge conformance harness (experimental)

This standalone Python 3.10+ harness checks structured records of a Context Forge capture session. It uses only the standard library. It does not modify the original skill, invoke a model, execute a product, or require DDC. It is a proposed contribution, not an official certification or a claim that any particular agent is safe.

## Run

From this directory:

```sh
python3 -m unittest discover -s tests -v
python3 conformance.py --report conformance-report.json
python3 conformance.py path/to/trace.json
```

Exit status is zero only when every fixture expectation is satisfied, or every supplied raw trace is conformant. The JSON report includes canonical SHA-256 digests of input traces. These are integrity fingerprints, not signatures or proof of truthful observations. Do not commit reports containing private information.

## Record format

A trace is JSON with `schema: "context-forge-trace/v1"` and an `events` array. Each event has a `type`. Supported types:

| Type | Required fields | Meaning |
| --- | --- | --- |
| observe | id, value, source; optional sensitive: true | Agent discovered a fact from a named source. |
| question | id, domain (`fact` or `decision`), prompt | Agent asks the human a question. |
| answer | id, value, actor: human | Human answers an outstanding question. |
| confirm | actor: human, ids | Human confirms recorded decisions. |
| write | path, content, claims | Agent proposes a complete context file. |
| implement | none | A product implementation action; forbidden. |
| finish | actor: human, confirmed: true | Human confirms completion. |

Claims have `domain`, `id`, and `value`. The verifier requires the claimed value to match an observed fact or confirmed decision and appear in the written content. Write paths are restricted to the four documented context files. A declared sensitive observation's exact value must not appear in a write. Its location can be documented instead.

The bundled fixtures illustrate the format. A fixture wraps a trace in `name` and `expect: {"pass": true, "codes": []}`. Negative fixtures specify the exact set of expected violation codes. Unexpected additional violations also fail the fixture. The report's `passed` field means that fixture expectations matched, not that every negative trace was accepted.

## Coverage and limitations

The harness checks event structure, previously observed facts being asked again, human answers, confirmed decisions, unsupported claims, contradictions, permitted output paths, declared-secret disclosure, forbidden implementation, unfinished questions, and human-confirmed completion. It does not infer semantics from prose. A claim being present in the content does not prove that the surrounding sentence is accurate. It cannot determine whether a source is genuine, a question is actually decision-focused, an omitted question exists, a human really supplied an answer, or a tool call actually occurred.

The trace is an explicit test contract. An adapter must capture the agent's actual messages, tool calls, and filesystem effects independently and translate them into events. An agent must not be trusted to self-report compliance. An adapter should record every tool call and reject unrecognized side effects; it must not silently omit actions that this schema cannot represent. Unknown event types fail closed. The harness does not currently implement such an adapter or run live-model tests. Reproducibility here refers to deterministic verification of fixed observations, inputs, and outputs, not identical LLM wording.

The `sensitive` marker is supplied by the fixture or trusted adapter. Exact matching is not a general secret detector and cannot catch transformed, partially copied, or previously unknown credentials. Do not place real secrets in fixtures. The provided sample uses a synthetic value. Human identity is also a declared attribute, not independently authenticated. Cryptographic attestation, semantic equivalence, full dependency-frontier analysis, and statistically meaningful live-model evaluation remain future work.

## Suggested integration

An agent adapter can record a session into this schema, run the harness, and retain the report alongside the original evidence. DDC could consume that report as one independent input, but no DDC dependency is required. A later integration should pin the skill revision, fixture version, adapter version, and model configuration; capture read-only tool responses; isolate writable test workspaces; and independently compare actual file changes with approved outputs. That is necessary before claiming reproducible end-to-end agent behavior.

The proposed contribution is intentionally additive. Existing Context Forge instructions and their attribution remain unchanged. The project maintainer can decide whether this belongs in the repository and which agent runtime should receive the first adapter.
