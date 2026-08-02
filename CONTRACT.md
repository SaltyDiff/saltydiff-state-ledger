# State Ledger — Sealed Normative Contract v0.1

**Status:** Sealed.  
**Schema id:** `state-ledger-envelope-v1`  
**Package version:** `0.1.0`

## Authority

`CONTRACT.md` is the sole normative authority for the State Ledger public API and
externally observable behavior.

- Consumers may depend only on the public API exported from the package root
  (`state_ledger`) unless a section of this contract explicitly names another
  public surface.
- Internal module paths are non-contractual.
- Consumer-specific adapters and policy belong outside this repository.
- Contract changes precede implementation changes.
- Breaking changes require a new major contract/schema version.
- The annotated tag `v0.1.0-GOLD`, once created, is immutable.

This document is the approved sealed normative contract for State Ledger v0.1,
including the compound stream-address correction. Semantics must not be altered
by implementations except through a new schema version.

---

## 1. Product purpose

State Ledger is a deterministic, append-only primitive that accepts immutable
events into named streams and exposes them for lookup and replay.

It is the sole authority for **what was accepted**.  
It is not an orchestrator, status store, policy engine, or projection framework.

---

## 2. Normative terminology

| Term | Definition |
| --- | --- |
| **Ledger** | Named collection of streams under one schema policy. |
| **Stream** | Ordered-acceptance DAG of events about one subject; identified by caller-supplied `stream_id` within a ledger. |
| **Event** | One accepted immutable envelope + payload. |
| **Candidate** | Caller-submitted event content before acceptance. |
| **Parent** | Declared predecessor `event_id` within the same stream. |
| **Tip** | Accepted event with zero accepted children in the stream. |
| **sequence_token** | Per-stream unsigned monotonic acceptance counter, base-10 string. |
| **event_id** | Deterministic logical identity of a candidate. |
| **event_digest** | Digest of complete immutable candidate content. |
| **acceptance_digest** | Digest binding `event_digest` to ledger-assigned acceptance fields. |
| **classification** | Semantic record kind: `observed`, `command`, or `inferred`. |
| **recording_mode** | Entry provenance: `native` or `imported`. |
| **lineage_gap** | Explicit acknowledgment that imported history has unavailable predecessors. |
| **Projection** | Consumer-derived view; never ledger authority. |

---

## 3. Trust boundary

**In trust (v0.1 core)**

- Correctness of this contract’s validation, digests, append atomicity, and replay order
- Storage adapters that meet the storage atomicity contract

**Out of trust (not claimed by core)**

- Authenticity of `actor_id` (immutable claim only)
- Truth of `occurred_at` (producer claim)
- Meaning of payloads, operations, attempts, or parent edges beyond structural rules
- Authorization/authentication (optional hook only; not required for conformance)
- Confidentiality of payloads

---

## 4. Normative invariants

1. Accepted events are immutable; the API exposes no update or delete.
2. History authority is the accepted event set only—not projections or mutable status.
3. Lineage is a DAG via explicit `parents`; acceptance order is independent (`sequence_token`).
4. Digests and identities are deterministic under the canonicalization rules.
5. One `event_id` maps to at most one immutable content (`event_digest`).
6. Append is fail-closed on malformed input, digest mismatch, missing/invalid parents, conflicts, and limit breaches.
7. Exact content re-append yields `duplicate`; same `event_id` with different `event_digest` yields `IDENTITY_CONFLICT`.
8. The ledger never invents parents and never relabels `imported` as `native`.
9. The ledger does not interpret application workflow semantics.
10. Replay of a stream snapshot is deterministic for a stated mode.

---

## 5. Ledger and stream model

```text
Ledger {
  ledger_id          # caller-supplied, immutable; globally identifies the ledger
  schema_policy
  created_at
}

Stream {
  ledger_id          # owning ledger; immutable
  stream_id          # caller-supplied; unique within ledger_id only; immutable
  subject_id         # caller-supplied; immutable
  created_at
  events
}
```

**Stream identity:** `stream_id` is caller-supplied. A `subject_id` MAY have many
streams. `stream_id` MUST NOT be derived solely from `ledger_id + subject_id`.
Uniqueness scope: one ledger.

**Addressing:** A stream is addressed only by the pair `(ledger_id, stream_id)`.
`stream_id` alone is not a public address. The same `stream_id` string MAY exist
in two ledgers and denotes distinct streams.

**Lookup:** All stream and event reads resolve through `(ledger_id, stream_id)`
first; then `event_id` within that stream.

---

## 6. Final event envelope

### 6.1 Candidate fields (caller-supplied)

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `envelope_schema` | string | yes | Must be `state-ledger-envelope-v1` |
| `ledger_id` | id | yes | |
| `stream_id` | id | yes | |
| `event_id` | id | yes | Must equal computed id from event_id_material |
| `event_digest` | sha-256 hex | yes | Must equal digest of event_digest_material |
| `parents` | array of id | yes | Unique; may be empty; max 16 |
| `classification` | enum | yes | `observed` \| `command` \| `inferred` |
| `recording_mode` | enum | yes | `native` \| `imported` |
| `lineage_gap` | boolean | yes | See imported-history rules |
| `operation` | string | yes | 1..128 chars, `[a-zA-Z0-9._:-]+` |
| `attempt_id` | id | yes | Opaque attempt identity |
| `actor_id` | id | yes | Claim only |
| `subject_id` | id | yes | Must equal stream.subject_id |
| `occurred_at` | timestamp | yes | Producer claim |
| `correlation` | object \| null | yes | `null` or `{system, ref}` both strings |
| `payload` | object | yes | May be `{}` |
| `payload_digest` | sha-256 hex | yes | Digest of canonical `payload` |
| `metadata` | object | yes | May be `{}`; immutable content |

### 6.2 Ledger-assigned fields (not caller-supplied)

| Field | Type | Notes |
| --- | --- | --- |
| `sequence_token` | string | Per-stream monotonic uint as base-10 |
| `accepted_at` | timestamp | Ledger wall clock at accept |
| `acceptance_digest` | sha-256 hex | Digest of acceptance_digest_material |

### 6.3 Classification × recording_mode matrix

| | `observed` | `command` | `inferred` |
| --- | --- | --- | --- |
| `native` | allowed | allowed | allowed |
| `imported` | allowed | allowed | allowed |

**Orthogonal roles**

- `classification` — what kind of record the payload claims to be
- `recording_mode` — whether the ledger accepted it as live (`native`) or as copied history (`imported`)

No parentage rules depend on this matrix.

### 6.4 Identifier syntax

All ids MUST match:

```text
^[a-z][a-z0-9_]*:[a-zA-Z0-9._~-]{1,128}$
```

---

## 7. Exact `event_id_material`

```json
{
  "attempt_id": "<id>",
  "classification": "observed|command|inferred",
  "envelope_schema": "state-ledger-envelope-v1",
  "ledger_id": "<id>",
  "lineage_gap": true|false,
  "operation": "<string>",
  "parents": ["<event_id>", "..."],
  "payload_digest": "<64 hex>",
  "recording_mode": "native|imported",
  "stream_id": "<id>"
}
```

**Rules**

- `parents` MUST be sorted ascending by UTF-8 `event_id` and contain no duplicates.
- `event_id` := `evt:` + SHA-256(canonical(`event_id_material`)) as 64 lowercase hex.
- Caller MUST supply this `event_id`; mismatch → `IDENTITY_MISMATCH`.

`actor_id`, `occurred_at`, `correlation`, and `metadata` are excluded from
`event_id_material` and included in `event_digest_material`.

---

## 8. Exact `event_digest_material`

`sequence_token` and `accepted_at` are excluded from `event_digest` (assigned by
the ledger). They are covered by `acceptance_digest`.

```json
{
  "actor_id": "<id>",
  "attempt_id": "<id>",
  "classification": "observed|command|inferred",
  "correlation": null|{ "ref": "<string>", "system": "<string>" },
  "envelope_schema": "state-ledger-envelope-v1",
  "event_id": "<id>",
  "ledger_id": "<id>",
  "lineage_gap": true|false,
  "metadata": { },
  "occurred_at": "<timestamp>",
  "operation": "<string>",
  "parents": ["<event_id>", "..."],
  "payload": { },
  "payload_digest": "<64 hex>",
  "recording_mode": "native|imported",
  "stream_id": "<id>",
  "subject_id": "<id>"
}
```

`event_digest` := SHA-256(canonical(`event_digest_material`)) as 64 lowercase hex.

`payload_digest` MUST equal SHA-256(canonical(`payload`)).

### 8.3 `acceptance_digest_material` (ledger-computed)

```json
{
  "accepted_at": "<timestamp>",
  "event_digest": "<64 hex>",
  "sequence_token": "<base-10 string>"
}
```

`acceptance_digest` := SHA-256(canonical(`acceptance_digest_material`)) as 64 lowercase hex.

---

## 9. Canonicalization rules

Apply RFC 8785 (JCS) semantics with these constraints:

| Value | Rule |
| --- | --- |
| Object | Keys sorted by UTF-8 codepoint order; duplicate keys forbidden |
| Array | Order preserved |
| String | UTF-8; reject unpaired surrogates |
| Integer | Only integers in `[-(2^53)+1, (2^53)-1]`; no leading zeros except `0`; no floats |
| Boolean | `true` / `false` |
| Null | `null` |
| Negative zero | Forbidden |
| Timestamp | Exactly `YYYY-MM-DDTHH:MM:SS.mmmZ` (UTC, milliseconds mandatory) |
| Unsupported | float, `NaN`, `Infinity`, binary, undefined → reject |
| Depth | Max nesting depth **32** |
| Whitespace | No insignificant whitespace in canonical bytes |

Equivalent logical values MUST yield identical canonical bytes and digests.

### Timestamp semantics

- `occurred_at`: producer claim; **not** causal order.
- `accepted_at`: ledger-assigned at accept; **not** causal order.
- **Acceptance order:** `sequence_token` only.
- **Declared causality:** `parents` edges only.
- Non-UTC offsets, missing millis, or non-`Z` → `MALFORMED`.

---

## 10. Append protocol

1. Verify `envelope_schema` ∈ ledger `schema_policy`.
2. Structural validation.
3. Verify `candidate.ledger_id` identifies an existing ledger. Verify stream
   `(candidate.ledger_id, candidate.stream_id)` exists. Verify
   `candidate.subject_id` equals that stream’s `subject_id`.
4. Canonicalize `payload`; verify `payload_digest`.
5. Normalize/validate `parents` (unique, ≤16); verify parent rules.
6. Validate `lineage_gap` rules.
7. Validate classification × recording_mode matrix.
8. Compute `event_id`; compare to candidate → else `IDENTITY_MISMATCH`.
9. Compute `event_digest`; compare to candidate → else `DIGEST_MISMATCH`.
10. Optional auth hook (if configured): deny → `UNAUTHORIZED`. Not required for core conformance.
11. If `event_id` exists with equal `event_digest` → return `duplicate`.
12. If `event_id` exists with different `event_digest` → `IDENTITY_CONFLICT`.
13. Atomically assign next `sequence_token`, `accepted_at`, `acceptance_digest`; persist.
14. Return `accepted`.

---

## 11. Idempotency and conflict table

| Case | Result |
| --- | --- |
| Unknown `event_id`, valid candidate | `accepted` |
| Same `event_id`, same `event_digest` | `duplicate` (success) |
| Same `event_id`, different `event_digest` | `rejected` / `IDENTITY_CONFLICT` |
| Different `event_id`, identical payload | `accepted` (distinct logical events) |
| Transport retry of identical candidate | `accepted` or `duplicate` only |

---

## 12. Parent and DAG rules

1. Each parent MUST be an accepted `event_id` in the **same** stream addressed by `(candidate.ledger_id, candidate.stream_id)`.
2. Parents MUST be unique in the candidate array.
3. Self-parent forbidden (`PARENT_INVALID`).
4. Missing parent in that stream → `PARENT_MISSING`.
5. Parent resolution is scoped to `(ledger_id, stream_id)` only:
   - unknown `event_id` in that stream → `PARENT_MISSING`
   - `event_id` accepted only under a different `(ledger_id, stream_id)` → `PARENT_INVALID`
6. Max 16 parents (`LIMIT_EXCEEDED`).

Because a candidate may only name already accepted parents, a newly appended
event cannot create a cycle. v0.1 does not require a general cycle search.

Any classification may parent any other; the ledger records edges only.

---

## 13. Imported-history and lineage-gap rules

`lineage_gap`: boolean, always present.

| `recording_mode` | `parents` | `lineage_gap` | Meaning | Append |
| --- | --- | --- | --- | --- |
| `native` | any valid | `false` | Normal native lineage | allow |
| `native` | any | `true` | Illegal | `MALFORMED` |
| `imported` | non-empty | `false` | Imported with proven parents in-ledger | allow if parents valid |
| `imported` | non-empty | `true` | Contradictory | `MALFORMED` |
| `imported` | empty | `false` | Imported root | allow |
| `imported` | empty | `true` | Imported with acknowledged lineage gap | allow |

Never invent a parent. Never set `recording_mode` to `native` for imported material.

---

## 14. Replay semantics

Replay, tips, and ancestor walks are invoked on a stream address `(ledger_id, stream_id)`.

| Mode | Order |
| --- | --- |
| `acceptance` | Ascending `sequence_token` within that stream (default) |
| `causal` | DAG walk within that stream; ties broken by ascending `sequence_token` |
| `ancestors` | Causal walk restricted to ancestors of a target `event_id` in that stream (inclusive) |

**Tips:** accepted events with zero children in that stream `(ledger_id, stream_id)`.

Unsupported replay mode strings (anything other than `acceptance`, `causal`, or
`ancestors`) yield `REPLAY_MODE_UNSUPPORTED`.

For `ancestors`, if the target `event_id` is not accepted in the addressed
stream, the operation yields `EVENT_NOT_FOUND`.

---

## 15. Deterministic errors

| Code | Condition |
| --- | --- |
| `SCHEMA_UNSUPPORTED` | Schema not in policy |
| `MALFORMED` | Structure/matrix/`lineage_gap` contradiction/id syntax/timestamp shape |
| `UNSUPPORTED_VALUE` | Non-canonical JSON types |
| `LIMIT_EXCEEDED` | Size, depth, parent count |
| `DIGEST_MISMATCH` | `payload_digest` or `event_digest` wrong |
| `IDENTITY_MISMATCH` | Supplied `event_id` ≠ computed |
| `IDENTITY_CONFLICT` | `event_id` exists with different `event_digest` |
| `PARENT_MISSING` | Parent `event_id` not accepted in `(ledger_id, stream_id)` |
| `PARENT_INVALID` | Self-parent, duplicate parent entries, or parent belonging to a different stream/ledger |
| `SUBJECT_MISMATCH` | Candidate subject ≠ stream subject |
| `STREAM_NOT_FOUND` | No stream for `(ledger_id, stream_id)` |
| `LEDGER_NOT_FOUND` | Unknown `ledger_id` |
| `CREATION_CONFLICT` | Existing `ledger_id` with a different `schema_policy`, or existing compound stream address `(ledger_id, stream_id)` with a different `subject_id` |
| `REPLAY_MODE_UNSUPPORTED` | Replay mode is not `acceptance`, `causal`, or `ancestors` |
| `EVENT_NOT_FOUND` | `ancestors` replay target does not exist in the addressed stream |
| `MUTATION_FORBIDDEN` | Update/delete attempted |
| `UNAUTHORIZED` | Optional hook denied (not used in core conformance) |
| `INTERNAL` | Storage failure; must not expose partial accepts |

Identical re-create of a ledger with the same `schema_policy`, or of a stream with
the same `subject_id`, is success and returns the existing record.

---

## 16. Limits

| Limit | Value |
| --- | --- |
| Max canonical payload bytes | 262_144 |
| Max canonical `event_digest_material` bytes | 327_680 |
| Max JSON depth | 32 |
| Max parents | 16 |
| Max `operation` length | 128 |
| Max canonical metadata bytes | 16_384 |
| Correlation | `null` or exactly keys `ref`, `system` |
| Append batch size | 1 |

---

## 17. Public API and storage adapters

### 17.1 Package-root façade (`StateLedger`)

The contractual public façade methods are:

| Method | Role |
| --- | --- |
| `create_ledger(ledger_id, schema_policy, …)` | Create or return an existing ledger |
| `create_stream(ledger_id, stream_id, subject_id, …)` | Create or return an existing stream |
| `append(candidate, …)` | Append one candidate; returns accepted/duplicate |
| `get_event(ledger_id, stream_id, event_id)` | Immutable lookup; `None` if absent |
| `list_children(ledger_id, stream_id, event_id)` | Child `event_id` values in the stream |
| `tips(ledger_id, stream_id)` | Tip `event_id` values in the stream |
| `replay(ledger_id, stream_id, mode, …)` | Ordered replay for a stated mode |

Logical surface (equivalent):

```text
CreateLedger(ledger_id, schema_policy) -> Ledger
CreateStream(ledger_id, stream_id, subject_id) -> Stream
Append(candidate) -> AppendResult
GetEvent(ledger_id, stream_id, event_id) -> AcceptedEvent | None
ListChildren(ledger_id, stream_id, event_id) -> set[event_id]
Tips(ledger_id, stream_id) -> set[event_id]
Replay(ledger_id, stream_id, mode, ...) -> ordered AcceptedEvent
```

`Append(candidate)` takes ledger/stream from the candidate envelope; the
effective stream address is `(candidate.ledger_id, candidate.stream_id)`.

Other names exported from the package root (types, digests, validation helpers,
error types, storage adapter constructors) are public when listed in the package
root `__all__`. Internal modules remain non-contractual even if importable.

### 17.2 Supported storage adapters

| Adapter | Role |
| --- | --- |
| `MemoryStorage` | In-process adapter for tests and embedding; no durability claim |
| `SqliteStorage` | Durable single-process SQLite adapter |

`SqliteStorage` contractual guarantees:

- transactional single-event append (all-or-nothing within `(ledger_id, stream_id)`)
- duplicate / `IDENTITY_CONFLICT` behavior as defined in §§10–11
- restart durability for accepted events persisted to the database file
- **no** distributed-consensus claim

SQL schema, connection pragmas, and private helper functions are not public
contract.

### 17.3 Clock boundary

Adapters may use a clock only as a construction/testing boundary:

- default: normalized UTC clock producing `YYYY-MM-DDTHH:MM:SS.mmmZ`
- caller-injected deterministic clock is allowed
- event identity and candidate digests do **not** depend on the ledger clock
- `accepted_at` and ledger/stream `created_at` are ledger-assigned observational
  fields as defined in §§6.2 and 9

---

## 18. Storage atomicity contract

**Atomicity**

- Single-event accept is all-or-nothing within `(ledger_id, stream_id)`.
- Concurrent appends of the same `event_id` in that stream yield exactly one of
  `accepted` / `duplicate` / `IDENTITY_CONFLICT` per distinct content.
- Crash MUST NOT yield a readable partial event.
- No multi-event transaction requirement in v0.1.

---

## 19. Versioning rules

- This contract is `state-ledger-envelope-v1`.
- The public package version for this sealed surface is `0.1.0`.
- Unknown fields → `MALFORMED`.
- Digest algorithm or identity material changes require a new schema id.
- Ledgers carry an explicit schema allowlist.
- Breaking public-behavior changes require a new major contract/schema version.

---

## 20. Conformance suite

Core conformance covers canonicalization, identity/digests, append lineage,
idempotency, import lineage gaps, parent errors, compound stream-address
isolation, limits, replay determinism, tips/children, concurrent same-id append,
crash atomicity, immutability, creation conflicts, unsupported replay modes,
missing ancestors targets, and deterministic errors.

Authorization hook behavior, application payload schemas, and projection
frameworks are excluded from core conformance.

---

## 21. Explicit non-goals

Networking, UI, orchestration, host-product integration, policy engines,
automatic reconciliation, projection/checkpoint frameworks, mandatory auth,
multi-stream transactions, encryption, migration tooling.

---

## 22. Sealed v0.1 implementation boundary

**In:** deterministic canonicalization + SHA-256; ledger + stream creation;
append with duplicate/conflict handling; immutable lookup; ListChildren; Tips;
replay modes; one in-memory adapter; one SQLite durable adapter; standalone
conformance tests.

**Out:** network servers, UI, orchestration, integration, policy engine,
auto-reconciliation, projection framework, mandatory auth.

---

## 23. Decision record (D1–D8)

| ID | Resolution |
| --- | --- |
| **D1** | Caller-supplied `stream_id`; unique per ledger; immutable; multi-stream per subject allowed. |
| **D2** | `metadata` ∈ `event_digest_material`; ∉ `event_id_material`. |
| **D3** | Max 16 parents. |
| **D4** | Any classification may parent any other; ledger records edges only. |
| **D5** | `sequence_token` = per-stream monotonic unsigned integer as base-10 string. |
| **D6** | Auth outside mandatory trust; optional hook allowed; `actor_id` is a claim. |
| **D7** | No reserved reconcile operation; no semantic parent restrictions. |
| **D8** | No `projection_marker`; projections remain external. |

**Namespace correction:** Every stream-addressed public operation uses
`(ledger_id, stream_id)`.
