# MM Runbook: Goods Receipt Posting Failures (Deficit Stock & Closed MM Period)

> **Educational Sample Material — Not Official SAP Documentation.**
> This runbook is originally authored for OpsIQ development and testing. It contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps manually in your SAP environment.

## Module & Scope
- **SAP Module:** MM (Materials Management — Inventory Management)
- **Common Error Codes:** M7021 (M7 021), M7022 (M7 022), ME083 (ME 083)
- **Reference T-Codes (read-only verification first):** MIGO, MMBE, MB52, MMRV, ME23N, MD04, OBYC

## Scenario A: Deficit of Stock During Goods Movement (M7 021)

### Symptoms
- User attempts a goods issue, transfer posting, or return delivery in `MIGO`.
- System blocks posting with message class/number `M7 021` (`M7021`) indicating insufficient unrestricted-use, quality inspection, or blocked stock at the plant/storage location.

### Read-Only Diagnostic Checklist
1. Check current stock levels by plant, storage location, batch, and stock type using `MMBE` or `MB52`.
2. Confirm whether the requested quantity is reserved by another order or open outbound delivery in `MD04`.
3. Verify the movement type and special stock indicator (`E`, `K`, `Q`, etc.) entered on the `MIGO` line item.
4. Check if the material is batch-managed and whether the specified batch has zero available balance.
5. Check whether the posting date falls before an incoming goods receipt recorded in `MB51`.

### Escalation Information to Gather
- Material number, plant, storage location, batch (if applicable)
- Movement type and stock type
- Requested quantity vs. available quantity screenshot from `MMBE`
- Posting date attempted

## Scenario B: Posting Only Possible in Open MM Periods (MM Period Closed)

### Symptoms
- Goods receipt or goods issue fails in `MIGO` because the posting date belongs to a closed Materials Management period.
- Analysts often confuse this with the FI posting period controlled in `OB52`.

### Read-Only Diagnostic Checklist
1. Run `MMRV` (display/check mode) for the company code to verify the current open MM period and whether previous-period posting is allowed.
2. Confirm the FI posting period status separately using `OB52` (display mode) when both MM and FI periods may be misaligned.
3. Verify the user's intended posting date and document date before asking Basis/MM admins to adjust periods.
4. Note: Period-closing changes (such as `MMPV`) must only be executed by authorized MM/Finance administrators following month-end governance.

## Scenario C: Required Field Missing on Purchase Order (ME 083)

### Symptoms
- Saving a purchase order in `ME21N` or `ME22N` fails with `ME 083` (`ME083`) indicating a mandatory field is missing.

### Read-Only Diagnostic Checklist
1. Inspect the exact field highlighted in the item or header status bar via `ME23N` (display mode).
2. Common culprits: material group, plant, storage location, account assignment category fields (cost center, G/L account), or tax code.
3. Compare with a recent valid purchase order for the same document type and vendor/company code.
4. Escalate to MM configuration team if a field-selection group setting needs review.
