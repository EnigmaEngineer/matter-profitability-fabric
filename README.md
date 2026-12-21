# Matter profitability and ethical walls on Microsoft Fabric

**The firm data is synthetic. The legal taxonomy is real.** There is no public law firm
data, so `matterfab/generator.py` makes a firm of 31 timekeepers. It gives them rate
history and time entries along with the bills and payments that follow. Practice areas and matter types map onto SALI LMSS, the
public legal matter taxonomy, fetched at a pinned commit and checked by hash.

The goal is realization and collection reporting by matter and practice and timekeeper,
with ethical walls enforced in the semantic model rather than in the app in front of it.

```
python scripts/fetch_lmss.py && python scripts/generate_exports.py && python -m pytest -q
```

## What exists so far

```
 SALI LMSS (GitHub, pinned commit)        generator, seed 7
          |                                      |
   scripts/fetch_lmss.py                 scripts/generate_exports.py
   sha256 check, 17 MB                           |
          |                          +-----------+------------+
   data/lmss/lmss-subset.json        |                        |
   Area of Law + Service only    sftp/*.csv               rest/*/page-*.json
          |                      dollars as text          integer cents, cursor paged
   config/practice_map.json      timekeepers rates        invoices with line write downs
   11 firm codes to 22 classes   matters walls entries    payments
          |                                |
          +--------> measurements/exports-<date>.json <------+
                     hashes, counts, totals. README figures render from it.

 infra/   Fabric capacity, workspace with Git integration, budget alert.
          Validated and tested with mocked providers. Not applied.
```

## Figures

Rendered from the newest record by `scripts/render_figures.py`. A test renders it again
and compares line for line.

<!-- figures:start -->
```
from measurements/exports-2026-12-21.json

LMSS at 3f9ac0c9357b, real
  Area of Law    161 classes   31 top level   18 with two or more parents
  Service        327 classes    5 top level   26 with two or more parents
  practice codes mapped 11

exports as of 2026-11-30, synthetic, seed 7
  timekeepers 31  clients 14  matters 44  walls 5
  time entries 7999  invoices 707  payments 804
  worked USD       19,087,316.00   at the rate stamped when recorded
  billed USD       15,719,492.80
  collected USD    12,503,473.14
```
<!-- figures:end -->

The money totals describe the generator's parameters and nothing else. Realization on
this data is whatever the write down and payment draws were told to produce.

## The taxonomy is a graph

LMSS is published as OWL. Inside the two branches used here there are 44 classes with
more than one parent. `Settlement, Demand, and Collection Practice` sits under both the
bankruptcy practice and Dispute Service, for example. A mapping check that follows only the first
parent would call a valid class unmapped. `Taxonomy.ancestors` walks every parent, and
a test removes the first parent of a two parent class to prove the second one is read.

The map stores the label beside every IRI. LMSS IRIs are random strings, so a typo lands
on nothing and is easy to catch. A pasted IRI from the wrong row is the dangerous case,
because it resolves to a real class in the right branch. Only the label comparison
catches it.

## Two export shapes

The practice management side arrives as CSV over SFTP with dollars as decimal text. The
billing side arrives from a REST API as JSON with integer cents. They disagree on purpose,
because conforming them is the silver layer's job. A test already joins invoice lines to
time entries across the two shapes and requires the amounts to agree to the cent.

Each time entry carries the rate the system knew when the entry was recorded. Partner
rates for 2026 were keyed in on 16 February, so January time recorded before then carries
the 2025 rate. That is what a real export looks like. Valuing hours at the rate in force
on the day they were worked belongs in gold, where the timekeeper dimension is type 2.

## Infrastructure

`infra/` declares a resource group and an F2 Fabric capacity. An existing capacity can be
named instead. On top of that sit a workspace with a system assigned identity and Git
integration for it. A monthly budget alerts at half of actual spend and at the full
forecast.

The Fabric provider's schema marks `organization_name` and `owner_name` both optional and
leaves which one is required to prose in each attribute's description. The same goes for
`connection_id`. Those rules are written into the validation on `var.git`, and
`infra/tests/git_rules.tftest.hcl` plans against mocked providers to prove each bad
combination is refused. `terraform validate` alone never evaluates a variable's value.

The workspace wants a Fabric capacity GUID. `azurerm_fabric_capacity` returns an ARM
resource path. The configuration looks the GUID up by name through the Fabric provider.

## Known limitations

- Nothing in `infra/` has been applied. There is no Azure subscription or CI identity yet,
  so `.github/workflows/infra.yml` fails at login by design. A service principal also needs
  the Fabric tenant setting that lets it call Fabric APIs, which is a portal toggle.
- Git integration defaults to Azure DevOps with automatic credentials. Whether automatic
  credentials work when the caller is a service principal is not verified here.
- The generator draws every number from one seed. Its realization and collection rates
  are inputs and say nothing about real firms.
- Five walls is a small set. The security matrix will need more cases than this.
