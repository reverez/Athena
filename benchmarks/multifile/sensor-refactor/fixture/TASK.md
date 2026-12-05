# Sensor temperature refactor

`sensors/readings.py` and `sensors/alerts.py` each contain their own copy of temperature conversion,
and the copies disagree and have bugs. Refactor so there is one conversion function, then fix the
behaviour.

Required:

1. Create `sensors/convert.py` with `to_celsius(value, unit)`. Units are `C`, `F` and `K`,
   case-insensitive and ignoring surrounding whitespace. Any other unit raises `ValueError`.
   A result below absolute zero (-273.15 °C) raises `ValueError`.
2. `readings.py` and `alerts.py` must do **all** conversion by calling `to_celsius`; neither may keep
   its own conversion arithmetic. (Checks replace `to_celsius` with a stand-in and expect both modules
   to follow it.)
3. `average_celsius(readings)` takes an iterable (a generator is allowed) of `(value, unit)` pairs and
   returns the mean in °C rounded to 2 decimals, or `None` when there are no readings.
4. `alerts_for(readings, limit_c)` returns the 0-based positions of readings strictly above `limit_c` °C.
5. Both functions raise `ValueError` for any reading `to_celsius` rejects. Inputs are not modified.
6. `from sensors import average_celsius, alerts_for, to_celsius` must work.

Run the tests with `python -B -m unittest -v` from this folder. Do not edit the tests.
