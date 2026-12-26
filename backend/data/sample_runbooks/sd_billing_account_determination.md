# SD Runbook: Billing Document Account Determination & Release Errors

> **Educational Sample Material — Not Official SAP Documentation.**
> This runbook is originally authored for OpsIQ development and testing. It contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps manually in your SAP environment.

## Module & Scope
- **SAP Module:** SD (Sales and Distribution — Billing & Accounting Interface)
- **Common Error Codes:** VF003 (VF 003), VF050 (VF 050), VL012 (VL 012)
- **Reference T-Codes (read-only verification first):** VF02, VF03, VFX3, VKOA, VA03, VL03N, FD32

## Scenario A: Billing Document Created but Not Released to Accounting (VF 050 / VFX3)

### Symptoms
- Billing document exists in `VF03`, but posting status shows *Accounting document not created*.
- Document appears in the blocked billing release list (`VFX3`).
- Error log references missing G/L revenue account determination or missing pricing condition account key.

### Read-Only Diagnostic Checklist
1. Open the billing document in `VF03` and inspect the **Account Determination Analysis** log (Revenue Accounts).
2. Note the combination of:
   - Chart of accounts
   - Sales organization
   - Customer account assignment group (from customer master / billing header)
   - Material account assignment group (from material master / billing item)
   - Condition type account key (e.g., `ERL`, `ERS`, `MWS`)
3. Check `VKOA` (display mode) to verify whether a valid G/L account mapping exists for the exact key combination above.
4. If the issue mentions tax account determination, verify the tax code on the item and coordinate with FI support.
5. Check whether the FI posting period is open in `OB52` for the billing date.

### Escalation Information to Gather
- Billing document number, sales organization, billing type, billing date
- Exact account determination analysis log text (screenshot or copied text)
- Account assignment groups (customer & material) and account key

## Scenario B: Copy Control / Incomplete Data Error During Billing (VF 003)

### Symptoms
- Creating a billing document fails with `VF 003` (`VF003`) or reports a missing item/header field during invoice creation.

### Read-Only Diagnostic Checklist
1. Review the preceding sales order in `VA03` and outbound delivery in `VL03N` for completion flags and goods issue status.
2. Check whether Post Goods Issue (PGI) has completed for delivery-related billing scenarios.
3. Inspect the billing log for which specific partner, pricing condition, or reference field is incomplete.
4. Verify with SD functional support if copy control configuration (`VTFL` or `VTFA`, read-only review) expects a field that is blank on the source document.

## Scenario C: Delivery / Credit Block Checks (VL 012)

### Symptoms
- Delivery creation or goods issue is blocked, citing delivery block, incomplete log, or credit status.

### Read-Only Diagnostic Checklist
1. Open the sales order in `VA03` and inspect header/item **Incompletion Log** and **Billing/Delivery Block** fields.
2. Review customer credit exposure in read-only mode (`FD32` / credit management display) if a credit hold is flagged.
3. Confirm with order management before any block release is performed by authorized staff.
