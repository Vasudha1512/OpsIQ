# SD Runbook: Billing Copy Control, Accounting Release & Delivery Reference Checks

> **Educational Sample Material — Not Official SAP Documentation.**
> Originally authored for OpsIQ development and testing. Contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps and message definitions manually in your target SAP release (`SE91` / SAP Help Portal).

## 1. Purpose and Scope
- **Purpose:** Provide L1/L2 SAP support analysts with safe, read-only diagnostics for common SD billing errors (`VF 050`, `VF 003`), clearly separate release-specific credit management differences (`ECC` vs. `S/4HANA`), and explicitly flag `VL 012` as pending authoritative verification.
- **SAP Module & Business Processes:** `SD` (Sales and Distribution — Order-to-Cash Billing, FI Interface, Delivery Reference).
- **In-Scope Message Identifiers:** `VF 050` (`VF050`), `VF 003` (`VF003`), and verification-pending placeholder for `VL 012` (`VL012`).
- **Release Applicability:** Applies to **SAP ECC** and **SAP S/4HANA**, with explicit release caveats for Credit Management (`FD32` vs. `UKM_BP` / `BP`).

---

## Scenario A: Billing Document Saved Without Accounting Document (`VF 050` / `VFX3`)

### Metadata & Error Meaning
- **Business Process:** SD Billing creation (`VF01`/`VF04`) and release to Financial Accounting (`VF02`/`VFX3`).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** Billing document number is created and visible in `VF03`, but accounting status shows *Accounting document not created*. The invoice sits blocked in `VFX3`, delaying revenue recognition and customer AR posting.
- **Verified Error Meaning:** `VF 050` (`VF050`) — *"Document & saved (no accounting document generated)"*. SD saved the billing document, but the SD-to-FI interface did not create an FI document.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Missing revenue G/L account mapping in `VKOA` for the chart of accounts, sales org, customer/material account assignment groups, and condition account key.
  - Intentional posting block set on the billing type configuration (`VOFA`).
  - Tax code / tax jurisdiction determination failure or missing tax G/L account.
  - FI posting period closed (`OB52` / `F5 201`), missing CO object (`KI 235`), or customer not extended in the company code (`F5 102`).
  - Missing or invalid currency exchange rate.

### Ordered Read-Only Investigation Steps
1. Open the billing document in `VF03` and check the **Header → Posting Status** and **`Edit → Log`** (or release log) to identify the exact downstream FI/CO error message.
2. In `VF03`, navigate to **`Environment → Account determination analysis → Revenue accounts`** and record: Chart of Accounts, Sales Organization, Customer Account Assignment Group, Material Account Assignment Group, and Condition Account Key (e.g., `ERL`, `ERS`, `MWS`).
3. Check `VKOA` (display mode) for an entry matching the exact key combination captured above.
4. Check `VOFA` (display mode) or ask SD config support to confirm whether the billing type enforces a manual posting block.
5. Check `OB52` (display mode) for the billing date's FI posting period and cross-check any downstream FI/CO messages (`F5 201`, `F5 102`, `KI 235`).

### Expected Normal vs. Abnormal Findings
- **Normal:** Billing log shows no blocking FI/CO errors, `VKOA` resolves a valid revenue G/L account, `OB52` is open, and `VOFA` posting block is off (if auto-release is expected).
- **Abnormal:** Account determination analysis shows *No G/L account found*, `Edit → Log` reveals a downstream FI/CO/tax error, or `VOFA` posting block intentionally holds release pending review.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *SD/FI Config Team:* Maintain missing `VKOA` mapping, tax determination, or `VOFA` setting via approved change control.
- *Authorized Analyst / Billing Admin:* Once the root cause is resolved, release the billing document to accounting via `VF02` (Release to Accounting) or `VFX3`. Do not force-release blindly while root errors remain.

### Validation Steps
1. Open `VF03` and confirm posting status updates to *Accounting document has been created*.
2. Verify the linked FI accounting document number via `VF03` → *Accounting* (or `FB03`).

### Escalation Information
- Billing document number, billing type, sales org, billing date, full `Edit → Log` error text, Account Determination Analysis screenshot, and customer/material account assignment groups.

### Source References & Verification Status
- **Status:** Verified concept and short text via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact `SE91` wording (class `VF`, number `050`) in your target release.

---

## Scenario B: Item Category Cannot Be Invoiced With Billing Type (`VF 003`)

### Metadata & Error Meaning
- **Business Process:** Order-related billing (**`VTFA`**: Sales Document → Billing Document) and delivery-related billing (**`VTFL`**: Delivery Document → Billing Document) in `VF01` / `VF04`.
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`VF01`, `VF04`, `VTFA`, `VTFL`, `VOV7` remain standard).
- **Symptoms & Business Impact:** Billing creation fails for one or more line items with message `VF 003`. Invoices cannot be issued until item-category copy control or billing relevance matches the process.
- **Verified Error Meaning:** `VF 003` (`VF003`) — *"Item category & & cannot be invoiced with billing type &"*. The source document item category is not permitted or not configured to copy into the target billing document type.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Missing **item-level Copy Control** entry for the source document type + target billing type + item category (**`VTFA`** for order-related billing; **`VTFL`** for delivery-related billing).
  - Unexpected item category determined on the source sales order or delivery (`VOV4` / `VOV7`).
  - Billing relevance (`FKREL` in `VOV7`) conflicts with the billing method (e.g., blank billing relevance for text/free sub-items unexpectedly selected during billing).
  - Lower-level BOM / sales-kit sub-items carry an item category lacking copy control mapping.

### Ordered Read-Only Investigation Steps
1. Record the exact **source document type**, **item category** (e.g., `TAN`, `TAD`, or custom `Z*`), and **target billing type** (e.g., `F2`, `G2`, `L2`) shown in message `VF 003`.
2. Open the preceding sales order in `VA03` (and outbound delivery in `VL03N` if delivery-related) to confirm each line's actual item category and whether it *should* be billed.
3. Determine whether the scenario is **order-related** (no delivery; e.g., services, debit/credit memos) or **delivery-related** (physical shipment after PGI).
4. Inspect **item-level Copy Control** in display mode:
   - **`VTFA`** — *Copying control: Sales document to billing document* (order-related billing).
   - **`VTFL`** — *Copying control: Delivery document to billing document* (delivery-related billing).
5. Inspect item category **`VOV7`** (display mode) to verify the `Billing relevance` (`FKREL`) setting matches order-related vs. delivery-related vs. non-billable intent.

### Expected Normal vs. Abnormal Findings
- **Normal:** Billable item categories appear in the matching `VTFA` (order-related) or `VTFL` (delivery-related) item-level table with valid copying requirements and billing relevance (`FKREL`).
- **Abnormal:** Target item category is absent from `VTFA`/`VTFL`, or a non-billable item / unexpected item category is being picked up for invoicing.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *SD Functional / Config Team:* Add the missing item-level copy control entry in `VTFA` (order-related) or `VTFL` (delivery-related), or correct `VOV7` billing relevance / `VOV4` determination via change control and transport.

### Validation Steps
1. Confirm the transported/updated entry exists in `VTFA` or `VTFL` (item level).
2. Re-run billing creation in `VF01` (or test in QA/sandbox first) and verify expected lines invoice without `VF 003`.

### Escalation Information
- Source sales order / delivery number and document type, line item number, item category, target billing type, whether order-related (`VTFA`) or delivery-related (`VTFL`), and screenshot of `VOV7` billing relevance.

### Source References & Verification Status
- **Status:** Verified `VF 003` concept/short text and independently verified **`VTFA` (Sales Document → Billing)** vs. **`VTFL` (Delivery Document → Billing)** mapping (Phase 7.1 & Phase 7.2 research). Confirm exact `SE91` wording (class `VF`, number `003`) in your target release.

---

## Scenario C: Delivery Reference Verification & `VL 012` Status (Verification Pending)

### Metadata & Verification Caveat
- **Business Process:** Outbound delivery creation (`VL01N`) and shipping/credit checks.
- **Verification Status for `VL 012`:** **REQUIRES FURTHER AUTHORITATIVE VERIFICATION — DO NOT TREAT AS FINAL.**
  - *Prior Claim Removed:* The earlier Phase 2 sample text attributing `VL 012` to *"delivery block, incomplete log, or credit status"* was **removed in Phase 7.2 because it is unsupported**.
  - *Current Status:* A third-party message mirror suggests `VL 012` concerns delivery-type order-reference requirements (`OVLK` / table `TVLK`), but the exact `SE91` message text has **not yet been verified directly** against an official SAP Help Portal page or live SAP system. Confirm class `VL`, number `012` in `SE91` before relying on it.

### General Read-Only Delivery Reference & Credit-Check Notes (Release-Scoped)
1. **Delivery Order Reference:** If a delivery creation fails citing a missing order reference, inspect the sales document flow (`VA03`) and review delivery type settings in `OVLK` (display mode) with SD/LE support to verify whether a preceding sales order is required.
2. **Release-Scoped Credit Management Checks (Do Not Conflate Releases):**
   - **SAP ECC (`FI-AR-CR`):** Classic credit master data is displayed/maintained in `FD32` (credit limit / risk category) and blocked SD documents are managed via `VKM1`–`VKM5` (e.g., `VKM3`/`VKM4`).
   - **SAP S/4HANA (`FIN-FSCM-CR` — SAP Credit Management):** Classic `FI-AR-CR` / `FD32` is **not available** per the S/4HANA Simplification List; credit profiles, limits, and segments are maintained on Business Partners via **`UKM_BP`** / **`BP`** (role `UKM000`), and blocked SD document decisions move to **`UKM_MY_DCDS`** / **`UKM_CASE`** (confirm exact tools enabled in your S/4HANA release).

### Escalation Information
- Delivery type, `VL01N` / `VL03N` screenshot, exact `SE91` message text captured from the user's SAP system, release (`ECC` vs. `S/4HANA`), and credit management component in use (`FI-AR-CR` vs. `FIN-FSCM-CR`).

### Source References & Verification Status
- **Status:** `VL 012` exact short text **UNVERIFIED** on official `help.sap.com` / `SE91` (withheld intentionally). `FD32` → `UKM_BP` / `BP` S/4HANA Simplification List distinctions verified via `sap.com` summaries (Phase 7.1).
