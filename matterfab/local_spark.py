"""A Spark session for a laptop or a CI runner. Fabric notebooks are handed one already.

Spark 3.5 and Delta 3.2 are what Fabric runtime 1.3 ships. Set DELTA_JARS to a comma
separated list of local files to skip the Maven download.
"""

import os

from pyspark.sql import SparkSession


def session(warehouse: str) -> SparkSession:
    b = (SparkSession.builder.master("local[2]").appName("matterfab")
         .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
         .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
         .config("spark.sql.warehouse.dir", warehouse)
         .config("spark.ui.enabled", "false")
         .config("spark.ui.showConsoleProgress", "false")
         # The defaults are sized for a cluster. A few thousand rows spend longer
         # scheduling empty tasks than doing the work.
         .config("spark.sql.shuffle.partitions", "1")
         .config("spark.databricks.delta.snapshotPartitions", "1"))
    jars = os.environ.get("DELTA_JARS")
    if jars:
        b = b.config("spark.jars", jars)
    else:
        b = b.config("spark.jars.packages", "io.delta:delta-spark_2.12:3.2.0")
    spark = b.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark
