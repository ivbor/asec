# Project Contexts

Projects have an explicit `project_kind` so the product being built is not confused with a repository used to validate ASEC.

## Implementation Projects

An `implementation` project represents work to build or change the project repository. Its PM interview describes that repository's users, workflows, data, integrations, and acceptance criteria. Planning and worker tasks are scoped to that implementation project.

## Product-Validation Projects

A `product_validation` project represents an ASEC acceptance run against an external target repository. PM still runs for this kind of project, but its questions are addressed to the operator and clarify the desired outcome, priorities, acceptance criteria, and constraints for the validation run. The target repository supplies evidence and execution context; it is not the party being questioned. PM must not ask for ASEC's own product requirements.

The current Excel parser dogfood project is a product-validation project:

- ASEC is the product under evaluation.
- `excel_parcer` is the validation target.
- Operator answers define what ASEC should validate or change in `excel_parcer`; they must not be interpreted as requirements to build ASEC itself.

Create new projects with `--project-kind implementation` or `--project-kind product_validation`. Existing projects default to `implementation` during migration and must be classified when they are validation runs.
