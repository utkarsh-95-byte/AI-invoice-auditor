# Phase 8 — Testing, deployment, and interview rehearsal

Spend 60 minutes tracing how a change is verified and shipped. Use the final walkthrough to link the earlier phases into a single answer about your application.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [AGENTS.md](../../AGENTS.md), [pytest.ini](../../pytest.ini), and [tests/unit/conftest.py](../../tests/unit/conftest.py) | Defines the zero-cost LLM policy, test markers, and the environment that isolates unit tests from running services. |
| 2 | [tests/unit/test_async_dedup_and_resilience.py](../../tests/unit/test_async_dedup_and_resilience.py) · `test_concurrent_duplicate_uploads_execute_workflow_only_once`, then [tests/integration/test_services_integration.py](../../tests/integration/test_services_integration.py) · `test_postgres_atomic_claim_deduplication_and_status_lifecycle` | Compares a mocked workflow invocation test to a service-backed claim and status test. Locate what each test replaces and what it exercises directly. |
| 3 | [.github/workflows/ci.yml](../../.github/workflows/ci.yml) · `unit-tests`, `integration-tests`, `docker-build`, `container-security`, `ci-status`, `publish-images`, `deploy` | Connects change detection, code and security checks, tests, image builds and scans, and promotion to GitHub Container Registry. Read the `needs` and `if` expressions to see which events reach each job. |
| 4 | [docker-compose.yml](../../docker-compose.yml), [docker-compose.prod.yml](../../docker-compose.prod.yml), and [docker-compose.deploy.yml](../../docker-compose.deploy.yml) | Compare the local Compose stack, the production override, and the standalone deployment input that uses published images. Match each application service to the image and command it needs. |
| 5 | [.github/workflows/cd-deploy.yml](../../.github/workflows/cd-deploy.yml), [scripts/deploy/verify_release_provenance.sh](../../scripts/deploy/verify_release_provenance.sh), and [scripts/deploy/aws_ssm_dispatch.sh](../../scripts/deploy/aws_ssm_dispatch.sh) | Follows the release SHA and image digests through release validation, AWS OIDC authentication, instance readiness, and the AWS Systems Manager dispatch. |
| 6 | [scripts/deploy/aws/ssm-document-deploy-release.json](../../scripts/deploy/aws/ssm-document-deploy-release.json) and [scripts/deploy/deploy.sh](../../scripts/deploy/deploy.sh) · `main`, `capture_initial_baseline`, `wait_for_stack_health`, `run_smoke_tests` | Shows what runs on the host. Trace digest-pinned Compose inputs, baseline capture, service verification, and the rollback path when verification fails. |
| 7 | [tests/unit/test_phase5_cd_deployment.py](../../tests/unit/test_phase5_cd_deployment.py) · `test_failed_health_check_triggers_successful_rollback`, `test_failed_smoke_test_triggers_rollback`, and `test_stopped_or_stopping_ec2_safely_skipped` | Shows how failure and rollback are checked with test doubles. Identify what additional evidence would show that a particular remote deployment actually succeeded. |

## Trace one release

CI jobs test the commit and build and scan candidate images when their job conditions are met. `publish-images` promotes the checked app and LiteLLM images and emits immutable digests. On the automatic main-branch path, the deploy job passes those outputs to the reusable CD workflow. The CD workflow verifies provenance and uses OIDC to obtain AWS credentials, then dispatches a restricted SSM document to the instance. On the host, the deployment script captures the running baseline, applies the pinned release, and runs health and smoke checks. Trace the failure branch to the prior baseline and the exit code returned to the workflow.

For source-backed test reading, start with each test’s inputs and assertion, then find the mock boundary. If dev dependencies are installed, this targeted exercise runs through the repository’s offline unit-test setup from the repo root.

```powershell
python -m pytest -q tests/unit/test_async_dedup_and_resilience.py -k "concurrent_duplicate_uploads or watcher_and_api_race_condition"
```

Read [TESTING_GUIDE.md](../../TESTING_GUIDE.md) for broader coverage and infrastructure checks. Keep practice on synthetic fixtures and the offline unit-test selection. The live tests are opt-in under the project’s zero-cost policy.

## Rehearse the full application in two minutes

> The auditor ingests multilingual invoices through a Streamlit upload or a watched folder. Both routes share a processor that claims a checksum and queues a background job. LangGraph extracts text, translates when needed, parses structured fields, and compares the invoice with a purchase order from Mock ERP. The decision and reports are available through FastAPI. A flagged invoice goes to human review, where an auditor can approve, reject, or submit corrections for another ERP check. The application also exposes invoice questions through a second graph that routes between structured record lookups and document retrieval with Qdrant. LiteLLM handles model calls and we use deterministic logic and mocked tests wherever practical.

## Check what you can explain from memory

| Interview prompt | What to cover |
| --- | --- |
| “Walk me through a new invoice from upload to report.” | HTTP 202, checksum claim, worker, graph nodes, persisted records, and UI polling. Name the entry files and two functions you would open first. |
| “What happens when the same invoice is uploaded twice or a worker crashes?” | Exact-byte deduplication, lock roles, unique constraint, interrupted-job recovery, and status reconciliation. |
| “Where does the application use an LLM?” | Translation, parsing, generation, and evaluation can use model calls. Name the Python functions that handle ERP comparisons and recommendation rules. |
| “How would you investigate an incorrect recommendation?” | Follow extracted fields, invoice-data checks, ERP discrepancies, and the actual reporting payload. Cite a branch you can verify from source or a test. |
| “What evidence do you look for during a release?” | CI results and scanned image digests support promotion. Provenance, server smoke checks, and the recorded deployment result help establish what ran on the host. |

Final exercise. Draw two lanes from memory, one for invoice processing and one for invoice questions. For each hop, name the caller, transport or direct function call, and what returned data is used downstream. If you get stuck, reopen the corresponding chapter and repeat that section without notes.

[Phase 7](07-llm-routing-and-observability.md) · [Back to Phase 1](01-startup-and-service-map.md)
