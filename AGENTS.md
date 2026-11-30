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
