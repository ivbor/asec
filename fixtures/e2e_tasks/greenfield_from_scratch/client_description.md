# Client Description

We need a tiny expense splitter for weekend trips.

Users provide participant names and expenses. Each expense has a payer, amount,
and description. The app splits the total equally between all participants,
calculates each person's balance, and suggests who should pay whom to settle up.

Requirements:

- Python library package: `expense_splitter`.
- CLI entry point: `python -m expense_splitter input.json`.
- Input JSON shape:

```json
{
  "participants": ["Ada", "Linus", "Grace"],
  "expenses": [
    {"payer": "Ada", "amount": 90.00, "description": "hotel"}
  ]
}
```

- Output JSON must include `balances` and `settlements`.
- Balances are positive when a person should receive money and negative when
  they owe money.
- Settlement rows use `from`, `to`, and `amount`.
- Amounts must be rounded to cents.
- Bad input must fail with a clear error message and a non-zero CLI exit code.

