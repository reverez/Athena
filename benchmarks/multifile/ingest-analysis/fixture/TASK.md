# Analyse the ingest package

`ingest/` is a small inventory pipeline: `ingest.run(src, dest, user=None)` reads CSV lines and writes JSON
lines. Do **not** change anything under `ingest/` or `data/`, `test_analysis.py` or this file. Read the code,
and run it if you like, then write your answers to a new file `analysis.json` in this directory.

`analysis.json` is one JSON object with exactly these keys. Module names are written without the package
prefix (`sink`, not `ingest.sink`) and functions as `module.function`.

| Key | Type | Question |
|---|---|---|
| `default_batch` | integer | The batch size `run` actually uses when it is called with `user=None`. |
| `malformed_line_exception` | string | The class name of the exception that propagates out of `run` when a data line has the wrong number of fields. |
| `write_call_chain` | list of strings | The chain of calls from `pipeline.run` down to the function that writes record lines to the output file, in call order, starting with `pipeline.run`. |
| `import_cycle` | list of 2 strings | Exactly one pair of modules import each other: each one's source has an import statement naming the other. Give the pair sorted alphabetically. |
| `dead_functions` | list of strings | Every module-level function in the package that is never called or referenced anywhere in the package (a reference in a dictionary counts as a reference) and is not exported in `__all__`, sorted alphabetically. |
| `duplicate_bug_function` | string | `data/sample.csv` has an id that is really a duplicate of another id but is written as a separate record. Name the function that builds that record with the wrong id value. |
| `sample_records_written` | integer | The value `run("data/sample.csv", <any path>)` returns with the code exactly as it is now. |

The public test only checks that the file exists and that every key has the right type.
