# Kitchen Order Management — Engineering Guide

## Mission

Maintain a reliable full-stack order-management application for a central kitchen and retail locations. The system models the complete order lifecycle, from submission and fulfillment through delivery confirmation and reporting.

This public repository is a portfolio representation. Use synthetic data only and never connect it to a client environment.

## Architecture and ownership

| Layer | Responsibility |
| --- | --- |
| React + TypeScript | Role-specific user experiences and order interaction |
| FastAPI | HTTP contracts, input validation and orchestration |
| Domain services | Order workflow, fulfillment rules and document coordination |
| PostgreSQL + SQLAlchemy | Durable relational state and transaction integrity |
| Alembic | Versioned database migrations |
| Document generation | Consistent PDF records and acknowledgment workflow |
| QA | Backend, frontend and end-to-end verification |

Keep business rules in backend services. Treat the database as authoritative; the UI reflects confirmed server state.

## Engineering invariants

- Preserve role-specific workflows and enforce authorization at application boundaries.
- Represent order progress as explicit state transitions. Validate transitions before changing persisted records.
- Keep order submission consistent under repeated requests and concurrent operations.
- Track fulfillment adjustments with an auditable rationale.
- Maintain consistent records across fulfillment and delivery acknowledgment.
- Calculate reporting metrics from eligible finalized orders without double counting.
- Keep generated documents consistent with the associated order state.
- Preserve a responsive Hebrew-first, right-to-left user experience.

## Development workflow

1. Review the relevant implementation and requirements before changes.
2. Identify affected business rules, state transitions and test cases.
3. Implement focused changes at the appropriate architectural layer.
4. Verify normal workflows, invalid transitions, repeated requests and data consistency using synthetic fixtures.
5. Review the diff and update affected documentation.
6. Report actual test outcomes, known limitations and remaining work.

Use pytest, frontend tests and Playwright where appropriate. Never present historical results as newly executed tests.

## Documentation

The public documentation covers product requirements, architecture, persistence, API design, frontend behavior, the order lifecycle, document generation, analytics and testing.

Keep descriptions aligned with the actual implementation. Distinguish completed behavior from proposed changes.

## Privacy and release boundaries

Never include production credentials, personal records, actual orders, client infrastructure details or private assets. Do not copy production configuration or operational data into examples. Use an isolated development environment, and do not deploy or modify external systems without explicit authorization.
