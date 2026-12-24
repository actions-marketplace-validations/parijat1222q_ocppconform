# OCPP 1.6J message schemas

These 56 JSON files are the OCPP 1.6J message schemas as the Open Charge Alliance
publishes them, vendored unmodified so the suite can validate 1.6 payloads without a
network call or a schema-registry dependency.

- Source: `OCPP_1.6_documentation.zip`, folder `OCPP_1.6_documentation/schemas/json/`,
  as republished unmodified by the `@ocpptools/schemas` package, version 0.1.0
  (<https://registry.npmjs.org/@ocpptools/schemas>), retrieved 2026-12-23. That package's
  `SOURCES.md` records the OCA download URL and the SHA-256 of the official package.
- 55 files carry the December 2019 stamp; `StopTransaction.json` carries April 2025 (the
  2025-04 errata). All are JSON Schema draft-04.
- Licence: CC BY-ND 4.0. The files are redistributed unmodified, with attribution, for
  validation only. They are not part of any published product.
- 1.6 names a schema after the action with no `Request` suffix: `Authorize.json` is the
  request payload and `AuthorizeResponse.json` the answer.

`ocppconform.schema.SchemaStore` validates against these with the same draft-04/06 subset
it uses for 2.0.1 and 2.1: `type`, `required`, `properties`, `additionalProperties`,
`items`, `minItems`, `maxItems`, `enum`, `minLength`, `maxLength`, `minimum`, `maximum`,
the combinators and local `$ref`.

## The security extension's messages are not in that package

The 56 vendored files are the base 1.6J document. The OCPP 1.6 security extension (the
whitepaper) defines messages the base document does not: CertificateSigned,
InstallCertificate, GetInstalledCertificateIds, DeleteCertificate, GetLog, LogStatusNotification
and their responses. The package above carries no 1.6 schemas for them - its GetLog and
CertificateSigned files are the 2.0.1 ones - so twelve files here are **not vendored**: they were
written for this suite from the whitepaper's message definitions, and their `id` says
`urn:ocppconform:1.6security:2020:12:` rather than the OCA's `urn:OCPP:` to make that plain.
They validate the payload shapes those five cases send and receive; they are not a copy of any
published file, and the base 56 are still byte-for-byte the package's.
