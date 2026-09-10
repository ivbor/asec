# E2E Task Fixtures

These fixture repositories are intended for manual or automated ASEC dogfood runs.
Each task has a `task.json` file with the ASEC task inputs and a `target_repo/`
directory that can be copied to a temporary location before execution.

Run shape:

```bash
python -m asec execute \
  --repo-path /tmp/asec-fixture-repo \
  --task "$(jq -r .task fixtures/e2e_tasks/simple_bug/task.json)" \
  --title "$(jq -r .title fixtures/e2e_tasks/simple_bug/task.json)" \
  --owned-path "$(jq -r '.owned_paths[0]' fixtures/e2e_tasks/simple_bug/task.json)" \
  --acceptance "$(jq -r '.acceptance_criteria[0]' fixtures/e2e_tasks/simple_bug/task.json)" \
  --test "$(jq -r '.test_expectations[0]' fixtures/e2e_tasks/simple_bug/task.json)"
```

The target repos intentionally include failing or missing behavior. They are not
part of this repository's pytest suite.

These three fixtures are the default smoke benchmark for live product E2E runs.
Broader cost coverage lives in `fixtures/benchmark_tasks`, including opt-in
task bands from roughly 25k tokens through a 2M-token stress fixture.
