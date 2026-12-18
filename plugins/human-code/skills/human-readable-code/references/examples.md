# Where a function helps the reader

These are newly written teaching examples with synthetic inputs. The missing-value rule below belongs to the example.

## Keep a one-use decision beside its consequence

Both variants use the standard-library Decimal type and report how many rows were excluded. In the first version the reader must look elsewhere to discover what “reported” means.

```python
from decimal import Decimal


def is_reported(value):
    return bool(value.strip())


def read_balances(values):
    balances = []
    skipped = 0

    for value in values:
        if is_reported(value):
            balances.append(Decimal(value.strip()))
        else:
            skipped += 1

    return balances, skipped
```

Here the reader can answer what happens to zero without navigating away.

```python
from decimal import Decimal


def read_balances(values):
    """Return reported balances and the number of unreported observations."""
    balances = []
    skipped = 0

    for value in values:
        value = value.strip()

        # A blank is unreported. A reported zero belongs in the series.
        if value == "":
            skipped += 1
            continue

        balances.append(Decimal(value))

    return balances, skipped
```

At the command-line boundary the caller can report the count as `skipped` out of `len(balances) + skipped`. Both versions preserve order, zero, signs and Decimal precision, and both raise Decimal's normal conversion error for invalid nonblank text.

## Let each caller show a simple rule

Here the source expresses shares in percentage points. A blank or `S` means the share was withheld. The chart needs a missing value and the CSV needs an empty field. Each function is short enough to show the whole decision.

```python
from decimal import Decimal


def chart_value(row):
    """Return a fraction or None for an unreported share."""
    share = row["share"].strip()
    if share in {"", "S"}:
        return None

    return Decimal(share) / 100


def csv_value(row):
    """Write the fraction as text and leave withheld shares blank."""
    share = row["share"].strip()
    if share in {"", "S"}:
        return ""

    return str(Decimal(share) / 100)
```

Check both sites with identical inputs. A zero must survive. Malformed numbers must raise the same conversion error. At the collection boundary report how many shares were withheld and how many were converted.

If different source vintages start using different suppression codes, units and validation rules, a reader might reasonably want one documented decoder for that format. Make its return units and error behavior clear. Two calls alone are a poor reason to hide the decision.
