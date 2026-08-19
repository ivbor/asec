with the system estimated cost of building the mvp app 60k lines of code (mobile first platform for freelancing with offline-first build, reconciliation once synced, financial flows, schedule management and different models of payments like per hour or per milestone with multiple currencies)

$1,000 to $10,000 - not saying about time requirements as they are abysmal
without 
6 developers × 9 months
$300k to $1.5M+

12 sprints
80 tasks per sprint = 960 tasks
Average 2 attempts each
Average total tokens/task = 350k

then after applying AST parsing and generation/regeneration of stubs
and linting rules with string sizes and functions/classes sizes
token cost drops about 10 times

chunking has been applied to
1. files (imports, classes, functions, variables)
2. module summaries (payment, calendar, sync, finances)
3. domains (user flows, graph schemes, db schemes, routing)
4. architecture (stack - decision and result, db upkeep strategies for financials, reconciliations)

stub (re)generation

Changed file detected
↓
Parse AST (Abstract Syntax Tree)
↓
Regenerate interface stub
↓
Update dependency graph
↓
Update embeddings
↓
Update affected summaries only
↓
Mark impacted teams/tasks

missing tools requests are handled through interrupt() prompting to terminal and asking to submit
a missing function (since program has beem designed for developer, eval is safe here, but connectors could be implemented, weren't in the task scope)

race conditions between files were handled using git and creating a branch for each feature and merging afterwards, conflicts were handled during reconciliation

between tool calls there is an executor for tool calls

agent
  ↓
tool_request
  ↓
permission check
  ↓
schema validation
  ↓
lock acquisition
  ↓
approval gate if needed
  ↓
execute tool
  ↓
store result
  ↓
return to agent

locks were acquired through singletons for each tool, agents ran synchronously except for sprints, but still on one host, so no need for distributed system handling

=============================================================================
resulting graph
=============================================================================

START (1)
  ↓
PM Interview Loop (2)
  ↓
Requirements Gate
  ↓
Architecture Council (3)
  ↓
Team Design
  ↓
Initial Estimate
  ↓
┌──────────────────────────────────────────────┐
│ Sprint Loop                                  │
│                                              │
│  Sprint Planning (4)                         │
│    ↓                                         │
│  Capability Gate                             │
│    ↓                                         │
│  Parallel Team Workers (5)                   │
│    ↓                                         │
│  Engineering Lead Review                     │
│    ├─ gaps/failures → Failure Triage ───────┐│
│    │                                        ││
│    └─ success                               ││
│          ↓                                  ││
│  Every 5 Sprints: Architecture Drift Review ││
│          ↓                                  ││
│  Goal Complete?                             ││
│    ├─ no → Next Sprint ─────────────────────┘│
│    └─ yes                                    │
└──────────────────────────────────────────────┘
  ↓
Final Delivery
  ↓
END

=============================================================================
1. parent graph
=============================================================================
START
  ↓
initialize_project
  ↓
pm_interview
  ↓
requirements_gate
  ├─ incomplete → pm_interview
  └─ complete
        ↓
architecture_council
        ↓
team_design
        ↓
initial_sprint_estimate
        ↓
sprint_planning
        ↓
capability_gate
        ├─ missing integration/token → interrupt_for_connection
        └─ ready
              ↓
task_dispatch
              ↓
team_worker_subgraphs in parallel
              ↓
collect_task_results
              ↓
engineering_lead_review
              ├─ success → sprint_success
              ├─ gaps found → gap_assignment
              └─ failure → failure_triage
                       ↓
                 revised_sprint_tasks
                       ↓
                 task_dispatch
              ↓
architecture_drift_gate
  ├─ sprint_number % 5 == 0 → architecture_drift_review
  └─ otherwise → continue
              ↓
client_goal_gate
  ├─ not done → next_sprint
  └─ done → final_delivery
              ↓
END
=============================================================================
2. pm inteview subgraph
=============================================================================
PM_INTERVIEW_SUBGRAPH

START
  ↓
ask_client_questions
  ↓
receive_client_answer
  ↓
update_requirements
  ↓
requirements_completeness_check
  ├─ incomplete → ask_client_questions
  └─ complete → summarize_requirements
        ↓
END

state produced

requirements
open_questions
assumptions
acceptance_criteria
non_functional_requirements
=============================================================================
3. architecture council subgraph
=============================================================================
ARCHITECTURE_COUNCIL_SUBGRAPH

START
  ↓
pm_context_summary
  ↓
engineering_lead_analysis
  ↓
software_architect_proposal
  ↓
pm_constraints_review
  ↓
architecture_debate
  ↓
architecture_decision_record
  ↓
architecture_approval_gate
  ├─ unresolved → architecture_debate
  └─ approved → END

state produced
  
architecture
architecture_decisions
technical_constraints
integration_requirements
team_boundaries
risk_register
=============================================================================
4. sprint planning subgraph
=============================================================================
SPRINT_PLANNING_SUBGRAPH

START
  ↓
review_project_goal
  ↓
review_architecture
  ↓
review_previous_sprint_results
  ↓
engineering_lead_generates_candidate_tasks
  ↓
pm_reviews_scope
  ↓
estimate_sprint_capacity
  ↓
assign_owners
  ↓
capability_requirement_extraction
  ↓
sprint_plan_approval
  ├─ needs_revision → engineering_lead_generates_candidate_tasks
  └─ approved → END

state produced

sprint_tasks
task_owners
task_dependencies
required_capabilities
sprint_goal

=============================================================================
5. team worker subgraph
=============================================================================

TEAM_WORKER_SUBGRAPH

START
  ↓
load_team_spec
  ↓
load_task_context
  ↓
implementation_attempt
  ↓
save_changes (+ stub generation/regeneration)
  ↓
team_lead_review
  ├─ pass → produce_success_report → END
  ├─ fail and attempts < 3 → critique_task_result
  │                              ↓
  │                         implementation_attempt
  └─ fail and attempts = 3 → produce_failure_report → END


state produced
  
task_result
changed_files
test_results
review_notes
attempt_count
failure_reason

CALLED MANY TIMES

TEAM_WORKER_SUBGRAPH(task=Task A, team=Frontend)
TEAM_WORKER_SUBGRAPH(task=Task B, team=Backend)
TEAM_WORKER_SUBGRAPH(task=Task C, team=Infrastructure)

=============================================================================
6. failure triage subgraph
=============================================================================

FAILURE_TRIAGE_SUBGRAPH

START
  ↓
classify_failure
  ↓
determine_owner
  ↓
choose_resolution_strategy
  ├─ retry_same_task
  ├─ reformulate_task
  ├─ split_task
  ├─ substitute_task
  ├─ remove_task
  └─ ask_client_or_request_integration
        ↓
produce_revised_work_plan
        ↓
END

categories

missing_credentials
unclear_requirements
architecture_conflict
implementation_error
test_failure
tool_failure
scope_too_large
dependency_blocked

=============================================================================
7. architecture drift subgraph
=============================================================================

ARCHITECTURE_DRIFT_SUBGRAPH

START
  ↓
load_current_architecture
  ↓
load_recent_changes
  ↓
compare_against_architecture_decisions
  ↓
detect_drift
  ├─ no_drift → END
  └─ drift_found
        ↓
     architect_review
        ↓
     engineering_lead_remediation_plan
        ↓
     pm_scope_review
        ↓
     create_architecture_alignment_tasks
        ↓
     END

Runs every five sprints

=============================================================================
8. capability gate (DETERMINISTIC, NOT AN AGENT!)
=============================================================================

CAPABILITY_GATE

START
  ↓
read_required_capabilities
  ↓
check_available_integrations
  ├─ all available → END
  └─ missing
        ↓
     interrupt_for_connection
        ↓
     resume_after_connection
        ↓
     check_available_integrations
     

