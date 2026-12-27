# FI Runbook: Posting Period, Customer Master Extension & CO Assignment Errors

> **Educational Sample Material — Not Official SAP Documentation.**
> Originally authored for OpsIQ development and testing. Contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps and message definitions manually in your target SAP release (`SE91` / SAP Help Portal).

## 1. Purpose and Scope
- **Purpose:** Guide L1/L2 SAP support analysts through safe, read-only triage for common Financial Accounting (FI) posting errors and clarify a frequently confused batch-input message (`FB 008` vs. transaction `FB08`).
- **SAP Module & Business Processes:** `FI` (Financial Accounting — General Ledger, AP/AR) with cross-module touchpoints to `MM`, `SD`, `AA`, and `CO`.
- **In-Scope Message Identifiers:** `F5 201` (`F5201`), `F5 102` (`F5102`), `KI 235` (`KI235`), and informational clarification note on `FB 008` (`FB008`) vs. transaction `FB08`.
- **Withheld / Deferred Topics:** Document-balance and duplicate-invoice message numbers are intentionally withheld from this runbook until exact message definitions and placeholders are independently verified in `SE91` / SAP Help Portal. *(Prior erroneous references to `F5 102` and `FB 008` as balance/duplicate errors were removed in Phase 7.2.)*
- **Release Applicability:** Applies to **SAP ECC** and **SAP S/4HANA** unless explicitly noted per scenario (master-data transactions differ significantly between releases).

---

## Scenario A: Posting Period Not Open (`F5 201`)

### Metadata & Error Meaning
- **Business Process:** Direct FI postings (`FB01`, `FB50`, `FB60`, `FB70`) and integrated postings from `MM` (`MIGO`/`MIRO`) or `SD` (`VF01`/`VF02` release to accounting).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`OB52` and `MMRV` apply in both).
- **Symptoms & Business Impact:** Users or batch jobs cannot post accounting documents for a target posting date. Month-end close, goods movements, or billing releases halt until the period is validated.
- **Verified Error Meaning:** `F5 201` (`F5201`) — *"Posting period & & is not open"* (or *"Period & of fiscal year & is not open for posting"*). The target fiscal period is closed for the company code's posting period variant and relevant account type.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Month-end close has not yet opened the new period in `OB52`, or the prior period was intentionally closed.
  - The posting date entered by the user falls in the wrong month/fiscal year.
  - Authorization group restriction in Period Interval 1/2 blocks standard users while allowing authorized close staff.
  - For integrated `MM` postings, the `FI` period and `MM` period (`MMRV`) are misaligned.

### Ordered Read-Only Investigation Steps
1. Capture the exact **company code**, **posting date**, **fiscal year**, **account type** (`+`, `A`, `D`, `K`, `M`, `S`), and full message text.
2. Inspect `OB52` in **display mode** for the company code's posting period variant.
3. Check **Period Interval 1** (standard users), **Period Interval 2** (special periods / authorized users), and the **Authorization Group** column.
4. For integrated `MM` goods movements, check the open `MM` period in `MMRV` (display mode).
5. If an authorization error occurs immediately when opening `OB52` or posting, capture `SU53` output before requesting access.

### Expected Normal vs. Abnormal Findings
- **Normal:** Target posting period falls cleanly inside Interval 1 (or Interval 2 for authorized close staff) for both `+` and the specific account type (`A`/`D`/`K`/`M`/`S`), and matches `MMRV` for `MM` postings.
- **Abnormal:** Target period sits outside the open `From/To` range, authorization group restricts the user, or `MM` period is open while `FI` period is closed (or vice versa).

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *User action:* Correct the posting date if the user entered the wrong date.
- *Finance Controller / Authorized Admin:* Update the posting period interval in `OB52` only with documented month-end governance approval.

### Validation Steps
1. Re-display `OB52` to confirm approved period range and account types remain compliant with close controls.
2. Have the business user re-attempt the posting and verify the accounting document number is generated in `FB03`.

### Escalation Information
- Company code, posting period variant, fiscal year, account type, intended posting date, screenshot of `OB52` display (read-only), and `MMRV` status if integrated.

### Source References & Verification Status
- **Status:** Verified concept and short text via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact placeholder wording in target system `SE91` (class `F5`, number `201`).

---

## Scenario B: Customer Not Defined in Company Code (`F5 102`)

### Metadata & Error Meaning
- **Business Process:** SD-to-FI billing release (`VF01`/`VF02`), payment runs (`F110`), Electronic Bank Statement / Lockbox clearing, intercompany billing, special G/L / down payments, and automatic clearing.
- **Release Applicability:** **Differs by release — verify deployment!**
  - **SAP ECC:** Customer master displayed/maintained via `XD03` / `XD02` / `XD01`.
  - **SAP S/4HANA:** Traditional `XD01`–`XD03` UIs are unavailable/redirected; use **Business Partner (`BP`)** with Customer-Vendor Integration (CVI) and role **`FLCU00`** (*Customer — Financial Accounting*).
- **Symptoms & Business Impact:** Accounting posting, billing release, payment run, or cash application fails with `F5 102` when referencing a customer number in a company code.
- **Verified Error Meaning:** `F5 102` (`F5102`) — *"Customer & is not defined in company code &"*. The customer master record lacks a Company Code segment in the target company code.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Customer exists at General / Sales Area level (or in another company code) but was never extended to the target company code.
  - In S/4HANA, the Business Partner lacks role **`FLCU00`** or its Company Code segment (e.g., reconciliation account) is incomplete.
  - For SD billing release, organizational mapping (Sales Organization → Company Code) directs the posting to an unexpected company code.
  - For EBS / Lockbox clearing, posting rules or search strings resolve to the wrong customer account or company code.

### Ordered Read-Only Investigation Steps
1. Record the exact **customer number**, **company code**, and originating transaction/program from message `F5 102`.
2. **In SAP ECC:** Open `XD03` (display mode) for the customer and company code to check whether Company Code data exists.
3. **In SAP S/4HANA:** Open transaction `BP` (display mode), confirm whether role **`FLCU00`** (*Customer — Financial Accounting*) is assigned, and inspect the **Company Code** tab for the target company code.
4. For SD billing release errors, check which company code is assigned to the billing document's sales organization in `VF03` header data.
5. For EBS / Lockbox failures, review the rule/interpretation mapping with FI cash-application support before changing master data.

### Expected Normal vs. Abnormal Findings
- **Normal:** Customer exists in the target company code with role `FLCU00` (S/4HANA) / Company Code view (ECC), including a valid reconciliation account.
- **Abnormal:** Company Code view is missing (ECC: `XD03` reports customer not created in company code; S/4HANA: `FLCU00` role or target company code segment absent), or posting targets the wrong company code.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *Master Data Team (approved request):* Extend the customer to the target company code (**ECC:** `XD01`/`XD02`; **S/4HANA:** `BP` adding role `FLCU00` and maintaining Company Code data such as reconciliation account).
- *SD/FI Config (if wrong company code):* Correct organizational assignment or EBS posting rule after root-cause review.

### Validation Steps
1. Confirm the Company Code segment displays cleanly in `XD03` (ECC) or `BP` → `FLCU00` (S/4HANA).
2. Re-attempt the failed posting or billing release and verify the FI document in `FB03`.

### Escalation Information
- Customer/BP number, target company code, originating transaction (`VF02`/`F110`/EBS), release (`ECC` vs `S/4HANA`), and screenshot of missing Company Code segment.

### Source References & Verification Status
- **Status:** Verified concept, short text, and ECC/S/4HANA `BP`/`FLCU00` applicability via SAP documentation summaries and SAP S/4HANA Simplification List references (Phase 7.1). Verify exact `SE91` wording (class `F5`, number `102`) in your system.

---

## Scenario C: Cost Object Required for Cost Element (`KI 235`)

### Metadata & Error Meaning
- **Business Process:** Manual FI postings (`FB01`, `FB50`, `FB60`), integrated `MM` goods movements (`MIGO`), `SD` billing release, and Asset Accounting runs (`AFAB`) posting to a cost-accounting-relevant P&L account.
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** Posting to an expense/revenue G/L account stops because no Controlling (CO) account assignment was provided or automatically derived.
- **Verified Error Meaning:** `KI 235` (`KI235`) — *"Account & requires an assignment to a CO object"*. The G/L account is relevant to cost accounting (primary cost/revenue element) and requires a CO object (cost center, internal order, WBS element, sales order item, or profitability segment).
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - User omitted a required cost center / internal order on a manual FI line item.
  - Automated posting (`MIGO`, `AFAB`, SD/FI interface) lacks a default account assignment rule in `OKB9`.
  - A CO substitution rule (`OKC9`) clears or overrides the expected CO object.
  - Field status group settings on the G/L account (`FS00`) do not match the posting scenario.

### Ordered Read-Only Investigation Steps
1. Identify the exact **G/L account** and **company code** from message `KI 235`.
2. Inspect the G/L account master in `FS00` (display mode) to verify cost-element relevance and field status group.
3. For manual postings, check whether the business requester supplied an approved CO object (do **not** guess).
4. For automated postings (`MIGO`, `AFAB`, billing release), inspect `OKB9` (display mode) for default account assignments and review `OKC9` substitution rules with CO support if unexpected overriding occurs.

### Expected Normal vs. Abnormal Findings
- **Normal:** Manual line item carries a valid, active CO object allowed by `FS00`, or automated posting resolves cleanly via `OKB9` / asset master data.
- **Abnormal:** CO object field is blank or blocked by field status, or no `OKB9` default exists for an automated posting.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *User / Finance:* Supply the approved cost center, internal order, or WBS element on manual entries.
- *CO Administrator:* Maintain approved default account assignment in `OKB9`, or update asset master / `OKC9` substitution after change control.

### Validation Steps
1. Confirm posting completes without `KI 235` and displays the expected CO object in `FB03` (and CO line items where authorized).

### Escalation Information
- G/L account, company code, business transaction/source module (`FI`/`MM`/`SD`/`AA`), posting key, and screenshot of `FS00` / `OKB9` display.

### Source References & Verification Status
- **Status:** Verified concept and short text via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact `SE91` wording (class `KI`, number `235`) in your target release.

---

## Informational Clarification: Message `FB 008` vs. Transaction Code `FB08`

> **Do Not Confuse These Two Identifiers.**
> - **Message `FB 008` (`FB008`)** — Verified informational Batch Input **status message**: *"Session & session name & was created"*. Generated by legacy FI batch-input / data-transfer programs (such as `RFBIBL00`, `RFBIKR00`, `RFBIDE00`) to confirm a session was queued. It is **not** an accounting balance error or posting failure; postings have not yet executed until processed in `SM35` (*Foreground*, *Display errors only*, or *Background*).
> - **Transaction Code `FB08`** — Standard SAP FI transaction to **Reverse an Accounting Document**. If a reversal fails because items are already cleared, check document clearing status before escalating.
> - **Release Note:** Legacy Batch Input (`RFBIBL00` / `SM35`) exists in ECC and remains present in many S/4HANA systems, though modern S/4HANA migrations favor SAP S/4HANA Migration Cockpit / APIs.
