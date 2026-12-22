# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# PARAMETERS CELL ********************

load_date = ""
# Set by hand to repair after the check below fails on an edited entry.
full_reload = False

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json

# The transforms live in the matterfab package, where they have tests. This notebook only
# finds the lakehouse and calls them.
# TODO(syed): nothing uploads the zip or the map yet. That belongs in the deploy workflow,
# which cannot run until the Azure trust in infra.yml exists.
lake = notebookutils.lakehouse.get("lh_matter").properties["abfsPath"]
files, tables = f"{lake}/Files", f"{lake}/Tables/silver"
spark.sparkContext.addPyFile(f"{files}/lib/matterfab.zip")

from matterfab import silver

codes = json.loads(notebookutils.fs.head(f"{files}/lib/practice_map.json", 1_000_000))["codes"]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

silver.run(spark, files, tables, load_date, codes, full=full_reload)
result = silver.reconcile(spark, files, tables, load_date)
print(result)

# The rows are already in and correct as far as they go. Failing here is what turns an
# edit nobody announced into an alert instead of a footnote in a notebook output.
if result["missing"] or result["not_in_the_drop"] or result["stale"]:
    raise RuntimeError(f"silver does not match the {load_date} drop: {result}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
