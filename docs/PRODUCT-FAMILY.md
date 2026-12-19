# A product family declaration

OCA lets a vendor add a product to a certified family without a full run for every member:
one representative product is tested, and the other members are covered by a declaration
(Test Procedure v3.2.1, sections 7.4 and 8.4). The OCA's own document is generated and
signed by its tool after a laboratory run. `ocppconform declare` writes the same kind of
statement from a run this suite made, and refuses to look like more than it is.

## What it needs

Two things, plus the report:

```bash
# 1. a passing, signed run, scoped to the declaration the family claims
ocppconform run --pics OCPP-2.0.1-PICS-CS.xlsx --out reports/ac7 --sign-key mykey.hex

# 2. the family, in a file, because per-member data does not belong on a command line
cat family.json
{
  "family": "AC Home",
  "representative": "AC-7",
  "members": [
    {"model": "AC-7", "firmware_version": "1.4.2"},
    {"model": "AC-11"},
    {"model": "AC-22", "firmware_version": "1.4.2"}
  ]
}

# 3. the declaration, signed with the same key as the report
ocppconform declare --family family.json --report reports/ac7 --pics OCPP-2.0.1-PICS-CS.xlsx --sign-key mykey.hex
ocppconform verify reports/ac7
```

It writes `suite-declaration.json` and `suite-declaration.md` into the report directory.

## What it records

Everything a reader needs a year later to know what produced it: the suite version and the
commit it was built from, the protocol and the Part 6 document, the schema set the run
validated against, the capability declaration's SHA-256, the report's SHA-256 and the key
fingerprint that signed it, the run's dates and mode, and the case counts. The declaration is
signed with the same Ed25519 key as the report, and `ocppconform verify` checks both.

## What it refuses

Four conditions, each refused with one sentence rather than a warning, because a declaration
that quietly described a run it does not rest on would be worse than no document:

- **A red run.** Any failing or error case stops it: a declaration covers a run where every
  case passed.
- **A different capability declaration.** If the digest of the PICS you hand it is not the
  digest of the PICS the run was scoped to, it stops. A run with no PICS at all cannot back a
  family declaration, because there is nothing to compare.
- **A representative that is not a member.** The tested product has to be one of the members,
  marked as the representative.
- **A signed declaration over an unsigned report.** If you ask for a signature and the report
  has no `suite.sig.json`, it stops: the declaration would rest on a report nobody can check.

## What it cannot say

The same four sentences go into the JSON and the Markdown, so a reader of either gets the
same limits:

- This is not an OCA Vendor Declaration of Conformance, it carries no OCA signature, and no
  laboratory has seen it.
- It contains no performance measurement. The six performance parameters are excluded from a
  vendor declaration and are measured by a laboratory on the representative product.
- It does not certify any product. It is not evidence that a family member which was not
  tested conforms to OCPP, and it does not replace a laboratory run.
- The representative product was tested by this suite against the cases the capability
  declaration selects, on one machine, in one run, on the date recorded in it.

That is the whole claim. A declaration from this suite is a statement about what one run
covered and what it did not, signed so that it cannot be edited without that showing. It is
not a certificate, and it is not a substitute for the laboratory that issues one.
