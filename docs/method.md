# From a stream to a claim

## Recording

The proxy starts one child with an argument vector and two one-way byte pumps. It copies each read into a bounded queue before writing those bytes to the other side. Only the observer parses JSON and owns the SQLite writer. A slow reader can still apply normal operating-system pipe backpressure.

| Limit | Behavior |
| --- | --- |
| 16 KiB per chunk, 128 queued chunks | At most 2 MiB of queued payload. Overflow seals the observed prefix and counts further dropped chunks and bytes. Traffic continues. |
| 1 MiB per frame per direction | Discard the oversized frame up to its newline, then resynchronize. Malformed, truncated and oversized frames mark coverage incomplete. |
| 1,024 pending client RPCs | On overflow or an ambiguous duplicate ID, stop correlating that connection. |
| Integer or string request ID | Strings are limited to 256 characters. Integer zero and string zero remain distinct. IDs stay in memory. |
| Two-second observer shutdown wait | If the writer cannot finish, warn and exit. The connection starts incomplete and only becomes complete after a clean drain. |

The observer follows [MCP stdio framing](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) and tracks client `tools/call` requests. It ignores client responses to server requests and honors [client cancellation notifications](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation). JSON-RPC errors and explicit `result.isError: true` have separate statuses. A text mention of an exception in a successful call does not change its status. A conservative allowlist maps structured codes and recognizable exception names to categories.

Operation identity is a 128-bit keyed BLAKE2b digest of the tool and canonical JSON arguments, with a fresh random key per connection. Object keys are sorted recursively. Array order matters. Omitted arguments become an empty object. Keys never reach disk. Equal operations across connections cannot be inferred from these IDs.

SQLite schema version 1 uses foreign keys and WAL. An immediate transaction checks the run and links each connection. Another checks for open connections before accepting a declaration. The observer uses normal WAL synchronization to reduce write latency. A power failure may lose recent writes. An unavailable database can leave an incomplete row or no row at all. Inspect stderr and capture coverage before drawing conclusions. A crash or an interrupted child does not produce a complete capture by default.

## Episodes

A failed operation opens one episode. A later matching attempt counts as a retry only when the attempts are ordered without overlap. Intervening tools are allowed. A matching successful response closes the episode. A new error family during an episode stays in the attempt evidence. The opening family defines the pattern. Three consecutive failures of that operation flag a possible loop once per episode.

An overlapping attempt of the same operation, a missing response, a cancellation during recovery, or incomplete coverage makes recovery uncertain. Ordered predecessor claims require the immediately preceding tool request in that connection to have finished before the next request. Earlier overlapping work prevents a claim. There is no inferred order across servers. Wall-clock times use Unix nanoseconds. Within-connection ordering and latency use monotonic nanoseconds at observed frame completion.

Pattern identity uses server label, tool name and opening error family. A usable redacted summary can identify an otherwise unclassified error. Unknown identities are isolated with an internal reference beginning with `@`. Unnamed connections never support cross-server conclusions. The default report examines the latest 200 closed runs and 200 closed standalone connections separately, reporting the counts of older, open and unobserved units. Increase `--last` for a larger window.

A unit is unresolved if any of its episodes for the pattern is definitely unresolved. Otherwise uncertainty takes priority over recovery. A recovered unit must have recovered every episode of that pattern. Each affected unit counts once per pattern. Patterns may overlap. Ordered action support counts distinct units containing the entire observed sequence, with ties shown. An earlier action can suggest an experiment but does not establish causation.

## JSON schema 1

All reports include `schema_version` and `view`. UTC display times are derived from the integer nanoseconds. A missing optional field is represented by JSON null where applicable. A tool's null summary means omitted. A literal `no arguments` in redacted mode signifies an empty argument object.

| Command | Fields to inspect |
| --- | --- |
| `list` | `items` contains each unit's scope, coverage, duration, model, outcome, call and error counts. |
| `show` | `unit.connections[].calls[]` has sequence, timestamps, latency and statuses. `episodes` points to the matching attempts and adjacent actions. |
| `mine` | `scopes[]` separates runs and standalone connections. Each `patterns[].evidence[]` identifies unit, connection, opening call and attempts. `before_failure` and `before_success` include support, denominator and tied actions with supporting IDs. |
| `compare` | `comparison.pairs` gives case, setup, model, both IDs, outcomes and change. `excluded` follows version order. `patterns[].evidence` contains opening call references for both sides. |
| `demo` | `analysis` and `comparison` use synthetic records. `--show` returns a synthetic `show` view. |

Comparison includes every eligible run for the two versions, including those with zero observed errors. An incomplete match key excludes that run. A repeated key excludes all duplicates and any ambiguous peer. An unmatched key or an ineligible peer also excludes the available counterpart. Open, unobserved, incomplete and unknown-outcome runs cannot establish a pair.

Failed-task change is the difference in failure fractions multiplied by 100. Mean retries uses all matched tasks. Recovery is counted per affected run and pattern, divided by recovered plus unresolved. A zero denominator yields no estimate. Unknown recovery counts remain separate. Isolated identities cannot establish a cross-run change. Do not treat a small descriptive difference as proof of a prompt effect.
