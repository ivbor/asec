# Prompt Contracts Domain

This domain owns runtime prompt seed registration.

## Files

- `registry.py`: scans prompt seed files, registers prompt definitions, and records prompt registration events.

Runtime prompt registration assumes prompt files have already been tested and validated by the development/test process. It must not run prompt checks, call model providers, run graph nodes, mutate worker state, or make production planning/review decisions.

## Start Here

- `registry.py`: scan prompt seed files, register prompt definitions, and record prompt registration events.
- Prompt marker/output-shape checks live under `tests/prompt_contracts/`, not in production runtime.
