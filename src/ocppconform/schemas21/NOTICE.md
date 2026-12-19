# OCPP 2.1 message schemas

These 181 JSON files are the OCPP 2.1 message schemas as published with the
specification. They are vendored unmodified so the suite can validate 2.1 payloads
without a network call or a schema-registry dependency.

- Source: the OCPP 2.1 JSON schema set, retrieved 2026-12-19 from the
  `mobilityhouse/ocpp` mirror (`ocpp/v21/schemas/`) at commit
  `b141ce5e6ab8cac949f2304238d29805ed110e87`, which republishes the files from the
  OCPP 2.1 specification package. The 2.0.1 set in `../schemas/` came from the same
  project, so both sets have the same provenance path.
- Cross-check: all 181 files were compared byte for byte against an independent
  mirror, `tommymalmqvist/rust-ocpp` (`src/tests/schema_validation/schemas/v2.1/`)
  at commit `556f36fe96c8ebbac885b5098be6cb04df707c62`. All 181 are identical, so the
  files are not one project's edit of the specification.
- Each file carries `"$schema": "http://json-schema.org/draft-06/schema#"` and an
  `$id` of the form `urn:OCPP:Cp:2:2025:1:<Message>`, and states the OCA copyright
  and CC BY-ND 4.0 licence in its `comment`.
- 90 actions: 64 carried from 2.0.1 and 26 new in 2.1. Each action has a Request and
  a Response file, except `NotifyPeriodicEventStream`, which is a one-way message and
  ships as a single payload schema. 90 + 90 + 1 = 181.
- The OCPP specification is published by the Open Charge Alliance under CC BY-ND 4.0.
  The files are redistributed here unmodified, with attribution, for validation only.
  They are not part of any published product.

`ocppconform.schema.SchemaStore` implements the small draft-06 subset these documents
use: `type`, `required`, `properties`, `additionalProperties`, `items`, `minItems`,
`maxItems`, `enum`, `minLength`, `maxLength`, `minimum`, `maximum`, `format`
(`date-time`), the combinators `allOf`, `anyOf`, `oneOf`, `not`, `if`/`then`/`else`,
and local `$ref`. A keyword these files do not use is not implemented, and
`tests/test_schemas21.py` fails if a vendored file starts using one.

The set is checked by `tests/test_schemas21.py` against `part21_actions.json`: every
action in the 2.1 document has its files here, and there are no files for actions the
document does not have.
