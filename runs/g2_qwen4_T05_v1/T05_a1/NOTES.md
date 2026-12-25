# Notes

- T05 (bill off by a cent): `cafe/money.py` multiplied tax in a `Context(prec=5)`, so `200.09 * 5%`
  became `10.005` (5 sig digits) and then `10.01` instead of `10.00` — double rounding. Fixed by
  `exact_product()` (context precision = sum of the two coefficients' digit counts, so the product is
  exact) followed by a single `round_cent()` half-up. Verified against exact `Fraction` rounding for
  every cent amount 0..2000.00 and several other rates.
- Rule for money: never round twice. Compute exactly, round once to the cent with `ROUND_HALF_UP`.