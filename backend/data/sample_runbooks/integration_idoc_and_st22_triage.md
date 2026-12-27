# Integration & ABAP Runtime Runbook: Inbound IDoc Status Triage & ST22 Short Dump Triage

> **Educational Sample Material — Not Official SAP Documentation.**
> Originally authored for OpsIQ development and testing. Contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps manually in your target SAP release.
>
> **Note on Future Separation:** This document currently hosts two distinct domains (`INTEGRATION` IDoc processing and `ABAP` `ST22` short dumps) kept clearly separated below. They are structured for clean future splitting into dedicated `INTEGRATION`, `ABAP`, and `BASIS` runbooks in Phase 7.3.

## 1. Purpose and Scope
- **Purpose:** Guide L1/L2 analysts through safe, read-only first-level triage of inbound IDoc failures (`WE02`/`WE05`) and ABAP runtime errors (`ST22`).
- **SAP Modules & Business Processes:**
  - **Scenario A:** `INTEGRATION` (`ALE` / `EDI` inbound IDoc processing to `MM`/`SD`/`FI` applications).
  - **Scenario B:** `ABAP` / `BASIS` (`ST22` runtime error / short dump and cancelled `SM37` background job triage).
- **In-Scope Identifiers:** IDoc statuses `51`, `64`, `53` (success reference); `ST22` runtime errors (`TIME_OUT`, `DBSQL_SQL_ERROR`, `TSV_TNEW_PAGE_ALLOC_FAILED`, `OBJECTS_OBJREF_NOT_ASSIGNED`).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`WE02`, `WE05`, `BD87`, `SLG1`, `ST22`, `SM37`, `SM21`, `SMQ2`, `SU53` apply in both).
- **Safety Boundary:** Potentially modifying tools (such as `WE19` IDoc editing/test tool or `BD87` reprocessing) are **never** read-only triage steps and must only be executed by authorized staff after root cause confirmation.

---

## Scenario A: Inbound IDoc Status 51 & 64 Triage (`INTEGRATION`)

### Metadata & Verified Status Meanings
- **Business Process:** Automated inbound `ALE` / `EDI` business document creation (sales orders, purchase orders, invoices, master data).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** External transactions from middleware/partners fail to create downstream SAP documents, causing delayed orders, invoices, or master-data syncs.
- **Verified Status Definitions:**
  - **Status `64`** — *"IDoc ready to be transferred to application"*. The IDoc was stored in SAP, but inbound application posting has not yet executed (common for background/batch processing modes).
  - **Status `51`** — *"Application document not posted"*. Application processing ran and rolled back due to a business, master-data, or configuration error.
  - **Status `53`** *(success reference)* — *"Application document posted"*. Confirms downstream posting succeeded and typically logs the created document number.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Master-data gaps (material/customer/vendor missing or not extended to target org/company code).
  - Missing or invalid mandatory segment data (units of measure, dates, tax codes, partner functions).
  - Underlying functional validation failure (`MM`, `SD`, or `FI`, e.g., `M7 021`, `VF 003`, `F5 201`, `F5 102`, `KI 235`).
  - Temporary table lock or concurrent background processing conflict.
  - Partner profile / inbound queue backlog leaving IDocs waiting in status `64` (`SMQ2` / batch job schedule).

### Ordered Read-Only Investigation Steps
1. Open `WE02` or `WE05` (display mode) and filter by date/time, message type, direction (Inbound = `2`), and status (`51` or `64`).
2. Record the **IDoc number**, **message type**, **basic type**, and **partner number**.
3. Expand **Status Records** and read the **exact error message text, message class, and message number** on the latest status `51` record (or inspect waiting time if status `64`).
4. Inspect **Data Records** (read-only) for the segment referenced by the error message.
5. Cross-check whether the inner message belongs to an `MM`, `SD`, or `FI` business rule (handoff to the functional runbook rather than treating it solely as an Integration defect).
6. Check `SLG1` (application log, read-only) or `SMQ2` (inbound queue display, read-only) if multiple IDocs are stuck in status `64` or show lock/queue issues.

### Expected Normal vs. Abnormal Findings
- **Normal:** Inbound IDocs transition cleanly from `64` (ready) to **`53`** (*Application document posted*) with a created application document number in Status Records.
- **Abnormal:** IDocs remain stuck in `64` beyond normal batch intervals (queue/job delay) or terminate in `51` with a specific business/data error message in Status Records.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *Functional / Master Data Team:* Fix the root master-data, mapping, or configuration error in SAP or the source/middleware system first.
- *Authorized Integration Admin:* Reprocess corrected IDocs via **`BD87`** only after confirming the root cause is resolved (do **not** blindly reprocess status `51` failures).

### Validation Steps
1. Confirm the reprocessed (or resent) IDoc reaches **status `53`** in `WE02`/`WE05`.
2. Record and verify the created downstream business document number (e.g., PO, SO, or FI document) in its respective display transaction.

### Escalation Information
- IDoc number(s), message type, basic type, partner number, timestamp, exact status `51` message class/number/text, affected segment name (do not share secrets/PII unnecessarily), and count of impacted IDocs in `51`/`64`.

### Source References & Verification Status
- **Status:** Verified inbound IDoc statuses `51`, `64`, and `53` via SAP documentation and SAP Community summaries (Phase 7.1).

---

## Scenario B: Initial ABAP Short Dump Triage (`ABAP` / `BASIS`)

### Metadata & Scope Separation
- **Business Process:** Foreground user termination screens or cancelled background jobs (`SM37`) producing an ABAP runtime error in `ST22`.
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** Program terminates abruptly without committing work, interrupting business reporting, postings, or scheduled batch jobs.
- **Verified Runtime Error Indicators (Examples):**
  - `TIME_OUT` — Dialog work process exceeded maximum dialog runtime limit.
  - `TSV_TNEW_PAGE_ALLOC_FAILED` — Internal table exhausted allocated extended/heap memory.
  - `DBSQL_SQL_ERROR` — Database-level SQL error returned during Open SQL execution.
  - `OBJECTS_OBJREF_NOT_ASSIGNED` — Unassigned object reference (null reference dereference).
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Overly broad selection-screen parameters (missing date range or org filters) causing `TIME_OUT` or memory exhaustion.
  - Defect or missing null check in custom `Z`/`Y` code (or version mismatch after transport).
  - Database space/lock/deadlock or SQL constraint error (`DBSQL_SQL_ERROR`).
  - Authorization or system-resource issue coinciding with `SM21` system log events.

### Ordered Read-Only Investigation Steps
1. Open `ST22` (display mode) and filter by **user**, **date/time**, and **program/job name**.
2. Record the exact **Runtime Error** name, **Exception** (if listed), **Terminated Program / Include**, **line number**, **user ID**, **client**, and **application server**.
3. Check whether the terminated program is **custom (`Z`/`Y` namespace)** or **standard SAP code**.
4. If linked to a background job, inspect the job log in `SM37` (display mode) for step parameters and cancellation timestamp.
5. Check `SM21` (system log, display mode) around the exact timestamp for memory, lock, or database alerts.
6. For `TIME_OUT` or `TSV_TNEW_PAGE_ALLOC_FAILED`, capture the report's selection criteria / date range (do **not** rerun heavy reports blindly in Production).
7. For `DBSQL_SQL_ERROR`, copy the exact database error code and table name from the dump header for Basis/DBA review.

### Expected Normal vs. Abnormal Findings
- **Normal:** Reports/jobs finish cleanly within runtime limits with no new `ST22` entries or `SM21` critical alerts.
- **Abnormal:** Repeatable `ST22` dumps tied to a specific custom program line, broad selection range, memory exhaustion event, or database error code.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *User / Operations:* Narrow selection parameters or schedule long-running reports as approved background jobs (`SM37`).
- *ABAP Development Team:* Investigate and patch defects in custom `Z`/`Y` code via dev → QA → transport governance.
- *Basis / DBA:* Address system memory/DB errors identified in `SM21` / `DBSQL_SQL_ERROR`.

### Validation Steps
1. Verify fix or adjusted selection parameters in QA/non-production first where applicable.
2. Confirm subsequent execution finishes without generating matching `ST22` entries and check `SM37` status is *Finished*.

### Escalation Information
- Exact `ST22` Runtime Error name, exception, date/time, client, application server, user ID, custom vs. standard program name + include + line number, `SM37` job name (if applicable), and relevant `SM21` log excerpts.

### Source References & Verification Status
- **Status:** Verified standard `ST22` / `SM37` / `SM21` triage practices and runtime error concepts (Phase 7.1). Verify specific dump details against the target SAP system's `ST22` log text.
