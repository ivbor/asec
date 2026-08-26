# V3 Production Architecture

The production boundary is composed of cooperating services with explicit
ownership:

1. API service accepts authenticated commands and queries.
2. Application/workflow service applies graph transitions and policies.
3. Dispatcher assigns durable work to worker processes.
4. Model-client and tool services execute through controlled adapters.
5. PostgreSQL stores workflow state and normalized operational records.
6. A durable broker transports work and events when distributed execution is
   enabled; it is not the source of truth.
7. Artifact storage holds large transcripts, diffs, and other payloads.
8. Monitoring consumes structured events from every layer.

The GUI and any future clients call the API only. They do not call tools,
models, repositories, or SQL directly. Domain repositories own database
access, workflow owns transitions, and monitoring records who started,
finished, or transferred every action.

Deployment should progress from a single production-like host, to separated
services, and then to independently scalable API, dispatcher, and worker
components. Each step must preserve project isolation and restart recovery.
