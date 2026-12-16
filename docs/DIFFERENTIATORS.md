# What this suite does that the neighbours do not

Every claim below is tied to a source that shows the gap, and to the part of this
repository that answers it. Where the source is a person's own words, it is
summarised and linked, not copied.

## What the neighbours are

| Project | Side under test | Shape | What it costs to run |
| --- | --- | --- | --- |
| [tzi-OCTT](https://github.com/tzi-app/tzi-OCTT) | CSMS | pytest suite driving mock charge points | needs a trigger API in your CSMS |
| [open-ocpp-tck](https://github.com/juherr/open-ocpp-tck) | CSMS | Gherkin scenarios over a pinned simulator container | needs Docker and a simulator image |
| [OCTT Suite](https://openchargealliance.org/test-tool/) | either | hosted, web interface, subscription | an account; the full set is a paid subscription, a free Starter tier covers core cases |
| this suite | charge point | local cases against a mock CSMS, or against a station that dials in | `pip install`, no account, no network |

The two open-source projects are CSMS-side. open-ocpp-tck says so in its own
issue tracker: the charge-point side is filed as work that does not exist yet,
for example in [#134](https://github.com/juherr/open-ocpp-tck/issues/134), where
the missing OCPP 1.6 security cases are described as station-side cases the
repository cannot run. Its README also records 58 open issues against 80
scenarios, which is the honest state of a young project rather than a criticism.

## The pain, in the words of the people who have it

- A developer asking whether conformance tooling is worth building puts the
  obstacle plainly: OCTT is "a solution that costs 15k euros so seems steep"
  ([r/ocpp, September 2025](https://www.reddit.com/r/ocpp/comments/1notckh/any_ocpp_conformancecompliance_test_tools/)).
  The advice in the same thread is to point a CSMS at a station and follow the
  test steps by hand. That is the work this suite automates.
- The standards body names the failure class: the Open Charge Alliance's
  [Migrating Charging Stations](https://openchargealliance.org/wp-content/uploads/2025/11/migrating_charging_stations-v10-1.pdf)
  whitepaper reports that differing interpretations of the same OCPP text are one
  of the most prevalent migration problems, and its remedy is certification of
  both sides.
- The documents themselves move under a team's feet. Between the 2.0.1 Part 6
  document of 2023-06-30 and Edition 4 of 2025-12-03 the charge-point list grew
  from 230 cases to 423 (424 before Errata 2026-11 removed one). Between the 2025-04 and 2025-09 OCPP 1.6 test case
  documents five case ids were split into ten, and the 2026-02 edition keeps all 184 headings and
  all 107 charge-point ids of 2025-09 while changing the text of four of them. A suite that does not say which
  edition it reconciles to cannot be compared with anything.

## The differentiators

**1. It tests the charge point, not the CSMS.** The open-source tooling tests the
backend. A station vendor's product is the other side of the wire, and that is
the side this suite drives. Evidence of the gap:
[tzi-OCTT](https://github.com/tzi-app/tzi-OCTT) describes itself as a CSMS test
suite; open-ocpp-tck's
[#134](https://github.com/juherr/open-ocpp-tck/issues/134) files the station side
as unbuilt. What this repository does: `ocppconform run` starts a mock CSMS and
asserts on the frames the station sends, case by case.

**2. It runs where the code is, with no account.** No hosted service, no trigger
API to add to someone else's CSMS, no container to pull: `pip install` and a
command. The OCTT Suite is
[hosted and sold as a subscription](https://openchargealliance.org/test-tool/),
which is the right shape for a certification run and the wrong shape for a
developer at 2am or for a pipeline on every commit. This suite runs the whole
1.6 list in about 35 seconds and the 570 runnable 2.1 cases in about 90 seconds
at `--concurrency 8` on one machine; the seven 2.1 cases that need minutes of
real charging time are named in the README rather than counted.

**3. Every case owns a fault that must fail its own named check.** A conformance
suite can pass for the wrong reason: an assertion that would hold even if the
station were broken. Each case here declares one fault, and
`ocppconform fault-matrix` runs the case with that fault and requires the named
check to fail. A case whose fault is not caught is reported by name. Nothing in
the neighbours' documentation makes this claim, and the technique is the one
mutation testing uses to find assertions that cannot fail. The rule is enforced
for all three documents at once by `tests/test_fault_coverage.py`: no case may
register without a fault, and every fault must name its own case and its own
check.

The claim has been run, not just argued. `ocppconform fault-matrix --scope expected`
reports every fault caught and none missed:

| Document | Faults caught | Not run |
| --- | --- | --- |
| 1.6 OCTT 2026-02 | 107 of 107 | - |
| 2.0.1 Part 6 Edition 4 | 424 of 424 | - |
| 2.1 Part 6 Edition 2 | 570 of 577 | 7 |

All three rows were measured on this tree. The 2.1 matrix does not complete inside
a single command here, so it was run in seven passes by block and the passes add
up: A-B 78, C-D 84, E 61, F-M 195, N-P 97, Q-S 35, I 20 - 570 fault runs, all
caught - with the seven faults belonging to the cases that need minutes of real
charging time left out and counted in the "not run" column rather than passed.

The seven 2.1 entries not run are the cases that need real charging time:
C_121, C_122, I_116, I_118, I_119, I_120 and I_121. They are named here rather
than counted as passed, and the matrix can leave them out by name
(`--skip-fault`) so the rest of the document can still be verified in one go.
The commands that produce the table:

```
ocppconform fault-matrix --protocol 1.6   --scope expected
ocppconform fault-matrix --protocol 2.0.1 --scope expected
ocppconform fault-matrix --protocol 2.1   --scope expected \
    --skip-fault tariff_change_not_applied_21 --skip-fault final_cost_details_missing_21 \
    --skip-fault incremental_authorization_ignored_21 --skip-fault cost_limit_not_enforced_21 \
    --skip-fault condition_ignored_when_pricing_21 --skip-fault reservation_cost_ignored_21 \
    --skip-fault min_max_cost_ignored_21
```

The 2.1 matrix was run in chunks with `--only-case` to fit the command window
used for this work; the counts above are the sum of those runs. A fault carries
the protocol it was registered for, so a matrix for one document never runs
another document's fault against the case that shares its id.

**4. Coverage is reconciled by case id, against a named edition.** Not a count of
tests written, but the document's own list, joined on the id, with the
certification matrix set beside it: 1.6 OCTT 2026-02 at 107 of 107, 2.0.1 Part 6
Edition 4 at 423 of 423, 2.1 Part 6 Edition 2 at 577 of 577, and the Part 5
matrix assigning 407 and 560 of those. `docs/COVERAGE-RECONCILIATION.md` shows
the three numbers side by side, so a reader can tell a scoping difference from a
missing case. The edition churn above is why this matters. Every run report
carries the same block in the same shape whichever document it ran
(`document`, `source`, `counts`, and the case rows), so a pipeline can gate on
the reconciliation rather than on a test count: `ci --require-coverage` exits 3
and names the missing ids, and a scoped run cannot turn the gate off. The same
report carries the Part 5 view per certification profile: for each profile, the
mandatory and conditional cases, how many the suite implements, and how many this
run passed.

**5. It states what it does not claim.** The suite never says a product conforms.
Certification is a laboratory process run by the
[Open Charge Alliance](https://openchargealliance.org/certificationocpp/certification-ocpp-2-0-1/);
a green run here says the suite's checks hold for the station that ran, and
`docs/COVERAGE-RECONCILIATION.md` ends with that sentence rather than burying it.

**6. A red case says what it found and which message to look at.** A suite that
reports "FAIL" leaves the work of finding the problem to whoever reads it. Every
failure here carries the assertion that failed, the value it actually found, the
last request the charge point sent while that check ran, and the Part 6 table it
comes from, in the JSON report and in a table at the top of the HTML report. A
station engineer starts from the message, not from a stack trace.

## What is not a differentiator

Speed of the suite, the number of assertions, and the language it is written in
are not advantages over anyone: they are the price of entry. The fault-per-case
rule and the reconciliation by id are the two claims worth arguing about, and
both are checkable from this repository alone.
