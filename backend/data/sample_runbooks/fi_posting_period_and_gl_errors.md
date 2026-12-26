# FI Runbook: Posting Period, Account Authorization & Document Balance Checks

> **Educational Sample Material — Not Official SAP Documentation.**
> This runbook is originally authored for OpsIQ development and testing. It contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps manually in your SAP environment.

## Module & Scope
- **SAP Module:** FI (Financial Accounting — General Ledger & AP/AR)
- **Common Error Codes:** F5102 (F5 102), F5201 (F5 201), FB008 (FB 008), KI235 (KI 235)
- **Reference T-Codes (read-only verification first):** FB03, FBL1N, FBL3N, FBL5N, OB52, FS00, OBA7, SU53

## Scenario A: Posting Period Not Open (F5 201 / Period Validation)

### Symptoms
- Posting fails in `FB01`, `FB50`, `FB60`, `FB70`, or from an integrated MM/SD posting with a message stating the posting period is not open for the account type and variant.

### Read-Only Diagnostic Checklist
1. Confirm the **company code**, **posting date**, **fiscal year variant**, and **account type** (`+`, `A`, `D`, `K`, `M`, `S`).
2. Inspect `OB52` in display mode for the company code's posting period variant.
3. Check **both** Period Interval 1 (normal users) and Period Interval 2 (special/authorized users), plus the authorization group field if populated.
4. For integrated MM/SD postings, verify whether the FI period matches the open MM period checked via `MMRV`.
5. Never modify `OB52` directly without Finance Controller approval; escalate with the exact account type, period, and company code.

## Scenario B: Document Balance / Line Item Discrepancy (F5 102 & FB 008)

### Symptoms
- Journal entry or invoice posting fails due to unbalanced debits/credits, invalid currency exchange rate, or duplicate reference document (`F5 102` / `F5102`, `FB 008` / `FB008`).

### Read-Only Diagnostic Checklist
1. Verify debit total equals credit total in both transaction currency and local company code currency.
2. Check tax calculation flags and tax code assignments on all relevant line items.
3. Inspect G/L account master settings in `FS00` (display mode): currency restriction, open item management, and posting without tax allowed.
4. If duplicate invoice check triggers, search vendor line items in `FBL1N` using the external reference number, vendor, and invoice date.

## Scenario C: Cost Object Required for Primary Cost Element (KI 235)

### Symptoms
- FI posting to a P&L expense account fails with `KI 235` (`KI235`) stating the account requires an assignment to a Controlling (CO) object.

### Read-Only Diagnostic Checklist
1. Identify the G/L account / primary cost element from the error message.
2. Check the field status group of the G/L account in `FS00` (display mode) to see which CO objects are allowed (cost center, internal order, WBS element).
3. Request the valid cost center or internal order from the business requester (do not guess).
4. Escalate to CO support if automatic account assignment (`OKB9` review) is expected for the posting key/business area.

## Authorization Check Tip
- Whenever an FI transaction fails with an authorization error immediately after execution, ask the analyst/user to capture `SU53` output before raising an access ticket.
