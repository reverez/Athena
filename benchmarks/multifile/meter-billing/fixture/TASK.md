# Electricity meter billing

The `billing` package turns raw meter readings into customer invoices. It has bugs. Fix the package so it
follows every rule below. Do not change `test_billing.py` or this file.

## Readings (`billing/readings.py`)

`parse_readings(text)` returns a list of `Reading(meter, day, value)` in input order.

- Each data line is `meter_id,YYYY-MM-DD,value`. Spaces around fields are ignored.
- Blank lines and lines whose first non-space character is `#` are ignored.
- `meter_id` is a non-empty string, kept exactly as written (case-sensitive).
- `day` is a `datetime.date`. `value` is a non-negative integer register value (whole kWh).
- Any malformed line raises `ValueError` whose message starts with `line N: ` where N is the 1-based line
  number in `text` (counting blank and comment lines). This covers a wrong field count, an empty meter id,
  a bad date and a value that is not a non-negative integer.
- Two readings for the same meter on the same day raise `ValueError` starting with `line N: duplicate reading`,
  where N is the line of the second reading.

## Usage (`billing/usage.py`)

`usage_by_meter(readings)` returns a dict `{meter_id: kWh}`.

- A meter's consumption is the sum of the differences between consecutive readings **in day order**,
  whatever order the readings were given in.
- Meter registers have five digits and wrap from 99999 to 0. When a reading is lower than the previous one,
  the register rolled over once: the difference is `value + 100000 - previous`.
- A meter with a single reading used 0 kWh.

## Tariff (`billing/tariff.py`)

`charge(kwh)` returns the bill amount as a `decimal.Decimal` rounded to cents.

- The tariff is marginal: the first 100 kWh cost 0.20 per kWh, the next 200 kWh (above 100 up to 300)
  cost 0.25 per kWh, and every kWh above 300 costs 0.3175.
- A standing charge of 5.00 is added to every bill, including a bill for 0 kWh.
- The total is rounded once, at the end, to two decimal places with halves rounded up
  (`ROUND_HALF_UP`).

## Invoice (`billing/invoice.py`)

`invoice(text)` parses `text` and returns one line per meter, sorted by meter id:
`<meter_id>: <kWh> kWh, $<amount>` with the amount always showing two decimals, for example
`A-7: 120 kWh, $30.00`. Errors from parsing propagate unchanged (with their `line N: ` prefix).
