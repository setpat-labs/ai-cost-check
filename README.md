# AI Cost Check

[English · Quickstart](#quickstart) · [Deutsch · Kurzstart](#kurzstart)

Check whether each synthetic usage record has a valid price and whether its
recorded cost matches the calculated charge. Run the check locally before
relying on a batch total. The tool uses only the Python standard library and
reads one file. It makes no network requests or payments and writes no reports.

## Quickstart

From this directory with Python 3.10 or later, run

```sh
python3 -I -B ai_cost_check.py examples/pass.json
```

Expected output with exit code 0

```text
PASS rows=3 covered=3 free=1 affected=0
total recorded=0.465 calculated=0.465
```

Run `python3 -I -B ai_cost_check.py examples/fail.json` to see a missing cost,
an unknown model, an invalid zero rate and a mismatch. Expect exit code 1,
five diagnostics on standard error and this summary on standard output

```text
PARTIAL rows=5 covered=1 free=0 affected=4
subtotal recorded=0.25 calculated=0.25
```

Run the offline tests with `python3 -I -B test_ai_cost_check.py`.
The flags isolate Python from user configuration and disable bytecode caches.

## Input

Pass a regular local file containing one UTF-8 JSON object up to 1 MiB.
Point directly to the file. A symbolic link as the final path component,
a directory, a named pipe (FIFO) or a device returns exit code 2.
Keep the file stable during the check. Both arrays are required, each
with 1 to 5,000 objects. Use only the fields below.

```json
{
  "prices": [{"model": "alpha", "rate": 0.125}],
  "usage": [{"id": "u1", "model": "alpha", "units": 3, "cost": 0.375}]
}
```

| Field | Rule |
| --- | --- |
| `prices[].model` | Unique model label |
| `prices[].rate` | Price per unit, up to 12 whole digits |
| `prices[].free` | Optional boolean, defaults to false. True requires a zero rate and a zero rate requires true. |
| `usage[].id` | Unique usage label |
| `usage[].model` | Exactly one valid price must match this label |
| `usage[].units` | Integer token from 1 through 999999999 |
| `usage[].cost` | Recorded amount, up to 21 whole digits. Required even for free usage, where it must be zero. |

Labels are case-sensitive and use 1–48 ASCII letters, digits, underscores or
hyphens. The fictional model name `northstar/orbit.v1` contains a slash and a
period, which are invalid in labels. Before running the check, assign it a
valid alias such as `northstar-orbit-v1` and use that alias in both
`usage[].model` and the matching `prices[].model`. Give distinct model names
distinct aliases so their usage matches the right prices.

```json
{
  "prices": [{"model": "northstar-orbit-v1", "rate": 0.125}],
  "usage": [{"id": "u1", "model": "northstar-orbit-v1", "units": 3, "cost": 0.375}]
}
```

Rates and costs are unsigned, finite JSON numbers with up to 12
fractional digits. Quoted numbers, negative zero and exponent notation are
rejected. Decimal arithmetic compares `cost` with `units × rate` exactly.
There is no rounding or tolerance.

## Reading the result

| Exit | Meaning |
| --- | --- |
| 0 | All rows and prices passed. Both totals cover the full batch. |
| 1 | At least one row or price failed. Subtotals include only covered usage. |
| 2 | Invocation, file, JSON or document structure error. No totals are available. |

**Covered** counts matching usage rows, including the **free** subset.
**Affected** counts each excluded usage row once, regardless of how many
problems it has. Covered plus affected equals rows. An invalid unused price
still causes exit 1. A zero subtotal with no coverage says nothing about the
cost of the excluded rows.

**Recorded** sums supplied costs. **Calculated** sums units times rate for
the same covered rows. The two sums agree because mismatches are excluded.
Use the one-based array positions on standard error to find and correct
problems, then rerun the check. Diagnostics omit input labels, unexpected
keys, values and file paths.

Duplicate JSON keys invalidate the document. Duplicate IDs exclude every
copy. Duplicate model prices exclude every price for that model and all
dependent usage, even if only one copy would otherwise pass.

Use synthetic files with a single common monetary unit and a fixed rate per
model. The checker cannot verify the source data, discover omitted events,
convert currencies, apply tiers, discounts or taxes, or settle charges.

## Kurzstart

[English · Quickstart](#quickstart)

Im Projektordner mit Python ab Version 3.10 offline ausführen

```sh
python3 -I -B ai_cost_check.py examples/pass.json
```

Bei Erfolg erscheint `PASS` mit der Gesamtsumme 0,465 (Exitcode 0).
Mit `examples/fail.json` zeigt `PARTIAL` nur die Zwischensumme der geprüften
und übereinstimmenden Zeilen (Exitcode 1). Die Zeilennummern beginnen bei 1.
Bei Exitcode 2 Aufruf, Datei und JSON-Struktur prüfen.

Der fiktive Modellname `northstar/orbit.v1` enthält einen Schrägstrich und
einen Punkt. Beide Zeichen sind in Modellkennungen unzulässig. Vor der Prüfung
einen gültigen Alias wie `northstar-orbit-v1` vergeben und ihn sowohl in
`usage[].model` als auch im passenden Preiseintrag unter `prices[].model`
verwenden. Für unterschiedliche Modellnamen unterschiedliche Aliasse wählen,
damit jede Nutzung dem richtigen Preis zugeordnet wird.
