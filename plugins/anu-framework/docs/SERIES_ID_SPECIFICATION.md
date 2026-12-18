# Series ID Specification v2.0

**Version**: 2.0
**Date**: March 7, 2026
**Part Of**: Anu Framework v10.0

---

## Format

```
S{NNN}[-{LETTER}][-suffix]
```

### Components

| Component | Pattern | Required | Example |
|-----------|---------|----------|---------|
| Prefix | `S` | Yes | `S` |
| Number | `{NNN}` (3-digit, zero-padded) | Yes | `001` |
| Subseries | `-{LETTER}` (uppercase A-Z) | No | `-A`, `-B` |
| Extension | `-EXT` | No | `-EXT` |
| Combined | `-COMBINED` | No | `-COMBINED` |

### Examples

| ID | Meaning |
|----|---------|
| `S001` | Base series (Author's final published series) |
| `S001-A` | First subseries component (original source data) |
| `S001-B` | Second subseries component (often reindexed) |
| `S001-C` | Third subseries component |
| `S001-EXT` | Extension data from modern API, in API's native units |
| `S001-COMBINED` | Final spliced series (Author through splice year + extension after) |

### Regex Pattern

```python
import re
SERIES_ID = re.compile(r'^S\d{3}(-[A-Z]|-EXT|-COMBINED)?$')
```

---

## Reindexing Notation

Reindexing information is stored in metadata, **not** in the column ID itself.

### In series_registry.json

```json
"S001-B": {
  "is_reindexed": true,
  "reindex_base_year": 1958,
  "derived_from": "S001-A",
  "transform": {
    "type": "reindex",
    "input": "S001-A",
    "base_year": 1958,
    "formula": "S001-B[t] = S001-A[t] * (100 / S001-A[1958])"
  }
}
```

### Display Names

For human-facing outputs (Extenbook column headers, Dash app legends):

```
S001-B [R:1958]
```

Meaning: "S001-B, reindexed to 1958=100"

### CSV Column IDs

Column IDs stay clean (no brackets, no colons):

```
,S001-A,S001-B,S001-C,S001-D,S001,S001-EXT,S001-COMBINED
```

---

## Vintage Tracking

Vintages are tracked in `LOAD_LOG.json`, not in the series ID.

### API Pull Records

```json
{
  "series_id": "S001-EXT",
  "api": "FRED",
  "api_series_id": "INDPRO",
  "timestamp": "2026-03-07T14:30:00Z",
  "vintage_date": "2026-03-07",
  "vintage_policy": "latest",
  "obs_count": 1272,
  "output_file": "raw-data/api/FRED_INDPRO_20260307.json"
}
```

### Raw API File Naming

```
{API}_{SERIES_ID}_{YYYYMMDD}.json
```

Example: `FRED_INDPRO_20260307.json`

### Vintage Policies

| Policy | Meaning |
|--------|---------|
| `latest` | Use the most recent available data (default) |
| `specific` | Use data as of a specific date (for reproduction) |
| `alfred` | Use ALFRED historical vintage |

### ALFRED Integration

For reproducing results with data as it existed at a specific date:

```json
"vintage_policy": "specific",
"alfred_date": "2016-01-01"
```

---

## Transformation Tracking

Every transformation is recorded in `series_registry.json` and verified by processing scripts.

### Transform Types

| Type | Description | Parameters |
|------|-------------|------------|
| `reindex` | Reindex to a new base year | `input`, `base_year` |
| `reindex_to_match` | Reindex to match another series at a year | `input`, `match_to`, `at_year` |
| `splice` | Combine two series at a year | `inputs`, `at_year`, `method` |
| `annual_average` | Average monthly/quarterly to annual | `input`, `frequency` |
| `deflate` | Apply price deflator | `input`, `deflator`, `base_year` |
| `ratio` | Compute ratio of two series | `numerator`, `denominator` |

### Transform Record

```json
"transform": {
  "type": "reindex",
  "input": "S001-A",
  "base_year": 1958,
  "formula": "S001-B[t] = S001-A[t] * (100 / S001-A[1958])"
}
```

### Verification

Processing scripts verify each transform by:
1. Loading input data
2. Applying the transform formula
3. Comparing output to the stored data
4. Logging input hash, output hash, and timestamp in `PROCESS_LOG.json`

---

## Migration from v1.0 to v2.0

| v1.0 | v2.0 | Rule |
|------|------|------|
| `S001A` | `S001-A` | Add dash before letter suffix |
| `S001B` | `S001-B` | Add dash before letter suffix |
| `S001_EXT` | `S001-EXT` | Replace underscore with dash |
| `S001_COMBINED` | `S001-COMBINED` | Replace underscore with dash |
| `S001` | `S001` | No change for base series |

### Migration Script

```python
import re

def migrate_id(old_id):
    """Convert v1.0 series ID to v2.0 dash notation."""
    if re.match(r'^S\d{3}[A-Z]$', old_id):
        return old_id[:-1] + '-' + old_id[-1]
    elif '_EXT' in old_id:
        return old_id.replace('_EXT', '-EXT')
    elif '_COMBINED' in old_id:
        return old_id.replace('_COMBINED', '-COMBINED')
    return old_id
```

---

## Cross-Chapter Series Numbers

Series numbers are globally unique across the project. Chapters may define series in any number range:

| Chapter | Series Range | Example |
|---------|-------------|---------|
| 2 | S001-S017 | S001 Industrial Production, S017 GDP per Capita |
| 5 | S010-S012 | S010 Long-run prices |
| 6 | S013 | S013 Table 6.8 |

---

*Part of the Anu Framework v10.0 — Series Identity System*
