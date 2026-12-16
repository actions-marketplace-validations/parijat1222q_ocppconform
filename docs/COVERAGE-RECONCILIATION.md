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
| Cases this suite implements | 424 | 569 |
| Part 6 cases not implemented | 0 | 9 |

## Why 407 and 424 are both right

The Part 5 matrix assigns 407 distinct charge-point cases to the certification
profiles; the other 17 Part 6 cases are in no profile, so no certification run
ever executes them. `COVERAGE-PART5.md` counts the matrix, which is why it can
say every mandatory and every conditional case in a profile is implemented while
Part 6 still has cases the suite does not carry. For 2.0.1 those two statements
are both true and this table is the reconciliation.

2.0.1 has no charge-point case left unimplemented. For 2.1 the split is not yet
closed: 9 cases are missing and all of them are inside the matrix as conditional
cases. The
2.1 conditional figure in `COVERAGE-PART5-21.md` is therefore a real gap, not a
scoping difference.

## 2.0.1 Edition 4

Every charge-point case the document defines is implemented: 424 of 424, and the
407 the Part 5 matrix assigns are among them.

## The 9 missing in 2.1 Edition 2

Every one of them is a conditional case inside the Part 5 matrix, so the 2.1
conditional figure in `COVERAGE-PART5-21.md` is a real gap rather than a scoping
difference:

| Case | What it checks |
| --- | --- |
| TC_C_103 | Local start transaction - authorization cache |
| TC_M_100 | ISO 15118 - certificate chain, contract certificate |
| TC_M_101 | ISO 15118 - certificate chain, contract certificate, second case |
| TC_N_109 | Periodic event stream - NotifyPeriodicEventStream and AdjustPeriodicEventStream |
| TC_Q_119 | Local V2X control - charging profile validations |
| TC_Q_120 | Local V2X control - AFRR support |
| TC_Q_122 | Local V2X control for load balancing - threshold validations |
| TC_Q_123 | Local V2X control for load balancing - not supported |
| TC_Q_130 | V2X authorization with ISO 15118 service renegotiation - needs rejected |

## What the suite does not claim

It does not claim that any product conforms. Every number here is about cases,
not about a charge point. The cases run against the suite's own reference
station and against a charge point that dials in; a green run says the suite's
checks hold for that station, nothing more.
