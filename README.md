# AgOpenNexus Capability Contracts

Capability Contracts owns the shared AgOpenNexus capability registry, contract format and conservative profile matcher. Version 0.1.0 runs on Python 3.11+ using the standard library.

Board Index and Equipment Index consume pinned snapshots. Their catalogs own hardware facts, endpoint bindings, evidence and documentation. This repository owns capability ID meanings and reusable contract behavior. Capability IDs remain stable as catalogs add products and revisions.

## Contract model

`PI-IO-LINK` identifies the IO-Link master/device interface. Bindings specify the physical role, protocol revision, transmission type and operating profile. `process_cycle_time` uses time units and retains its published minimum or selected cycle semantics. Sensor response, fresh measurement update and delivered data age remain separate quantities. `SV-PRESSURE` identifies pressure measurement services across their selected electrical transports.

`SP-UNRESOLVED` preserves a physical contact whose usable function depends on unresolved documentation, reserved functions or unverified firmware. Its binding records the source labels and open questions. A supported active function requires its own sourced capability binding and complete operating profile.

A version 1 contract contains `offers`, `requests`, `operating_profiles` and `constraints`. Each claim supplies a unique `id`, exact registry `capability`, local `endpoint`, legacy `parameters`, `attributes`, explicit `metrics`, `evidence_status`, `source_ids` and `conditions`.

An operating profile supplies `id`, `label`, `offer_ids`, `request_ids`, `conditions`, `source_ids` and `evidence_status`. Its references describe the complete active interface. The matcher resolves claims exclusively from the selected profiles. Applications select a concrete UART or I2C configuration before matching a navigation request.

`constraints.exclusive_sets` contains records with `id`, `profile_ids` and positive integer `max_selected`. `constraints.shared_resources` contains `id`, `profile_ids`, `capacity`, `usage` and `unit`. The usage map supplies nonnegative consumption for every member. Usage adds across simultaneously selected profiles. Resource IDs and capacities apply within their enclosing contract.

All claim, profile and constraint IDs are unique within a contract. Endpoint strings are local identifiers. A consumer endpoint can have a different name from its provider endpoint.

Each metric has a unique `name` within its claim, `minimum`, `maximum`, `unit`, `mode`, `conditions` and `source_ids`. Both bounds must be present. Null leaves that side unspecified. `guaranteed` describes an offered operating interval, `configurable` describes available choices and `unknown` leaves the guarantee unresolved. Requests use the same representation for admissible intervals. A maximum-only data-age request can use a null minimum.

Legacy parameters retain `{name,value,unit,kind,conditions,source_ids}`. Values are finite numbers, ordered two-number ranges or null. Null requires an `unknown` kind, numeric values require a source and an unknown kind requires null. Voltage, current and duration name tokens retain their established unit checks. Parsing a parameter preserves its stated evidence and meaning. The matcher reports pending evaluation for claims carrying any legacy parameters.

## Stable Python API

Import `src/capability_contracts.py` directly or place `src` on `PYTHONPATH`.

- `load_registry(path)` reads and validates JSON and returns the registry. Invalid registry content raises `ValueError`. Filesystem errors propagate.
- `validate_registry(registry)` returns `{valid, errors}`.
- `validate_parameters(parameters, source_ids=None)` returns `{valid, errors}`. Supplying source IDs enforces source membership.
- `validate_contract(contract, registry, source_ids=None)` returns `{valid, errors}`. It checks registry membership, required fields, finite metric bounds, dimensions, ordered ranges, IDs, profile references, resource usage and source/evidence syntax.
- `validate_selection(contract, selected_profile_ids)` returns `{status, reasons}`, with status `valid` or `invalid`. Call contract validation first. Duplicate or unknown selected IDs fail. Empty selections are valid.
- `match_profiles(provider_contract, provider_profile_id, consumer_contract, consumer_profile_id, registry)` returns `{status, reasons, matches, evidence_status}`. Each match identifies its request and selected offer when available. Inputs are validated and remain unmodified.

`source_ids=None` leaves source-library membership to the caller. This supports catalogs whose evidence libraries live in another file. Source-reviewed claims and profiles require nonempty source references. Illustrative records can have empty references. Source IDs alone never establish an electrical guarantee.

Matching a source-reviewed metric also requires that metric's own source references. Missing metric references yield `unknown`. Claim references support the enclosing claim's provenance.

## Matching behavior

Matching proceeds from the selected provider profile's offers to every request in the selected consumer profile. Every request must be met by one complete offered claim. Multiple candidate claims are evaluated independently. Attributes require scalar equality or a requested string-list subset. A capability ID must match exactly. The matcher handles explicit metrics with the same name.

Repeated use of a selected offered claim across consumer requests yields `unknown` and requires explicit joint allocation evaluation. This includes requests that independently intersect different parts of one configurable rate interval. The runtime supplies no global allocation solver. Separate claims sharing an endpoint require externally reviewed concurrency semantics, expressed through complete profiles and conditions.

A guaranteed offered interval must lie within the requested admissible interval. A configurable interval contained within the requested interval is satisfied. An intersecting configurable interval yields `requires-configuration`. A disjoint configurable interval, unsupported attribute or known failed guarantee yields `incompatible`. Missing metrics, required offered bounds, unknown/candidate evidence and unresolved conditions yield `unknown`. A profile with no requests yields `unknown`.

Across required requests, a known incompatibility takes precedence, followed by unknown evidence, configuration requirements and satisfaction. Within alternative candidate claims, the matcher chooses satisfied, configurable, unknown and incompatible in that order. A result remains scoped to the selected contracts and explicit conditions.

Units normalize Hz/kHz, s/ms/us, A/mA, V/mV, rad/deg and bit/s/kbit/s/byte/s/B/s. Other units compare by exact spelling. Different dimensions yield an incompatible-unit result. Frequency, time and bandwidth bounds must be nonnegative. Voltage, current and angle bounds can be signed.

Canonical metric definitions require frequency units for `update_rate`, time units for `data_age` and `latency`, and bandwidth units for `bus_rate` and `bit_rate`. The registry's `metric_definitions` publishes these meanings. Runtime validation rejects attempts to redefine them. Extension definitions can add `{name, dimension}` records. Dimensions use the normalization names `frequency`, `time`, `bandwidth`, `current`, `voltage` and `angle`. An extension unit outside the conversion table uses its exact unit string as its dimension. An undeclared extension metric compares using the explicit units supplied by its claims. Catalogs should define shared extension metrics before relying on their names across repositories.

`evidence_status: illustrative` marks results derived from invented examples. `satisfied` in such a result describes that model only. Unknown/candidate evidence propagates `unknown`. Free-text conditions require external evaluation even when their wording matches. Real integration also requires review of electrical limits, legacy parameters, wiring, calibration, protocols and evidence. Provider requests and consumer offers can be checked by a separate reverse-direction call. Applications validate all simultaneous profile selections to check local shared resources and exclusivity before composing systems.

Metric intervals describe independent quantities. Coupled configuration choices require distinct complete operating profiles or external evaluation through `conditions`. The runtime performs no configuration, hardware I/O, network access or catalog mutation.

## Illustrative GPS example

The example provider is an invented receiver model. UART mode offers position, velocity and heading, a configurable 1–10 Hz update interval and a guaranteed data age of at most 80 ms. I2C mode offers position, 1–2 Hz updates and data age of at most 500 ms. Transport claims carry separate invented bus rates. Navigation modes are mutually exclusive. An additive processing budget also limits concurrent diagnostics.

The example consumer asks for UART position and velocity at 5–10 Hz with a maximum age of 0.1 s. UART mode requires configuration. I2C mode is incompatible. All example numbers and message sets are explicitly illustrative, with no asserted GPS hardware specification.

```sh
python src/capability_contracts.py registry
python src/capability_contracts.py validate examples/illustrative-gps-provider.json
python src/capability_contracts.py selection examples/illustrative-gps-provider.json uart-mode diagnostics
python src/capability_contracts.py match examples/illustrative-gps-provider.json uart-mode examples/illustrative-guidance-consumer.json guidance
python -m unittest discover -s tests -v
```

The CLI prints JSON. Successful validation, valid selection, satisfied matches and configuration requirements exit 0. Invalid, incompatible and unknown outcomes exit 1. The selection example intentionally exceeds its resource budget.

## Distribution and provenance

`distribution.json` lists the registry, runtime, schemas and version file for snapshot consumers. A consumer lock should record the shared repository URL, exact Git commit, version and SHA-256 for each copied file. Updating a snapshot requires reviewing registry and runtime changes together and rerunning the consumer's validation. Index-specific compatibility wrappers can preserve existing entry points.

The initial registry was extracted from AgOpenNexus Board Index commit `cd1cdb84a3a0789777d588154db43482f97bd9cb`. Existing IDs, labels, categories and policy remain intact. Added protocol/service IDs are `PI-UART`, `PI-I2C`, `SV-NAVIGATION`, `SV-WHEEL-ANGLE`, `SV-FLOW-RATE` and `SV-ROTARY-POSITION`. Service claims require their own endpoint, limits, qualifiers and evidence. Electrical pin-role capabilities retain their original meanings.

JSON Schema files use draft 2020-12 and allow additive fields. Runtime checks add cross-reference, finite-number, evidence and semantic constraints. Standard-library tests exercise the schema vocabulary used here and validate the examples through the runtime. CI runs those tests and CLI entry points. The schema identifiers provide stable names, with local schema files included in every distribution.

The repository retains the extracted source's license and notices in `LICENSE` and `LICENSES`.

---

<sub>Supported by FortneyMFG</sub>
