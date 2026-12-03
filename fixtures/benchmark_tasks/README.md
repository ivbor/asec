# Benchmark Task Fixtures

These fixtures contain both regression tasks and the benchmark ladder. They are
intended for opt-in live model benchmarking, not for every default test run.

The active ladder is being redesigned around distinct engineering situations,
not nominal token bands. See `docs/refactor/benchmark-ladder-redesign.md` for
the replacement sequence. Existing high-band greenfield fixtures are retained
as historical regression evidence until their replacements are calibrated.

Each fixture has:

- `task.json`: ASEC task inputs plus `benchmark.expected_token_band`.
- `target_repo/`: a small repository snapshot with failing or missing behavior.
- `target_repo/specs/`: executable pytest acceptance specs.

Bands are expectations for live `project_activity.total_tokens`, not hard
guarantees. A spec-passing run outside its declared band is reported as
`calibration=incomplete`; it is execution evidence, not a calibrated green
benchmark. Fixtures that set `require_acceptance_evidence` also map every
stated acceptance criterion to one or more executable specs.

The passing ladder currently covers compact through large tasks:

| Fixture | Intended Band |
| --- | ---: |
| `notes_search_upgrade` | 7k-20k |
| `implementation_requires_supervised_edit` | 10k-40k |
| `config_merge_upgrade` | 45k-100k |
| `workflow_rules_engine` | 90k-160k |
| `audit_log_upgrade` | 90k-220k |
| `marketplace_ops_scaleout` | 120k-280k |
| `plugin_registry_service` | 350k-650k |

`implementation_requires_supervised_edit` is a contract benchmark for a failure
mode seen in real runs: an implementation worker must not reach review by
claiming code or test changes unless supervised edit artifacts recorded the
changed files.

The stress fixture is passing but kept out of the default live run because it is
slow and expensive:

| Fixture | Intended Band |
| --- | ---: |
| `enterprise_billing_stress` | 450k-750k |

`marketplace_ops_scaleout` remains opt-in and uncalibrated. Its first serial
live run passed the then-existing specs at 26k tokens—well below its 120k
minimum—so the fixture was strengthened before it is used for calibration.

Run selected live benchmarks with:

```bash
ASEC_RUN_LIVE_MODEL_TESTS=1 \
ASEC_LIVE_BENCHMARK_TASKS=notes_search_upgrade,config_merge_upgrade,workflow_rules_engine \
ASEC_LIVE_E2E_MODEL=gpt-5.6-terra \
python -m pytest tests/product/test_live_benchmark_task_execution.py -s
```

Large fixtures should run with explicit cost and runtime budgets:

```bash
ASEC_RUN_LIVE_MODEL_TESTS=1 \
ASEC_LIVE_BENCHMARK_TASKS=marketplace_ops_scaleout \
ASEC_LIVE_BENCHMARK_MAX_SECONDS=7200 \
ASEC_LIVE_BENCHMARK_MAX_TOKENS=2000000 \
ASEC_LIVE_BENCHMARK_MAX_TICK_TOKENS=300000 \
python -m pytest tests/product/test_live_benchmark_task_execution.py -s
```

To calibrate a scenario, run at least three independent trials using the same
model and limits. The harness prints the observed min/median/max token and
duration range; it does not infer a new token band automatically.

```bash
ASEC_RUN_LIVE_MODEL_TESTS=1 \
ASEC_LIVE_BENCHMARK_TASKS=your_fixture \
ASEC_LIVE_BENCHMARK_TRIALS=3 \
ASEC_LIVE_E2E_MODEL=gpt-6.1-terra \
python -m pytest tests/product/test_live_benchmark_task_execution.py -s
```

The harness does not use tick count as a benchmark budget because one scheduler
tick may do very little work or dispatch a large worker/team-lead round. It stops
when elapsed time, cumulative tokens, or a single tick's token delta exceeds the
configured budget. Set a budget to `0` to disable that limit for a run.

Each fixture runs through the serial decision graph: implementation or repair,
then runtime-owned verification. The harness records model/tool activity and
the command evidence; it does not create worker teams, compile a work plan,
or replan a blocked objective. A failed verifier becomes the next repair
input, not a model-managed lifecycle transition.
