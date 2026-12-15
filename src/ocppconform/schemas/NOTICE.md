# OCPP 2.0.1 message schemas

These 128 JSON files are the OCPP 2.0.1 message schemas as published with the
specification. They are vendored unmodified so the suite can validate payloads
without a network call or a schema-registry dependency.

- Source: the OCPP 2.0.1 JSON schema set, retrieved 2026-12-15 from the
  `mobilityhouse/ocpp` mirror (`ocpp/v201/schemas/`), which republishes the
  files from the OCPP 2.0.1 specification package.
- Each file carries `"comment": "OCPP 2.0.1 FINAL"` and draft-06 `$schema`.
- The OCPP specification is published by the Open Charge Alliance under
  CC BY-ND 4.0. The files are redistributed here unmodified, with attribution,
  for validation only. They are not part of any published product.

`ocppconform.schema.SchemaStore` implements the small draft-06 subset these
documents use: `type`, `required`, `properties`, `additionalProperties`,
`items`, `minItems`, `maxItems`, `enum`, `minLength`, `maxLength`, `minimum`,
`maximum` and local `$ref`.
