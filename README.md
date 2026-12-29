# Matter profitability and ethical walls on Microsoft Fabric

**The firm data is synthetic. The legal taxonomy is real.** There is no public law firm
data, so `matterfab/generator.py` makes a firm of 31 timekeepers. It gives them rate
history and time entries along with the bills and payments that follow. Practice areas and matter types map onto SALI LMSS, the
public legal matter taxonomy, fetched at a pinned commit and checked by hash.

It reports realization and collection by matter and practice and timekeeper, with ethical
walls enforced in the semantic model rather than in the app in front of it.

**It has never run on Fabric.** There is no Azure subscription behind it. SQL Server and local
Spark and an open source DAX engine stand in, along with Microsoft's own compiler and file
reader. Each section says what graded it.

What came out of building it:

- [A wall written in SQL leaks through its errors](#in-the-model-or-in-sql). Somebody who could
  see no rows can work out the largest line billed on a hidden matter to the cent.
- [Walls in a second role do nothing](#the-walls). Roles add up, so all five stayed open.
- [The obvious collection rate goes blank](#a-client-who-paid-nothing) for the matters that have
  paid nothing.
- [Valuing hours at the latest rate](#gold) is off by $739,663 on $19.1 million of work.
- [A watermark on the day worked](#the-watermark) silently drops 321 time entries.

```
python scripts/fetch_lmss.py && python scripts/generate_exports.py && python -m pytest -q
```

The silver tests start a local Spark and need Java 11 or 17. The whole suite takes several
minutes because of them. The gold tests need a SQL Server on port 1433 and are skipped
without one. In CI a missing server is a failure.

```
export MSSQL_SA_PASSWORD="Local-$(openssl rand -hex 8)-Aa1"
docker run -d -e ACCEPT_EULA=Y -e MSSQL_PID=Developer -e MSSQL_SA_PASSWORD \
  -p 127.0.0.1:1433:1433 mcr.microsoft.com/mssql/server:2022-latest
python -m pytest -q tests/test_gold.py
dotnet build sql/wh_matter/wh_matter_check.sqlproj
dotnet fsi scripts/check_tmdl.fsx
```

The tests drop and recreate two databases on that server, `wh_matter` and `lh_matter`.

## How it fits together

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
 + control_totals          rows and cents counted from bronze, written once silver ties
          |
 fabric/wh_matter          lake.*   one view per silver table
   Warehouse, T-SQL        build.*  the joins and the checks, as views
                           gold.*   the star, filled by gold.load_gold
                           gold.matter_access   login to matter, less the walls

   dim_timekeeper  one row per person per rate period    dim_matter   dim_date
   fact_time_entry   fact_billing (invoice lines)   fact_collection (cash per line)
          |
 fabric/sm_matter          Direct Lake over the star and the access list, 14 DAX measures
   SemanticModel, TMDL     one role, which reads gold.matter_access

 infra/   Fabric capacity, workspace with Git integration, Key Vault, source
          connections, budget alert. infra/pipeline is dev to test to prod.
          Validated and tested with mocked providers. Not applied.

 scripts/promote.py        moves one stage on and checks what it still points at
 scripts/teardown.py       takes it all down and asks what is left
```

## Figures

Every block here is rendered from the newest record of its kind by
`scripts/render_figures.py`. A test renders each one again and compares line for line.

<!-- exports:start -->
```
from measurements/exports-2026-12-24.json

LMSS at 3f9ac0c9357b, real
  Area of Law    161 classes   31 top level   18 with two or more parents
  Service        327 classes    5 top level   26 with two or more parents
  practice codes mapped 11

exports as of 2026-11-30, synthetic, seed 7
  timekeepers 31  clients 14  matters 44  walls 5
  time entries 7999  invoices 707  payments 804
  worked USD       19,096,025.00   at the rate stamped when recorded
  billed USD       15,727,569.32
  collected USD    12,510,573.55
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
after each load and the notebook fails if they differ. It covers time entries, invoices with
their lines, and payments. The repair is running the same date again with `full_reload`
set, which merges the whole drop. An entry deleted at the source
stays in silver either way and needs a person to decide.

That check reads the full export, which raises a fair question. At this size a full merge
every night would be simpler and would have none of these problems. The watermark earns its
place when the export is too big to merge nightly, or when the source stops sending all of
it.

## Gold

`gold.load_gold` fills the star from one silver load or changes nothing. A timekeeper has
one row per rate period, dated by the firm's own effective dates. Each hour joins to the
period that holds the day it was worked.

<!-- gold:start -->
```
from measurements/gold-2026-12-24.json

fact_time_entry 7999 rows  19,115,189.00 at standard rates
fact_billing    7729 rows  15,727,569.32 billed
fact_collection 8409 rows  12,510,573.55 collected
11 loads, off from bronze by 0 rows and cents in total
load of 2026-02-20 moved 84 entries to another rate period

every entry, joined to a rate another way
                               extra  wrong      total USD   off by USD
  gold, as of the day worked       0      0  19,115,189.00         0.00
  rate stamped when recorded       0     91  19,096,025.00   -19,164.00
  everybody's latest rate          0   4145  19,854,852.00   739,663.00
  BETWEEN on the period dates     23     23  19,154,147.00    38,958.00

entries worked since 2025-12-26, loaded another way
                               extra  wrong      total USD   off by USD
  gold                             0      0   9,574,459.00         0.00
  facts inserted once              0     84   9,556,860.00   -17,599.00
  periods dated by the load        0    133   9,547,441.00   -27,018.00
```
<!-- gold:end -->

The difference between the rows is what the generator was told to produce. Which way each
mistake leans is not.

- **The stamped rate** is wrong wherever a rate was keyed in after the time was.
- **The latest rate** restates history every January. It is what a dimension without type 2
  gives.
- **BETWEEN** matches both periods on the day a rate changes. Those hours are counted twice.
  The end date is exclusive and the join has to say so.
- **Facts inserted once** keep the old rate for good. Partner rates in force from 1 January
  were keyed in on 16 February. By then January was already loaded.
- **Periods dated by the load** start the new rate on the day somebody noticed it. That is
  what a snapshot tool does when the source has no effective dates. This source has them.

So facts are compared with silver in full on every load. The late rate splits a period, the
old row keeps its key, and the hours on the wrong side of the split move to the new one.
Reading everything each time is affordable at 8,000 entries. At a hundred times that it
would be worth finding the affected entries first.

### Keys that nobody enforces

Fabric accepts primary and foreign keys only as `NOT ENFORCED`. A repeated key goes in
without a word and doubles the money behind it. So the load checks before it commits.

- `build.source_problem` finds repeated keys and overlapping rate periods before any join.
- An entry with no rate or no matter stops the load by name. So does an invoice line that
  bills time from another matter.
- Rows and cents in each fact are compared with totals counted from the bronze files. A
  difference of one rolls everything back.
- Two loads at once would both insert the same rows, and Fabric sees no conflict between
  inserts. Every load updates one row in `gold.load_state` first, so the second one fails.

The lakehouse SQL endpoint shows Spark's writes after a delay. A load that runs too soon
would read last night's tables and look healthy. Each small table carries its load date and
the load stops if one is behind. The pipeline tries again up to five times, two
minutes apart.

### Cash per timekeeper

A client pays an invoice and not a person. `fact_collection` spreads each payment over the
lines it paid in proportion to what was billed. Each line takes the running total up to it
less the running total before it, so the cents always add up to the payment.

### What graded the T-SQL

There is no local Fabric Warehouse. Two things stand in for it and they catch different
mistakes. Microsoft's SQL project compiler has a Fabric Warehouse target, and it refuses
types and statements Fabric does not take. SQL Server 2022 runs the same files. The unenforced
keys are left out there because it cannot parse them, which leaves both engines equally
willing to take a duplicate.

The compiler passed a load that never filled a required column. The engine found it on the
first run. The compiler also says nothing about `TINYINT`, computed columns or a key written
inside `CREATE TABLE`, all of which Microsoft's pages rule out. `tests/test_warehouse_item.py`
looks for those.

## The semantic model

`fabric/sm_matter.SemanticModel` holds the star as Direct Lake tables and the measures over it.
Each fact joins to the calendar by its own date. Work goes by the day it was done, bills by
the invoice date and cash by the day it was paid.

<!-- model:start -->
```
from measurements/model-2026-12-27.json, pbix-mcp 0.9.154

14 measures over 934 slices, 13076 values against SQL. 0 differ.

  worked        19,115,189.00      collected     12,510,573.55
  on invoices   18,402,075.00      still owed     3,216,995.77
  billed        15,727,569.32      not billed       713,114.00
  billing realization 85.5%   collection rate 79.5%   overall 68.0%

Q4 2026, collection rate by matter
  matters billed 30, still owing 1,245,945.84
  blank without the + 0   16, owing 848,410.42
  blank as shipped         0

one month, two readings of the same rate       over 100%   highest           as shipped
  cash received / billed                        2 of 32   117.7% 2025-04   90.6%
  billed / worked                               4 of 34   104.0% 2025-02   83.9%
```
<!-- model:end -->

That is where a rate goes wrong. Cash received in April over invoices sent in April compares
two sets of invoices, and in a busy month it passes 100%. `Collection rate` follows the
invoice. It takes the invoices sent in the period and asks what has come in for them since.
`Billing realization` does the same with work. It divides by the hours on the invoice and
not by all hours, because time still waiting for a bill has not been given away.

A recent month reads low for an honest reason. Its invoices are not due yet. `Still owed`
belongs beside the rate.

### A client who paid nothing

`DIVIDE ( [Collected on these invoices], [Billed] )` looks right and is blank for exactly the
matters that have paid nothing. With no payments the sum is blank and not zero, and
blank over anything is blank. A table that shows only the rate drops those rows. The measure
adds zero inside the division. Outside it, every month with no invoices would get a 0% as
well.

### Counting people

The timekeeper table has a row per rate period, so counting its rows counts raises. A person
promoted in March shows under two titles and once in the total.

### What graded the DAX

Analysis Services only runs on Windows or in the cloud, and there is no workspace yet. Three
things stand in for it.

- `tests/test_model.py` is a firm of two people and four invoices, worked out on paper. For
  every measure it also runs a plausible wrong one. The paper firm has to tell the two
  apart.
- `scripts/measure_model.py` runs every measure over the whole firm and compares it with SQL.
  `tests/test_model_figures.py` then rebuilds the published figures from the generator, with
  no SQL and no DAX.
- `scripts/check_tmdl.fsx` loads the files with Microsoft's own TMDL reader. It refused the first
  version, which had a made up value for the default data source setting.

The evaluator in the first two is `pbix-mcp`, an open source DAX engine in Python. It reads
the measures out of the files that would be deployed. It is not Microsoft's engine, and
agreement with it is evidence and not proof.

### Two dates on one fact

A payment has the day it came in and the date of its invoice. The usual way to switch between
them is a second, inactive relationship and `USERELATIONSHIP`. The first version did that. Then
the model got a role, and
[Microsoft's page on row level security](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
says the function might raise errors with one in place and to design around it. Five of the
fourteen measures rested on it. The local evaluator ran them under the role without a word.

They use `TREATAS` now and the inactive relationships are gone. Every figure stayed the same. A
test keeps the function out.

### Why OneLake and not the SQL endpoint

Direct Lake can read through the warehouse's SQL endpoint or straight from OneLake. The first
switches to DirectQuery when it cannot load a table, and says nothing. The second fails. A
failure gets noticed. The cost is that security defined in SQL is no use on this route. One of
Microsoft's pages says
[it is not applied](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-overview)
and another says
[the query fails](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-security-integration).
Either way the walls have to live in the model.

## The walls

A fee earner sees the matters of their own practice groups and any matter they are responsible
for. A wall takes one matter away from one person and beats both.

The warehouse works that out into `gold.matter_access`, one row per login per matter. The role
in the model shows a matter only if the list has it for the person asking. Every fact hangs off
a matter, so hours and bills and cash go with it.

<!-- walls:start -->
```
from measurements/walls-2026-12-27.json, pbix-mcp 0.9.154

31 logins, 44 matters, 159 pairs allowed, 5 walls
  0 pairs wrong. 448 measure values against SQL, 0 differ.

                                walls    after a  most a walled    a login
                                 open     rename    person sees not listed
  allow list, one role         0 of 5     0 of 5              7          0
  walls in a second role       5 of 5     5 of 5             44          0
  block list, one role         0 of 5     5 of 5             43         44
```
<!-- walls:end -->

The first row is what ships. The other two are common ways to build the same thing.

- **Walls in a second role.** Roles add up. The role that hides one matter shows all the others,
  and the practice role shows the one it hid. A walled person ends up seeing the whole firm.
- **A block list.** It holds as long as every login matches. Somebody changes their name and the
  new login is on no list, so nothing is blocked. With an allow list the same person sees
  nothing and rings somebody.

The list is filtered by the role as well. Otherwise anybody could query it and learn who is
walled off from what. The reason for a wall never leaves the lakehouse.

### When the file is wrong

- A wall naming a matter or a person that does not exist stops the load. It would have blocked
  nobody.
- Two people with one login stop the load.
- **A wall missing from the next file stays up.** The export has no end date, so a lifted wall
  and a file cut short look the same. `gold.ethical_wall` keeps what it was told. A person lifts
  a wall by deleting its row once the source has dropped it.
- A wall dated next month is already up. The load after this one may be a week past the date.

### In the model or in SQL

The other place for the walls is a row rule on the gold tables. Fabric Warehouse has them and
so does SQL Server. `sql/placement/row_policy.sql` is that rule, reading the same access list.
`scripts/measure_placement.py` puts it on a local copy and asks the same questions.

<!-- placement:start -->
```
from measurements/placement-2026-12-28.json

31 logins, 44 matters, 159 pairs allowed, 5 walls

                                      hidden   shown   walls
                                     wrongly wrongly    open
  rule in SQL, asked in SQL                0       0  0 of 5
  role in the model                        0       0  0 of 5
  rule in SQL, fixed identity            159       0  0 of 5
    the same, identity let through         0    1205  5 of 5
    and with the role as well              0       0  0 of 5

  a new wall before the next refresh   SQL closed, model open
  largest line behind a wall, read from SQL errors   5 of 5, 31 queries each
  gold.load_gold with the rule on
    rule applies to it     no such matter for entry TE0000001
    let through            loaded
```
<!-- placement:end -->

Both hide the right matters from the right people. They come apart on everything else.

- **A report on a fixed identity.** SQL then sees one login whoever is reading. Leave that login
  off the list and every report is empty. Let it through and everybody sees the whole firm. A
  rule in SQL only works if each reader signs in to the warehouse as themselves.
- **The load.** The owner of a table is filtered like anybody else. With the rule on, the load
  sees no matters and stops at the first entry. Nothing was damaged. It needs an account that
  the rule skips, and that account sees everything.
- **Errors.** Hidden rows still get tested. Ask for a division by zero on every billed line over
  $5,000 and the query fails if there is one. Halving the guess finds the largest line in 31
  queries. The script is handed the matter's key. Keys run from 1 to 44, so a person could count
  through them. [Microsoft warns about this](https://learn.microsoft.com/en-us/fabric/data-warehouse/row-level-security)
  for anybody who can write their own SQL. It was tried on SQL Server here and not on Fabric. It
  was not tried against the model, because the local evaluator drops the rows first.
- **A new wall.** This is where SQL wins. It reads the list on every query. The model waits for
  its next refresh.

OneLake security is the third place and it does not fit. Its
[row rules](https://learn.microsoft.com/en-us/fabric/onelake/security/row-level-security-syntax)
are a fixed `WHERE` on one table, so they cannot look a login up in a list. The
[items it covers](https://learn.microsoft.com/en-us/fabric/onelake/security/data-access-control-model)
do not include a warehouse.

So the role in the model is what ships. The model reads through a cloud connection with a fixed
identity and single sign on off. Fee earners get no access to the warehouse, its SQL endpoint or
its files. That keeps them on the one route where the role applies.

### What graded the walls

`matterfab/walls.py` works out who should see what from the generated firm. It never reads the
warehouse. `scripts/measure_walls.py` then looks at the model as every login and compares both
the matters and all fourteen measures. The evaluator does not apply roles, so `matterfab/model.py`
does that part. It drops the rows a filter refuses and the facts behind them. That is my reading
of how the real engine behaves and not the real engine.

`scripts/ask_as_each_person.fsx` asks the deployed model the same questions over XMLA with
`EffectiveUserName`. `scripts/compare_walls.py` grades the answers with the same comparison. An
error counts as a failure and so does leaving out a walled person. It has never reached a model.

## Dev, test and prod

Git fills dev. A Fabric deployment pipeline copies dev to test and test to prod.
`scripts/promote.py` runs one step of that and then reads the new stage back.

A copied Direct Lake model
[still reads the stage it came from](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/understand-the-deployment-process).
Prod would show dev's hours behind dev's walls and nothing would fail. The way to change that is
a parameter rule on `WorkspaceId` and `WarehouseId`. A person sets it in the portal, and only after
the model is there. So the first promotion to a stage is supposed to fail. The script names every
item that points somewhere else and exits 1.

Four things do not travel with a deployment.

- **The code.** `matterfab.zip` and the practice map are files in the lakehouse. The script
  uploads them to each stage.
- **Where the refresh goes.** Pipelines have no deployment rules, and an all zero workspace id in
  the refresh activity [answers 401](https://github.com/microsoft/fabric-cicd/issues/1229). The
  script writes the real ids in after every deployment.
- **The connection.** It is bound once the model points at its own stage and not before. Otherwise
  prod's identity would be put onto dev's warehouse.
- **The label.** See below.

The next stage is refused while the one before it is wrong. No data is copied, so a new stage has
an empty access list and shows nobody anything until its first load.

### The refresh

By default Fabric refreshes a Direct Lake model whenever a table changes, one table at a time.
Half a load can show, and so can new hours before the wall that hides them.
[Turning it off](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-how-it-works)
is a switch in the model's settings. I found no property for it that Git or an API could carry.
The data pipeline then refreshes the model once, after gold.

There is a gap between the two. The warehouse writes its Delta files in the
[background after a commit](https://learn.microsoft.com/en-us/fabric/data-warehouse/query-delta-lake-logs),
and those files are what the model reads. The pipeline waits five minutes, which is a guess.

### Labels

`scripts/label_items.py` puts a Purview label on the lakehouse, the warehouse and the model in
test and prod. It is a job for a person. The
[call](https://learn.microsoft.com/en-us/rest/api/fabric/admin/labels/bulk-set-labels) refuses
service principals. A deployment
[leaves the label alone](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/understand-the-deployment-process)
on an item that is already there, unless the one coming in is protected and that one is not.
It also answers 200 when an item inside it failed, so the script reads each status.

Dev stays without one. Fabric [may refuse to commit](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/git-integration-process)
a labelled item to Git.

A label is not a wall. On its own it restricts nobody inside Fabric. It goes along with an export to
Excel or PDF, which is where the role stops helping.

### What graded the promotion

`tests/test_promote.py` runs the scripts against a small local server. It answers in the shapes
Microsoft documents and copies items the way the deployment page describes. That is my reading of
those pages, and no call has reached Fabric.

## Infrastructure

`infra/` declares a resource group and an F2 Fabric capacity. An existing capacity can be
named instead. On top of that sit a workspace with a system assigned identity and, in dev
only, Git integration for it. A monthly budget alerts at half of actual spend and at the full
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

### One state each

`infra/` is applied once per environment. It had no backend until I wrote the teardown. Two things
would have gone wrong. A state left on a CI runner is gone when the job ends, and then nothing can
destroy what it made. And three environments in one local state means planning test is planning to
turn dev into it. Each one has its own file in a storage account now. That account is made by hand and
outlives the rest.

## Capacity

Fabric bills capacity units. For one operation that is a published rate times how long it ran.
`scripts/capacity_day.py` counts the runs in the pipeline file and stops where a duration would be
needed.

<!-- capacity:start -->
```
from measurements/capacity-2026-12-29.json, rates read that day

one load
  8 copies, 1.5 MB         1.5 CU per unit of throughput   not timed
  6 other activity runs    0.0336 CU hours
  silver notebook          4 CU on one medium node         not timed
  gold                     2.152 CU per four cores         not timed
  model refresh            no rate found                   not timed
  in total                 not known

one F2 left on for a day
  48 CU hours. The 6 runs above are 0.07% of it.
  the notebook would have to run 12 hours to fill it
  8.64 USD at the price in Microsoft's examples
  the 50 USD monthly budget lasts 5.8 days
```
<!-- capacity:end -->

Nothing here has run on Fabric, so there is no total. Timing it on this machine would give a
number for the wrong engine. The Capacity Metrics app has the real one after the first load.

What can be said is where the money goes. An F2 is paid for by the hour whether or not anything
runs, and the load would have to be enormous before it mattered. `infra/` makes a capacity for each
environment unless `existing_capacity_name` is set. Point test and prod at dev's while nobody
depends on them.

Pausing stops the hours. It does not get out of paying for the load, because
[what is still being smoothed is added to the bill](https://learn.microsoft.com/en-us/fabric/enterprise/pause-resume)
at that moment. The reports stop too, so it only suits hours when nobody reads them. Nothing here
pauses it yet.

## Taking it down

```
python scripts/teardown.py             plan only
python scripts/teardown.py --destroy
```

The order matters. Fabric
[refuses to delete a workspace](https://learn.microsoft.com/en-us/fabric/fundamentals/workspaces)
that is a stage of a deployment pipeline, so the pipeline goes first. Dev goes last because the
others may be on its capacity.

The pipeline carries `prevent_destroy`, since recreating it loses the parameter rules made in the
portal. Terraform takes no variable there. The script writes an override file for that one step and
removes it after. I checked that much with the real Terraform and a made up state. The plan is
refused without the file and goes through with it.

An empty state only says what Terraform remembers. The script ends by asking Azure for the
project's tag and Fabric for its names, and exits 1 if anything answers. It also prints what was
made by hand.

`tests/test_teardown.py` checks the order and the leftovers with stand ins for `terraform` and `az`.
It has never taken anything down, because nothing is up.

## What I would do differently

- **Get a tenant first.** Most of the limitations below are one question to Fabric each. I answered them by
  reading instead, and the client and the server that tests it share my reading.
- **Write the walls before the measures.** The measures used `USERELATIONSHIP` until the role
  arrived, and then five of them had to change.
- **Leave promotion until something is deployed.** It is the part that rests most on documentation.
- **Give the source a modified date.** Half of the watermark section is about living without one.

## Known limitations

- **SFTP with a Key Vault reference may not work.** Microsoft's page on references lists
  the connectors that support them. SFTP is not on it, and REST is not there by name. The
  provider schema accepts the reference for any basic credential. If Fabric refuses it the
  fallback is the provider's write only password argument, which needs Terraform 1.11.
- The pipeline has never run. The tests check that its paths and its paging rule and its
  item references agree with the code. They cannot check that Fabric accepts the file.
  All three connection ids in it are placeholders.
- There is no SFTP server and no billing API. `matterfab/bronze.py` writes the files where
  the pipeline would.
- The connection type names in `source_connection_types` are guesses until a tenant can be
  asked for its supported list.
- An SFTP file cut off between two rows looks like a shorter file. The API walk is checked
  for its last page. The CSV carries nothing to check against.
- Invoices and payments use their own date as the watermark. One entered late with an old
  date is missed by the load. The reconcile finds it and somebody has to run the repair.
- **Nothing in the warehouse has run on Fabric.** The compiler and SQL Server are evidence
  and not proof. The conflict between two loads was tested on SQL Server under snapshot
  isolation, which is the level Fabric documents.
- **The warehouse may not survive a Git sync as it is.** Its `lake` views read another item,
  and Microsoft says links between a warehouse and a SQL endpoint are not supported in
  development workflows yet. The item's own project does not build alone for the same
  reason. `sql/wh_matter` supplies the missing half for the check here.
- **The model has never been loaded by Fabric or queried by Analysis Services.** The workspace
  and warehouse ids in `expressions.tmdl` are placeholders.
- **Nothing can tell whether automatic refresh is off.** It is a switch in the portal and has to be
  set by hand in every stage. Left on, the model can show half a load.
- The wait between gold and the refresh is a guess. If it is too short the model keeps some of
  the last load, and that could be the old access list.
- `Still owed` and `Not yet billed` are as of the last load. Nothing here can show what was
  owed at the end of an earlier month.
- One bad row stops gold for everybody. That is deliberate for money and it means somebody
  has to be told. No alert exists yet.
- An invoice line whose time entry is in quarantine stops the load until the entry is fixed.
- An entry billed on two invoices counts its standard value on both.
- **What a load costs is not known.** The refresh has no rate on the pages I read and the other
  parts have no duration.
- Nothing pauses the capacity. The budget only sends an email.
- Nothing in `infra/` has been applied. There is no Azure subscription or CI identity yet,
  so `.github/workflows/infra.yml` fails at login by design. A service principal also needs
  the Fabric tenant setting that lets it call Fabric APIs, which is a portal toggle.
- Git integration defaults to Azure DevOps with automatic credentials. Whether automatic
  credentials work when the caller is a service principal is not verified here.
- The generator draws every number from one seed. Its realization and collection rates
  are inputs and say nothing about real firms.
- **The walls have never been tested on Fabric.** The XMLA script needs a workspace and a real
  Entra account for each person it asks about.
- **Workspace admins, members and contributors see everything.** Roles only apply to viewers. The
  walls hold for a partner only while that partner has no other workspace role.
- The connection with a fixed identity is made by hand. `scripts/promote.py` binds it and checks that
  the model uses it. It does not check that single sign on is off on the connection itself.
- The promotion has never run. Whether a deployment keeps the bound connection is not known, so it is
  bound again every time.
- A label with protection can stop the deployment account from reading an item back. The check would
  then fail on a stage that is fine.
- A new wall reaches the model with the next load and refresh. Until then the matter is open.
- Nobody can see the whole firm through the role. Finance would need rows in the access list. A
  second role for them would open every wall for anybody in both.
- Somebody lent to a matter outside their groups cannot see it, not even their own hours. The
  generated firm has nobody like that.
- Five walls is a small set and each one blocks one person from one matter. A wall around a whole
  client would have to arrive as one line per matter.
