# Tool Plugin SDK

ASEC extensions are local Python packages. A plugin declares capability
metadata, input/output schemas, and risk class for review through the
custom-tool capability registry. Discovery never loads a plugin into the tool
executor; an executable integration must be implemented behind ASEC's existing
supervised tool boundary. A plugin never bypasses task ownership, approvals,
artifacts, traces, or result-recording boundaries.

Packages may expose a plugin through the `asec.tool_plugins` Python entry-point
group. Discovery reads and validates descriptors only; it does not enable or
execute a plugin.

Initial public contract:

1. Package an entry point whose object exposes `descriptor() ->
   ToolPluginDescriptor`.
2. Register the discovered capability through the tool-gap/custom-tool registry with a
   stable name, version, schemas, and required capabilities.
3. Require operator approval before enabling a new or changed capability.
4. Implement and test an executor adapter before proposing an executable
   custom tool.

After discovery, register the descriptor through the custom-tool registry and
obtain operator approval before execution. Plugins must not depend on internal
ASEC modules beyond `asec.tools.plugins`.
