# Integration & BASIS Runbook: IDoc Status 51 & ABAP Short Dump Triage

> **Educational Sample Material — Not Official SAP Documentation.**
> This runbook is originally authored for OpsIQ development and testing. It contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps manually in your SAP environment.

## Module & Scope
- **SAP Module:** INTEGRATION / ABAP / BASIS
- **Common Error Indicators:** IDoc status 51, IDoc status 64, ST22 dumps (`TIME_OUT`, `DBSQL_SQL_ERROR`, `TSV_TNEW_PAGE_ALLOC_FAILED`)
- **Reference T-Codes (read-only verification first):** WE02, WE05, BD87, SM37, SM21, SM58, SMQ1, SMQ2, ST22, SU53

## Scenario A: Inbound IDoc Failed With Application Error (IDoc Status 51)

### Symptoms
- Inbound IDoc stops in **status 51** (*Application document not posted*) in `WE02` or `WE05`.
- Downstream business documents (sales order, purchase order, invoice, or material update) were not created.

### Read-Only Diagnostic Checklist
1. Locate the IDoc number, message type, basic type, and partner number in `WE02` / `WE05`.
2. Open the **Status Records** folder and read the exact error message text, message class, and message number inside the status 51 entry.
3. Inspect the **Data Records** segment referenced by the error (e.g., missing material number, invalid unit of measure, closed posting period, or wrong partner function).
4. Cross-check whether the root message matches an MM, SD, or FI business validation (e.g., `M7 021`, `VF 003`, or `KI 235`).
5. Confirm whether related IDocs are stuck in **status 64** (*IDoc ready to be transferred to application*) or queued in `SMQ2`.
6. Record findings before handing off to the functional owner—do **not** blindly reprocess via `BD87` without confirming the root data or config issue is resolved.

## Scenario B: Initial ABAP Short Dump Triage (ST22)

### Symptoms
- User receives a termination screen or a background job in `SM37` cancels with an ABAP runtime error.

### Read-Only Diagnostic Checklist
1. Open `ST22` (display mode) and filter by user, date/time, and program/job name.
2. Record the exact **Runtime Error** name (e.g., `TIME_OUT`, `DBSQL_SQL_ERROR`, `TSV_TNEW_PAGE_ALLOC_FAILED`, `OBJECTS_OBJREF_NOT_ASSIGNED`), **Exception** (if any), and **Terminated Program / Include**.
3. Check whether the error occurs in a **Z/Y custom program** or standard SAP code.
4. For `TIME_OUT`: inspect selection screen criteria, date range, and whether the report should be scheduled as a background job rather than foreground.
5. For `TSV_TNEW_PAGE_ALLOC_FAILED`: note approximate internal table volume / filter parameters and check `SM21` system log around the same timestamp for memory alerts.
6. For `DBSQL_SQL_ERROR`: copy the database error code and table name from the dump header before escalating to Basis/DBA.

### Escalation Information to Gather
- Runtime error name, date/time, user ID, client, and application server
- Custom vs. standard program name and line number shown in dump
- Selection parameters or background job name from `SM37`
