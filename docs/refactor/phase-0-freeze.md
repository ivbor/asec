# Execution-kernel Phase 0 freeze

Until the execution-kernel cutover is complete, do not add product behavior to
legacy worker-team recovery, continuation generation, dynamic decomposition,
or parent-state automation. Changes in those areas may only remove behavior,
preserve historical read access, or provide a compatibility projection for the
kernel migration.

Phase 0 verification is intentionally explicit:

```bash
make test-collect
make kernel-contracts
```

The legacy fixture baseline is generated only on demand, so normal tests remain
side-effect free:

```bash
ASEC_DATABASE_BACKEND=sqlite ASEC_LEGACY_BASELINE_OUTPUT=/tmp/legacy-product-fixtures.json \
  .venv/bin/python -m pytest -q \
  tests/product/test_e2e_task_execution.py::test_asec_executes_all_e2e_task_fixtures
```

The committed artifact records its generation command and runtime environment.
