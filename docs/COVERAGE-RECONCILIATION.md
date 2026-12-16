# What the suite covers, and what it does not

This note reconciles three numbers that are easy to confuse: the cases a Part 6
document contains, the cases the Part 5 certification matrix assigns to a
charge point, and the cases this suite implements. Every number below was
counted from the documents and from the suite's own registry, and the lists of
ids are exact.

## The counts

| | 2.0.1 Edition 4 | 2.1 Edition 2 |
| --- | --- | --- |
| Part 6 charge-point cases (headings ending `_CS`) | 424 | 578 |
| Distinct charge-point cases in the Part 5 matrix | 407 | 562 |
| Cases this suite implements | 425 | 578 |
| Part 6 cases not implemented | 0 | 0 |

The 425 is 424 Edition 4 cases plus `TC_B_08_CS`, which is a charge-point case in
the 2023-06-30 list at table 25 and has no Edition 4 counterpart: Edition 4 puts
a CSMS-side case, `TC_B_08_CSMS`, at that table number. Both lines are complete
for their own edition.

## Why 407 and 424 are both right

The Part 5 matrix assigns 407 distinct charge-point cases to the certification
profiles; the other 17 Part 6 cases are in no profile, so no certification run
ever executes them. `COVERAGE-PART5.md` counts the matrix, which is why it can
say every mandatory and every conditional case in a profile is implemented while
Part 6 still has cases the suite does not carry. For 2.0.1 those two statements
are both true and this table is the reconciliation.

Neither document has a charge-point case left unimplemented: 424 of 424 for
2.0.1 Edition 4 and 578 of 578 for 2.1 Edition 2. The figures in
`COVERAGE-PART5.md` and `COVERAGE-PART5-21.md` count the matrix instead, so they
are lower than the Part 6 totals by the cases no profile runs.

## 2.0.1 Edition 4

Every charge-point case the document defines is implemented: 424 of 424, and the
407 the Part 5 matrix assigns are among them.

## 2.1 Edition 2

Every charge-point case the document defines is implemented: 578 of 578, and the
562 the Part 5 matrix assigns are among them.

## What the suite does not claim

It does not claim that any product conforms. Every number here is about cases,
not about a charge point. The cases run against the suite's own reference
station and against a charge point that dials in; a green run says the suite's
checks hold for that station, nothing more.
