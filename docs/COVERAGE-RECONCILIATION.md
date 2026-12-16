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
| Cases this suite implements | 407 | 556 |
| Part 6 cases not implemented | 17 | 22 |

## Why 407 and 424 are both right

The Part 5 matrix assigns 407 distinct charge-point cases to the certification
profiles; the other 17 Part 6 cases are in no profile, so no certification run
ever executes them. `COVERAGE-PART5.md` counts the matrix, which is why it can
say every mandatory and every conditional case in a profile is implemented while
Part 6 still has cases the suite does not carry. For 2.0.1 those two statements
are both true and this table is the reconciliation.

For 2.1 the same split exists, but it is not yet closed: 13 of the 22 missing
cases are outside the matrix, and 9 are inside it as conditional cases. The
2.1 conditional figure in `COVERAGE-PART5-21.md` is therefore a real gap, not a
scoping difference.

## The 17 missing in 2.0.1 Edition 4

None of these appears in the Part 5 matrix. All are charge-point cases, so they
are Part 6 work rather than CSMS work:

| Case | What it checks |
| --- | --- |
| TC_B_19 | Get Custom Report - unknown component criteria |
| TC_C_14 | Authorization cache - GroupId equal to the idToken |
| TC_C_100 | Local start transaction, authorization first - cable plugin timeout |
| TC_C_127 | Ad hoc payment by QR code - no URL parameters |
| TC_G_20 | Connector status notification - lock failure |
| TC_K_15 | Set Charging Profile - not supported |
| TC_K_52 | EMS control - set or update an external charging limit, not on a transaction |
| TC_N_04 | Get Monitoring Report - unknown component criteria |
| TC_N_07 | Set Monitoring Base - unknown base type |
| TC_N_29 | Get Customer Information - not accepted |
| TC_N_33 | Clear Customer Information - invalid |
| TC_N_34 | Retrieve Log Information - rejected |
| TC_N_38 | Set Variable Monitoring - unsupported monitor type |
| TC_N_61 | Alert event - variable monitoring on a numeric variable |
| TC_O_18 | Set Display Message - NotSupportedState |
| TC_O_39 | Set Display Message - state Faulted |
| TC_P_04 | Able to receive customData - charging profile |

## The 22 missing in 2.1 Edition 2

The same 13 cases as above, plus:

| Case | What it checks | In the matrix |
| --- | --- | --- |
| TC_C_103 | Local start transaction - authorization cache | conditional |
| TC_M_100 | ISO 15118 - certificate chain, contract certificate | conditional |
| TC_M_101 | ISO 15118 - certificate chain, contract certificate, second case | conditional |
| TC_N_109 | Periodic event stream - NotifyPeriodicEventStream and AdjustPeriodicEventStream | conditional |
| TC_Q_119 | Local V2X control - charging profile validations | conditional |
| TC_Q_120 | Local V2X control - AFRR support | conditional |
| TC_Q_122 | Local V2X control for load balancing - threshold validations | conditional |
| TC_Q_123 | Local V2X control for load balancing - not supported | conditional |
| TC_Q_130 | V2X authorization with ISO 15118 service renegotiation - needs rejected | conditional |

## What the suite does not claim

It does not claim that any product conforms. Every number here is about cases,
not about a charge point. The cases run against the suite's own reference
station and against a charge point that dials in; a green run says the suite's
checks hold for that station, nothing more.
