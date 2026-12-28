"""This file is the entrypoint of the one-use grading image only."""
import json
import sys
from runner import execute_against_cases, get_sql_schema_tables

if __name__ == "__main__":
    job = json.load(sys.stdin)
    data = (get_sql_schema_tables(job["schema"]) if job["operation"] == "schema"
            else execute_against_cases(*job["args"]))
    print(json.dumps(data, allow_nan=False, default=str))
