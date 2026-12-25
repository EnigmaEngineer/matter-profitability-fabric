"""Bronze files to conformed Delta tables, incrementally.

Money leaves here as integer cents and hours as integer tenths, whichever shape it came
in. The unit is in the column name.

The watermark is not stored anywhere. It is the newest date already in the silver table,
read at the start of each load. A stored watermark is a second write that can succeed or
fail apart from the data. This one moves in the same commit as the rows it describes.

Three things keep that honest.

* Rows on the watermark date are read again. The source stamps a date and not a time, so
  the last load may have seen half of that day. The merge makes the overlap harmless.
* A row dated after the export that carried it is refused. One entry keyed in as 2206
  would otherwise become the watermark and every later row would look old.
* A refused row is looked at again on every load until it is fixed. Its date is usually
  behind the watermark by then, so nothing else would ever pick up the correction.
"""

from __future__ import annotations

from functools import reduce

from delta.tables import DeltaTable
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, StructType

from matterfab import bronze

MONEY = r"^\d+\.\d{2}$"
HOURS = r"^\d+\.\d$"



def pages_of(item: StructType) -> StructType:
    return StructType().add("items", ArrayType(item)).add("next_cursor", "string")


INVOICE_PAGES = pages_of(
    StructType()
    .add("invoiceId", "string")
    .add("matterId", "string")
    .add("invoiceDate", "string")
    .add("periodStart", "string")
    .add("periodEnd", "string")
    .add("billedAmountCents", "long")
    .add("lines", ArrayType(
        StructType()
        .add("timeEntryId", "string")
        .add("workedAmountCents", "long")
        .add("billedAmountCents", "long"))))
PAYMENT_PAGES = pages_of(
    StructType()
    .add("paymentId", "string")
    .add("invoiceId", "string")
    .add("paidOn", "string")
    .add("amountCents", "long"))


class HeldLoad(Exception):
    """The drop is wrong as a whole, so nothing from it was written."""


def digits(col: str) -> Column:
    """'812.50' to 81250. Only safe after the shape has been checked, which rules do.

    Dropping the point is exact. Casting to decimal is not a check, because Spark rounds
    812.505 to fit and says nothing.
    """
    return F.regexp_replace(F.col(col), r"\.", "").cast("bigint")


def read_csv(spark: SparkSession, files: str, entity: str, load_date: str) -> DataFrame:
    # Every column stays text here. Letting Spark infer types turns 0.10 into a double.
    return spark.read.csv(f"{files}/{bronze.csv_path(entity, load_date)}", header=True,
                          inferSchema=False, mode="FAILFAST")


def read_pages(spark: SparkSession, files: str, entity: str, load_date: str,
               schema: StructType) -> DataFrame:
    pages = spark.read.schema(schema).json(f"{files}/{bronze.pages_path(entity, load_date)}",
                                           mode="FAILFAST")
    # The last page is the only one with no cursor. If it is missing the walk was cut
    # short, and the pages that did arrive look perfectly healthy.
    ends = pages.filter(F.col("next_cursor").isNull()).count()
    if ends != 1:
        raise HeldLoad(f"{entity} {load_date}: {ends} final pages, expected exactly 1")
    return pages.select(F.explode("items").alias("i")).select("i.*")


def exists(spark: SparkSession, path: str) -> bool:
    return DeltaTable.isDeltaTable(spark, path)


def watermark(spark: SparkSession, path: str, column: str):
    if not exists(spark, path):
        return None
    return spark.read.format("delta").load(path).agg(F.max(column)).first()[0]


def candidates(rows: DataFrame, column: str, mark, open_keys: DataFrame | None, key: str,
               inclusive: bool = True) -> DataFrame:
    """The rows of a full drop that this load has to look at."""
    if mark is None:
        return rows
    behind = F.col(column) < F.lit(mark) if inclusive else F.col(column) <= F.lit(mark)
    # A row whose date does not parse cannot be shown to be old, so it stays in.
    fresh = ~F.coalesce(behind, F.lit(False)) | F.col(key).isNull()
    if open_keys is None:
        return rows.filter(fresh)
    held = open_keys.select(F.col("key").alias("_held")).filter("_held is not null").distinct()
    return rows.join(held, F.col(key) == F.col("_held"), "left").filter(
        fresh | F.col("_held").isNotNull()).drop("_held")


def split(rows: DataFrame, rules: list[tuple[str, Column]], key: str) -> tuple[DataFrame, DataFrame]:
    """Accepted rows, and refused rows with the first rule each one broke.

    A rule that evaluates to null is a rule that failed. Otherwise a missing value passes
    every comparison made against it.
    """
    rules = [("missing_key", F.col(key).isNotNull()), ("repeated_key", F.col("_copies") == 1)] + rules
    reason = F.coalesce(*[F.when(~F.coalesce(ok, F.lit(False)), F.lit(name)) for name, ok in rules])
    graded = rows.withColumn("_reason", reason).drop("_copies")
    good = graded.filter(F.col("_reason").isNull()).drop("_reason")
    raw = [c for c in rows.columns if not c.startswith("_")]
    bad = graded.filter(F.col("_reason").isNotNull()).select(
        F.col(key).alias("key"), F.col("_reason").alias("reason"),
        F.to_json(F.struct(*raw)).alias("row_json"))
    return good, bad


def upsert(spark: SparkSession, rows: DataFrame, path: str, keys: list[str]) -> None:
    rows = rows.withColumn("_row_hash", F.sha2(F.to_json(F.struct(*rows.columns)), 256))
    if not exists(spark, path):
        rows.write.format("delta").save(path)
        return
    on = " and ".join(f"t.{k} = s.{k}" for k in keys)
    (DeltaTable.forPath(spark, path).alias("t").merge(rows.alias("s"), on)
     # The overlap day comes back unchanged every time. Without the condition each load
     # rewrites files to say what they already said.
     .whenMatchedUpdateAll(condition="t._row_hash <> s._row_hash")
     .whenNotMatchedInsertAll().execute())


def overwrite(rows: DataFrame, path: str) -> None:
    rows.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)


def count_copies(drop: DataFrame, key: str) -> DataFrame:
    """Has to run on the whole drop. After the watermark filter one copy may be gone."""
    return drop.withColumn("_copies", F.count(F.lit(1)).over(Window.partitionBy(key)))


def quarantined(spark: SparkSession, tables: str, entity: str) -> DataFrame | None:
    path = f"{tables}/quarantine_{entity}"
    return spark.read.format("delta").load(path) if exists(spark, path) else None


def commit(spark: SparkSession, bad: DataFrame, tables: str, entity: str, land) -> None:
    """Write the refusals, land the accepted rows, then let go of what got fixed.

    Quarantine is written on both sides of the merge when a held row is being released,
    because either write alone loses rows if the run dies beside it. Written only before, it forgets a corrected row that has not landed yet.
    Written only after, a new refusal is behind a watermark that has already moved.
    """
    path = f"{tables}/quarantine_{entity}"
    bad = bad.localCheckpoint()
    held = quarantined(spark, tables, entity)
    released = None if held is None else held.join(bad.select("key"), "key", "left_anti").localCheckpoint()
    settled = released is None or released.isEmpty()
    overwrite(bad if settled else bad.unionByName(released), path)
    land()
    if not settled:
        overwrite(bad, path)


def day(col: str) -> Column:
    return F.to_date(F.col(col), "yyyy-MM-dd")


def unreadable(col: str) -> Column:
    """True where an optional date holds something that is not a date.

    An empty closed_on means the matter is open. One that fails to parse also comes back
    null, so a typo would reopen a closed matter unless the two are told apart here.
    """
    return (F.col(col).isNotNull() & day(col).isNull()).alias("_unreadable")


def time_entry_rules(load_date: str) -> list[tuple[str, Column]]:
    return [
        ("no_timekeeper", F.col("timekeeper_id").isNotNull()),
        ("no_matter", F.col("matter_id").isNotNull()),
        ("worked_on_not_a_date", F.col("_worked_on").isNotNull()),
        ("recorded_on_not_a_date", F.col("_recorded_on").isNotNull()),
        ("recorded_after_the_export", F.col("_recorded_on") <= F.lit(load_date).cast("date")),
        ("recorded_before_it_was_worked", F.col("_worked_on") <= F.col("_recorded_on")),
        ("hours_shape", F.col("hours").rlike(HOURS)),
        ("rate_shape", F.col("rate_usd").rlike(MONEY)),
        ("amount_shape", F.col("amount_usd").rlike(MONEY)),
        # Rates are whole tens of dollars, so tenths of an hour times cents divides evenly.
        ("amount_is_not_hours_times_rate",
         digits("hours") * digits("rate_usd") == digits("amount_usd") * 10),
    ]


def time_entry_columns(rows: DataFrame) -> DataFrame:
    return rows.select(
        "entry_id", "timekeeper_id", "matter_id", F.col("_worked_on").alias("worked_on"),
        F.col("_recorded_on").alias("recorded_on"), digits("hours").alias("hours_tenths"),
        digits("rate_usd").alias("stamped_rate_cents"), digits("amount_usd").alias("worked_cents"),
        "narrative")


def raw_time_entries(spark: SparkSession, files: str, load_date: str) -> DataFrame:
    return (count_copies(read_csv(spark, files, "time_entries", load_date), "entry_id")
            .withColumn("_worked_on", day("worked_on")).withColumn("_recorded_on", day("recorded_on")))


def load_time_entries(spark: SparkSession, files: str, tables: str, load_date: str,
                      full: bool = False) -> None:
    """full ignores the watermark and merges the whole drop.

    That is the repair for an edit reconcile() found. Without it one old edit would fail
    every load from then on.
    """
    path = f"{tables}/time_entries"
    rows = candidates(raw_time_entries(spark, files, load_date), "_recorded_on",
                      None if full else watermark(spark, path, "recorded_on"),
                      quarantined(spark, tables, "time_entries"), "entry_id")
    good, bad = split(rows, time_entry_rules(load_date), "entry_id")
    good = time_entry_columns(good).localCheckpoint()
    commit(spark, bad, tables, "time_entries", lambda: upsert(spark, good, path, ["entry_id"]))


def raw_invoices(spark: SparkSession, files: str, load_date: str) -> DataFrame:
    return (count_copies(read_pages(spark, files, "invoices", load_date, INVOICE_PAGES), "invoiceId")
            .withColumn("_invoice_date", day("invoiceDate")))


def invoice_rules(load_date: str) -> list[tuple[str, Column]]:
    line_total = F.aggregate("lines", F.lit(0).cast("bigint"), lambda t, l: t + l["billedAmountCents"])
    return [
        ("invoice_date_not_a_date", F.col("_invoice_date").isNotNull()),
        ("dated_after_the_export", F.col("_invoice_date") <= F.lit(load_date).cast("date")),
        ("no_matter", F.col("matterId").isNotNull()),
        ("lines_do_not_add_up", line_total == F.col("billedAmountCents")),
    ]


def invoice_lines(good: DataFrame) -> DataFrame:
    return good.select("invoiceId", F.explode("lines").alias("l")).select(
        F.col("invoiceId").alias("invoice_id"), F.col("l.timeEntryId").alias("entry_id"),
        F.col("l.workedAmountCents").alias("worked_cents"), F.col("l.billedAmountCents").alias("billed_cents"))


def invoice_headers(good: DataFrame) -> DataFrame:
    return good.select(
        F.col("invoiceId").alias("invoice_id"), F.col("matterId").alias("matter_id"),
        F.col("_invoice_date").alias("invoice_date"), day("periodStart").alias("period_start"),
        day("periodEnd").alias("period_end"), F.col("billedAmountCents").alias("billed_cents"))


def drop_removed_lines(spark: SparkSession, lines: DataFrame, headers: DataFrame, path: str) -> None:
    """A reissued invoice can have fewer lines than it had. A merge on the line key keeps
    the old ones, and the invoice then adds up to more than its own header."""
    if not exists(spark, path):
        return
    gone = (spark.read.format("delta").load(path).select("invoice_id", "entry_id")
            .join(headers.select("invoice_id"), "invoice_id", "left_semi")
            .join(lines.select("invoice_id", "entry_id"), ["invoice_id", "entry_id"], "left_anti")).localCheckpoint()
    if not gone.isEmpty():
        (DeltaTable.forPath(spark, path).alias("t")
         .merge(gone.alias("s"), "t.invoice_id = s.invoice_id and t.entry_id = s.entry_id")
         .whenMatchedDelete().execute())


def load_invoices(spark: SparkSession, files: str, tables: str, load_date: str,
                  full: bool = False) -> None:
    path = f"{tables}/invoices"
    rows = candidates(raw_invoices(spark, files, load_date), "_invoice_date",
                      None if full else watermark(spark, path, "invoice_date"),
                      quarantined(spark, tables, "invoices"), "invoiceId")
    good, bad = split(rows, invoice_rules(load_date), "invoiceId")
    good = good.localCheckpoint()
    lines, headers = invoice_lines(good), invoice_headers(good)

    def land():
        # Lines before headers. The header table carries the watermark, so it has to be
        # the last of the two. The other order loses the lines if the run dies here.
        upsert(spark, lines, f"{tables}/invoice_lines", ["invoice_id", "entry_id"])
        drop_removed_lines(spark, lines, headers, f"{tables}/invoice_lines")
        upsert(spark, headers, path, ["invoice_id"])

    commit(spark, bad, tables, "invoices", land)


def raw_payments(spark: SparkSession, files: str, tables: str, load_date: str) -> DataFrame:
    known = spark.read.format("delta").load(f"{tables}/invoices").select(F.col("invoice_id").alias("_invoice"))
    return (count_copies(read_pages(spark, files, "payments", load_date, PAYMENT_PAGES), "paymentId")
            .withColumn("_paid_on", day("paidOn"))
            .join(known, F.col("invoiceId") == F.col("_invoice"), "left"))


def payment_rules(load_date: str) -> list[tuple[str, Column]]:
    return [
        ("paid_on_not_a_date", F.col("_paid_on").isNotNull()),
        ("dated_after_the_export", F.col("_paid_on") <= F.lit(load_date).cast("date")),
        ("no_such_invoice", F.col("_invoice").isNotNull()),
        ("no_amount", F.col("amountCents").isNotNull()),
    ]


def payment_columns(good: DataFrame) -> DataFrame:
    return good.select(
        F.col("paymentId").alias("payment_id"), F.col("invoiceId").alias("invoice_id"),
        F.col("_paid_on").alias("paid_on"), F.col("amountCents").alias("amount_cents"))


def load_payments(spark: SparkSession, files: str, tables: str, load_date: str,
                  full: bool = False) -> None:
    path = f"{tables}/payments"
    rows = candidates(raw_payments(spark, files, tables, load_date), "_paid_on",
                      None if full else watermark(spark, path, "paid_on"),
                      quarantined(spark, tables, "payments"), "paymentId")
    good, bad = split(rows, payment_rules(load_date), "paymentId")
    good = payment_columns(good).localCheckpoint()
    commit(spark, bad, tables, "payments", lambda: upsert(spark, good, path, ["payment_id"]))


def snapshots(spark: SparkSession, files: str, load_date: str, codes: dict) -> dict[str, DataFrame]:
    """The small tables. Each drop carries all of them, so each load replaces them."""
    def csv(entity):
        return read_csv(spark, files, entity, load_date)

    tk = csv("timekeepers")
    mapped = spark.createDataFrame(
        [(code, e["area_of_law"]["iri"], e["area_of_law"]["label"],
          e["service"]["iri"], e["service"]["label"]) for code, e in codes.items()],
        "practice_code string, area_iri string, area_label string, service_iri string, service_label string")
    return {
        "timekeepers": tk.select(
            "timekeeper_id", "first_name", "last_name", "current_title",
            F.lower("user_principal_name").alias("user_principal_name"), day("hired_on").alias("hired_on")),
        "timekeeper_groups": tk.select(
            "timekeeper_id", F.explode(F.split("practice_groups", r"\|")).alias("practice_code")),
        "rates": csv("rates").select(
            "timekeeper_id", "title",
            F.when(F.col("standard_rate_usd").rlike(MONEY), digits("standard_rate_usd")).alias("standard_rate_cents"),
            day("effective_from").alias("effective_from"),
            day("effective_to_exclusive").alias("effective_to_exclusive"), day("entered_on").alias("entered_on"),
            unreadable("effective_to_exclusive")),
        "clients": csv("clients"),
        "matters": csv("matters").join(mapped, "practice_code", "left").select(
            "matter_id", "client_id", "practice_code", "area_iri", "area_label", "service_iri",
            "service_label", "responsible_timekeeper_id", day("opened_on").alias("opened_on"),
            day("closed_on").alias("closed_on"), unreadable("closed_on")),
        "ethical_walls": csv("ethical_walls").select(
            "wall_id", "matter_id", "timekeeper_id", day("effective_from").alias("effective_from"), "reason"),
    }


# Null is normal in these two and nowhere else in the snapshots.
NULLABLE = {"rates": {"effective_to_exclusive"}, "matters": {"closed_on"}}


def check_snapshots(frames: dict[str, DataFrame]) -> None:
    """A wall that does not parse is not something to set aside and carry on without.

    These are a few dozen rows that decide what a person may see and what an hour is
    worth. One bad row holds the whole load. An unmapped practice code shows up here as
    a null area_iri.
    """
    for name, frame in frames.items():
        required = [c for c in frame.columns if c not in NULLABLE.get(name, set())]
        tests = [F.col(c).isNull() for c in required]
        if "_unreadable" in frame.columns:
            tests.append(F.col("_unreadable"))
        broken = frame.filter(reduce(lambda a, b: a | b, tests))
        first = broken.first()
        if first is not None:
            raise HeldLoad(f"{name}: a required value is missing or malformed in {first.asDict()}")


def run(spark: SparkSession, files: str, tables: str, load_date: str, codes: dict,
        full: bool = False) -> None:
    """One load. Safe to run again for the same date."""
    newest = watermark(spark, f"{tables}/matters", "load_date")
    if newest is not None and load_date < newest:
        raise HeldLoad(f"drop {load_date} is older than {newest}, which is already loaded")
    frames = snapshots(spark, files, load_date, codes)
    check_snapshots(frames)
    load_time_entries(spark, files, tables, load_date, full)
    load_invoices(spark, files, tables, load_date, full)
    load_payments(spark, files, tables, load_date, full)
    for name, frame in frames.items():
        overwrite(frame.drop("_unreadable").withColumn("load_date", F.lit(load_date)), f"{tables}/{name}")


def compare(want: DataFrame, have: DataFrame, keys: list[str], money: str) -> dict[str, int]:
    pair = (want.withColumn("_w", F.lit(True)).alias("w")
            .join(have.withColumn("_h", F.lit(True)).alias("h"), keys, "full"))
    in_w, in_h = F.col("_w").isNotNull(), F.col("_h").isNotNull()
    differs = reduce(lambda a, b: a | b, [~F.col(f"w.{c}").eqNullSafe(F.col(f"h.{c}"))
                                          for c in want.columns if c not in keys])

    def total(side):
        return F.coalesce(F.sum(f"{side}.{money}"), F.lit(0))

    return pair.agg(
        F.count(F.when(in_w, 1)).alias("rows_in_the_drop"),
        total("w").alias("cents_in_the_drop"),
        F.count(F.when(in_w & ~in_h, 1)).alias("missing"),
        F.count(F.when(~in_w & in_h, 1)).alias("not_in_the_drop"),
        F.count(F.when(in_w & in_h & differs, 1)).alias("stale"),
        (total("h") - total("w")).alias("variance_cents"),
    ).first().asDict()


def reconcile(spark: SparkSession, files: str, tables: str, load_date: str) -> dict[str, dict[str, int]]:
    """Compare silver with the whole drop, ignoring the watermark.

    The source has no modified date. An entry edited weeks after it was recorded sits
    behind the watermark and no incremental read can see it. Nor can one see an invoice
    keyed in late under an old date. This can.
    """
    def accepted(raw, rules, key):
        return split(raw, rules, key)[0]

    invoices = accepted(raw_invoices(spark, files, load_date), invoice_rules(load_date), "invoiceId").localCheckpoint()
    want = {
        "time_entries": (time_entry_columns(accepted(raw_time_entries(spark, files, load_date),
                                                     time_entry_rules(load_date), "entry_id")),
                         ["entry_id"], "worked_cents"),
        "invoices": (invoice_headers(invoices), ["invoice_id"], "billed_cents"),
        "invoice_lines": (invoice_lines(invoices), ["invoice_id", "entry_id"], "billed_cents"),
        "payments": (payment_columns(accepted(raw_payments(spark, files, tables, load_date),
                                              payment_rules(load_date), "paymentId")),
                     ["payment_id"], "amount_cents"),
    }
    result = {}
    for name, (rows, keys, money) in want.items():
        have = spark.read.format("delta").load(f"{tables}/{name}")
        result[name] = compare(rows, have, keys, money)
        held = quarantined(spark, tables, name)
        result[name]["quarantined"] = held.count() if held is not None else 0
    return result


def publish(spark: SparkSession, tables: str, load_date: str, result: dict[str, dict[str, int]]) -> None:
    """Tell gold what this load should add up to, or refuse to.

    The totals are counted from the bronze files and not from silver. Gold compares its own
    rows with them, so a gold total that ties here ties all the way back.
    """
    wrong = {name: r for name, r in result.items() if r["missing"] or r["not_in_the_drop"] or r["stale"]}
    if wrong:
        raise HeldLoad(f"silver does not match the {load_date} drop: {wrong}")
    overwrite(spark.createDataFrame(
        [(load_date, name, r["rows_in_the_drop"], r["cents_in_the_drop"]) for name, r in result.items()],
        "load_date string, entity string, row_count bigint, total_cents bigint"), f"{tables}/control_totals")
