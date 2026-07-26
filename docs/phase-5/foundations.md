# Phase 5 Foundations and Constraints

Phase 5 builds the code intelligence layer used to reduce context cost and target worker tasks more accurately.

## Phase 5 Goal

Create deterministic codebase understanding before workers depend on compact code context.

The system should:

1. Detect repository languages and manifests.
2. Route supported files to language-specific adapters.
3. Extract symbols and dependency edges from exact syntax where possible.
4. Store a codebase map before generated task context relies on it.
5. Mark unsupported or partially supported files explicitly.
6. Mark affected records stale after file changes.
7. Keep generated stubs, summaries, and maps auditable.

## Baseline Assumptions

1. Phase 4 provides audited tool execution for file reads, writes, listings, and tests.
2. Phase 5 should not make worker autonomy decisions by itself.
3. Exact extraction is more trustworthy than model-written summaries.
4. Unsupported language areas are valid map output, not silent success.
5. Existing repositories need onboarding scans before code intelligence is trusted.
6. New repositories should create empty maps by default.
7. Embeddings and semantic summaries should depend on stable stubs and maps.

## Core Entities

### Codebase Map

Represents the current structured view of a repository.

Recommended fields:

1. `id`
2. `project_id`
3. `repo_path`
4. `status`
5. `languages`
6. `frameworks`
7. `source_roots`
8. `test_roots`
9. `ignored_paths`
10. `generated_paths`
11. `unsupported_paths`
12. `entry_points`
13. `ownership_hints`
14. `last_scan_at`
15. `created_at`
16. `updated_at`

Recommended statuses:

1. `empty`
2. `scanning`
3. `ready`
4. `stale`
5. `failed`

### Code File

Represents one scanned repository file.

Recommended fields:

1. `id`
2. `codebase_map_id`
3. `path`
4. `language`
5. `adapter`
6. `content_hash`
7. `is_supported`
8. `is_test`
9. `is_generated`
10. `scan_status`
11. `last_scanned_at`

### Code Symbol

Represents extracted syntax-level symbols.

Recommended fields:

1. `id`
2. `code_file_id`
3. `path`
4. `language`
5. `symbol_type`
6. `name`
7. `qualified_name`
8. `signature`
9. `parent_symbol_id`
10. `line_start`
11. `line_end`
12. `visibility`

### Dependency Edge

Represents an import or static dependency relationship.

Recommended fields:

1. `id`
2. `codebase_map_id`
3. `source_path`
4. `target`
5. `target_path`
6. `dependency_type`
7. `is_resolved`
8. `language`

## Adapter Rules

1. Language adapters own parsing, symbol extraction, import extraction, and stubs for their language.
2. The registry chooses adapters explicitly.
3. Unsupported files must produce explicit unsupported records.
4. Adapter output must be deterministic for the same file contents.
5. Adapters should avoid semantic inference in the first slice.

## Gate Rules

1. Task context bundles cannot claim codebase-map support before a map exists.
2. Existing repos must run onboarding before generated context depends on map output.
3. New repos must initialize an empty map record.
4. File-changing tools must mark affected map/stub/summary records stale.
5. Workers can use summaries only when their source stubs/maps are ready.

## Artifacts

Phase 5 should write:

1. Codebase map snapshots.
2. File inventory snapshots.
3. Stub artifacts.
4. Dependency graph snapshots.
5. Unsupported-path reports.
6. Onboarding review reports.
