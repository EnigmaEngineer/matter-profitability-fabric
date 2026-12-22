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

The silver tests start a local Spark and need Java 11 or 17. The whole suite takes a few
minutes because of them.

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

 fabric/pl_land_bronze     SFTP files and API pages to Files/bronze, one folder per
                           source and entity and load date. Bytes as received.
          |
 fabric/nb_silver          calls matterfab/silver.py, then reconciles
          |
 silver Delta tables       cents and tenths of an hour, whatever the source sent
 + quarantine_<entity>     refused rows, with the rule each one broke

 infra/   Fabric capacity, workspace with Git integration, Key Vault, source
          connections, budget alert.
          Validated and tested with mocked providers. Not applied.
```

## Figures

Every block here is rendered from the newest record of its kind by
`scripts/render_figures.py`. A test renders each one again and compares line for line.

<!-- exports:start -->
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
<!-- exports:end -->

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

## The watermark

Silver reads only what is new since the last load. Which date column decides that, and
which comparison, changes the answer. `scripts/replay_watermarks.py` runs the same weekly
drops through each choice and compares the result with the final full export.

<!-- watermarks:start -->
```
from measurements/watermarks-2026-12-22.json

11 drops, 2026-09-25 to 2026-11-30. 677 of 7999 entries arrive after the first.

  load                          lost       lost USD  copies
  worked_on > mark, merge        321     776,821.00       0
  recorded_on > mark, merge       63     147,968.00       0
  recorded_on >= mark, append      0           0.00      79
  recorded_on >= mark, merge       0           0.00       0
  silver.py                        0           0.00       0

same drops, one entry recorded in 2206
  recorded_on >= mark, merge     677   1,740,768.00       0
  silver.py                        1         936.00       0
```
<!-- watermarks:end -->

Lawyers record time late. An entry worked on the 2nd and keyed in on the 26th is behind a
`worked_on` watermark before it exists. Those hours never reach a report.

`recorded_on` fixes that and leaves a smaller hole. It is a date with no time on it. The
extract runs while people are still typing, so the last load saw part of that day. A
strict comparison skips the rest of it. Reading the day again needs a merge, or the
overlap lands twice. How much the strict version loses depends on how much of the day was
already in. The replay assumes half.

One bad date does more damage than either. An entry recorded in 2206 becomes the
watermark and every later row looks old. Silver refuses a row dated after the export that
carried it. That one row is what the last line of the table shows as lost. It sits in
quarantine until somebody fixes it.

The watermark is not stored. It is the newest date in the silver table, so it moves in
the same commit as the rows. A refused row is read again on every load, because by the
time it is corrected its date is behind the watermark.

### What it cannot see

The source has no modified date. An entry edited three weeks after it was recorded is
invisible to any incremental read. `reconcile()` compares silver with the whole drop
after each load and the notebook fails if they differ. The repair is running the same date
again with `full_reload` set, which merges the whole drop. An entry deleted at the source
stays in silver either way and needs a person to decide.

That check reads the full export, which raises a fair question. At this size a full merge
every night would be simpler and would have none of these problems. The watermark earns its
place when the export is too big to merge nightly, or when the source stops sending all of
it.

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

Source passwords live in Key Vault. Each Fabric connection carries a reference to its
secret, so nothing secret is in Terraform state or in a pipeline file. The Key Vault
connection itself needs a person to sign in with OAuth, once, in the portal. Its id comes
back as `key_vault_connection_id` and no source connection is planned without it.

## Known limitations

- **SFTP with a Key Vault reference may not work.** Microsoft's page on references lists
  the connectors that support them. SFTP is not on it, and REST is not there by name. The
  provider schema accepts the reference for any basic credential. If Fabric refuses it the
  fallback is the provider's write only password argument, which needs Terraform 1.11.
- The pipeline has never run. The tests check that its paths and its paging rule and its
  item references agree with the code. They cannot check that Fabric accepts the file.
  Both connection ids in it are placeholders.
- There is no SFTP server and no billing API. `matterfab/bronze.py` writes the files where
  the pipeline would.
- The connection type names in `source_connection_types` are guesses until a tenant can be
  asked for its supported list.
- An SFTP file cut off between two rows looks like a shorter file. The API walk is checked
  for its last page. The CSV carries nothing to check against.
- Invoices and payments use their own date as the watermark. One entered late with an old
  date would be missed, and only time entries are reconciled.
- Nothing in `infra/` has been applied. There is no Azure subscription or CI identity yet,
  so `.github/workflows/infra.yml` fails at login by design. A service principal also needs
  the Fabric tenant setting that lets it call Fabric APIs, which is a portal toggle.
- Git integration defaults to Azure DevOps with automatic credentials. Whether automatic
  credentials work when the caller is a service principal is not verified here.
- The generator draws every number from one seed. Its realization and collection rates
  are inputs and say nothing about real firms.
- Five walls is a small set. The security matrix will need more cases than this.
