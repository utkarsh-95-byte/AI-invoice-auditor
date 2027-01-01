# Phase 4 — Validation, ERP, and recommendations

Spend about 50 minutes following `extracted_data` from the parser to the first audit decision. The mock enterprise resource planning (ERP) service provides a purchase order (PO) to compare against the invoice. Use a synthetic invoice and PO to see how a discrepancy is produced.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `data_validation_node`, then [mcp_servers/validation_erp_mcp/server.py](../../mcp_servers/validation_erp_mcp/server.py) · `check_required_fields`, `validate_invoice_totals`, `validate_tax_calculation` | Describes what can be checked from the invoice alone. The node aggregates the three tool results under `data_validation`. |
| 2 | [configs/rules.yaml](../../configs/rules.yaml) alongside the validation server’s `load_rules` | Maps configuration to comparisons. For each setting you read, locate its consumer. For example, the required-field rule `invoice_no` is mapped to `invoice_number`. |
| 3 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `business_validation_node`, then [agents/business_validation/server.py](../../agents/business_validation/server.py) · `handle_business_validation_task` | Sends structured invoice data to the specialist. The handler tries to resolve the PO, then calls the comparison function. Missing and unknown POs yield critical discrepancies. |
| 4 | [mcp_servers/validation_erp_mcp/server.py](../../mcp_servers/validation_erp_mcp/server.py) · `get_purchase_order` and `calculate_discrepancies` | Connects the PO lookup to Mock ERP and compares invoice total, currency, and matched line quantities and prices. Find where line number takes precedence over SKU. |
| 5 | [mock_erp/main.py](../../mock_erp/main.py) · `get_po`, [mock_erp/database.py](../../mock_erp/database.py) · `get_purchase_order_by_number`, and [database/init/002_erp_tables.sql](../../database/init/002_erp_tables.sql) | Takes you through the ERP route, data access layer, and table layout. For seed data, follow [004_seed_erp_data.sql](../../database/init/004_seed_erp_data.sql) and [mock_erp/sync_erp_data.py](../../mock_erp/sync_erp_data.py). |
| 6 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `recommendation_node`, [agents/reporting/server.py](../../agents/reporting/server.py) · `handle_reporting_task`, and [mcp_servers/reporting_audit_mcp/server.py](../../mcp_servers/reporting_audit_mcp/server.py) · `format_recommendation` | Shows which facts affect the recommendation and how the specialist produces JSON and HTML through imported reporting-tool functions. |
| 7 | [orchestrator/graph/edges.py](../../orchestrator/graph/edges.py) · `review_decision` | Routes `MANUAL_REVIEW` to the review interrupt and the automated approval to reporting. |

## Trace the decision

1. **Invoice data checks.** Required headers are mapped to parser keys. The total calculation sums line totals or quantity times unit price, then adds tax. The tax check tests bounds from zero through the invoice total. Inspect the empty-lines condition in the total tool.
2. **ERP comparison.** The business validation node sends the extracted dictionary over A2A. The specialist obtains the PO through validation MCP or a direct lookup path. The normal ERP HTTP read goes to `GET /po/{po_number}`. The comparison emits records with fields such as `field_name`, `invoice_value`, `erp_value`, and `severity`.
3. **Recommendation.** The reporting payload passes discrepancies, missing fields, and translation confidence. The current formatter selects `MANUAL_REVIEW` for any discrepancy, any missing field, or confidence below 0.70. With none of those conditions, it selects `APPROVE`. The initial branch has two outcomes. Human rejection appears in Phase 5.

Two details are worth checking in code before an interview. The recommendation payload carries `data_validation.missing_fields` and omits its totals and tax flags. ERP discrepancies can still flag an amount mismatch independently. The formatter uses its literal 0.70 threshold, while `rules.yaml` includes a 0.95 auto-approval policy value. Cite the executed formatter when describing the current behavior.

## Practice and interview check

- Paper exercise. A PO has one matching line at quantity 2 and unit price 100 USD for a total of 200. The invoice gives quantity 2 and unit price 106 USD for a total of 212, with valid headers and zero tax. Predict the invoice arithmetic result, the ERP discrepancies and their severity, and the recommendation. Check against the code. Invoice arithmetic passes, price and total deviations are both 6% and critical under the 5% tolerance, and the recommendation is `MANUAL_REVIEW`.
- Trace an unknown PO number from the ERP lookup back to `review_decision`. Explain where the “not found” result becomes a discrepancy.
- Interview question. “Why keep ERP checks deterministic?” Explain repeatability and how an auditor can see the values and rules behind a recommendation. Give one example of a check the current implementation performs and one decision input you would verify before claiming comprehensive validation.

[Phase 3](03-graph-extraction-and-parsing.md) · Next · [Phase 5 — Human review, persistence, and reports](05-human-review-and-reports.md)
