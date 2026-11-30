# Local Docker Environment

- Host OS: Windows 11.
- Docker Engine is installed inside WSL 2 (Debian).
- Docker Desktop is not installed.
- Debian and Docker storage are located on D drive.
- WSL resource limits: 3 GB RAM, 4 logical processors, 2 GB swap.
- Project directory: `C:\Users\hp\Desktop\capstone-2-invoice_auditor-2-main`

When executing Docker commands from Windows PowerShell, always prefix them with `wsl -d Debian`.

Examples:

```powershell
wsl -d Debian docker images
wsl -d Debian docker ps -a
wsl -d Debian docker info
wsl -d Debian docker stats --no-stream
```

For project-specific Docker Compose commands, use:

```powershell
wsl -d Debian --cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main docker compose ps
```

Use the same pattern for building images, starting containers, checking logs, executing tests inside containers and debugging services.

If the Docker daemon is not running, execute:

```powershell
wsl -d Debian sudo service docker start
```

If sudo requires an interactive password, ask the user to start the service manually.

After implementing changes, verify them by building the affected services, inspecting container logs, checking health endpoints and running relevant tests.

Do not install Docker Desktop, remove persistent volumes, or unnecessarily rebuild unaffected services. Be mindful of the limited RAM available.

## Mandatory LLM Usage and Testing Policy

This project operates under a strict zero-cost LLM API budget. Free-tier API quotas are limited resources and must not be wasted during development.

1. Use mocked LLM responses by default for unit tests, integration tests, regression tests and debugging.
2. Do not make real LLM API calls unless they are necessary to verify actual provider connectivity, model compatibility or behaviour that cannot reasonably be tested through mocks.
3. Never run live LLM tests automatically in CI/CD pipelines.
4. Do not repeatedly execute complete agentic workflows to debug individual components.
5. Use synthetic fixtures and sanitized recorded responses to test structured outputs, tool calls, validation, fallback behaviour and agent execution.
6. Simulate rate limits, provider failures, timeouts and quota exhaustion through mocks.
7. Before making a live LLM call, determine whether the same verification can be achieved without one.
8. Ask for explicit approval before bulk evaluations, repeated live tests or any potentially paid API usage.
9. Never automatically switch to paid models when free-tier quotas are exhausted.
10. Track and report the number of live LLM calls made during implementation and testing.
11. Do not expose API keys, confidential invoice contents or secrets in logs, fixtures, reports or commits.
12. Prefer deterministic Python logic over LLM calls wherever practical.
