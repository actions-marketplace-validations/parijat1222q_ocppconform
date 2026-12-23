# OCMF fixtures

- `conformance-suite.json` - the conformance vectors from
  [hupe1980/ocmf](https://github.com/hupe1980/ocmf) (`conformance/suite.json`), Apache-2.0.
  163 cases: each one carries an OCMF record, the SPKI public key that belongs to it, and the
  verdict a conforming verifier should reach (`verifies` true, false, or null when the suite
  leaves the case open), plus the deviations the record carries.
- `station-key.pem`, `station-key.pub.der` - a P-256 key generated for this suite with
  `openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256`. The reference station
  signs its `signedMeterValue` records with it (see `ocppconform/ocmf_station.py`). A test
  key: it protects nothing, and nothing outside the suite should use it.
