.PHONY: test-collect test-sqlite kernel-contracts live-benchmark

test-collect:
	ASEC_DATABASE_BACKEND=sqlite .venv/bin/python -m pytest --collect-only -q

test-sqlite:
	ASEC_DATABASE_BACKEND=sqlite .venv/bin/python -m pytest -q

kernel-contracts:
	ASEC_DATABASE_BACKEND=sqlite .venv/bin/python -m pytest -q tests/execution_kernel tests/storage/test_migrations.py

# Requires ASEC_RUN_LIVE_MODEL_TESTS=1 and ASEC_LIVE_E2E_MODEL (or
# ASEC_CODEX_MODEL). Set ASEC_LIVE_BENCHMARK_TASKS to select ladder rungs.
live-benchmark:
	ASEC_DATABASE_BACKEND=sqlite .venv/bin/python -m pytest -q -s tests/product/test_live_benchmark_task_execution.py
