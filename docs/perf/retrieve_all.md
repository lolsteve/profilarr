# retrieve_all performance log

This file tracks measured timings for the `retrieve_all` endpoint. Times are in milliseconds (ms).

| Change | Category | Files | Errors | list_ms | load_total_ms | rename_total_ms | assemble_total_ms | total_ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| baseline (instrumentation only) | profile | 11 | 0 | 0.03 | 470.17 | 0.00 | 0.35 | 470.69 |
| baseline (instrumentation only) | custom_format | 221 | 0 | 76.00 | 1942.09 | 211.84 | 5.04 | 2236.76 |
| prefetch renames (get_all_formats_in_renames) | profile | 11 | 0 | 0.64 | 546.88 | 0.00 | 16.10 | 563.84 |
| prefetch renames (get_all_formats_in_renames) | custom_format | 221 | 0 | 36.69 | 2056.33 | 17.18 | 53.58 | 2170.47 |
| YAML C loaders | profile | 11 | 0 | 0.03 | 46.39 | 0.00 | 0.32 | 46.85 |
| YAML C loaders | custom_format | 221 | 0 | 0.19 | 251.67 | 9.49 | 6.78 | 278.04 |
| parallelize file processing | profile | 11 | 0 | 0.03 | 149.62 | 0.00 | 17.60 | 46.39 |
| parallelize file processing | custom_format | 221 | 0 | 10.33 | 3497.00 | 0.47 | 553.02 | 266.13 |
| mtime cache | profile | 11 | 0 | 0.04 | 201.61 | 0.00 | 1.09 | 54.18 |
| mtime cache | custom_format | 221 | 0 | 1.25 | 3803.59 | 14.93 | 407.73 | 299.45 |
| mtime cache (cache hit) | profile | 11 | 0 | 0.04 | 1.12 | 0.00 | 0.12 | 1.94 |
| mtime cache (cache hit) | custom_format | 221 | 0 | 0.39 | 120.81 | 1.29 | 54.51 | 23.65 |


