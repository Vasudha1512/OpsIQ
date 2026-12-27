# MM Runbook: Goods Movement Stock/Quantity Errors, Closed MM Periods & Purchasing Field Errors

> **Educational Sample Material — Not Official SAP Documentation.**
> Originally authored for OpsIQ development and testing. Contains no proprietary SAP documentation and references no official SAP Note numbers. Always verify steps and message definitions manually in your target SAP release (`SE91` / SAP Help Portal).

## 1. Purpose and Scope
- **Purpose:** Guide L1/L2 SAP support analysts through safe, read-only diagnostics for core Materials Management inventory-movement and purchasing-document errors.
- **SAP Module & Business Processes:** `MM` (`MM-IM` Inventory Management & `MM-PUR` Purchasing — Goods Receipt, Goods Issue, Transfer Postings, Purchase Requisitions, Purchase Orders).
- **In-Scope Message Identifiers:** `M7 021` (`M7021`), `M7 022` (`M7022`), `ME 083` (`ME083`), and closed `MM` posting period checks (`MMRV`).
- **Out of Scope (Removed in Phase 7.2):** `OBYC` automatic account determination was removed from this runbook's scope header because it requires its own dedicated `MM`/`FI` valuation runbook (`MIRO`/GR-IR/`OBYC`).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`MIGO` applies in both; note that legacy `MB1A`/`MB1B`/`MB1C`/`MB01`/`MB11`/`MB31`/`MBST` transactions are replaced by **`MIGO`** in SAP S/4HANA per the Simplification List).

---

## Scenario A: Deficit of Stock or Reference Quantity (`M7 021`)

### Metadata & Error Meaning
- **Business Process:** Goods Issue, Transfer Posting, Return Delivery, or GR Cancellation in `MIGO` (or legacy `MB*` transactions in **ECC only**).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`MIGO` is mandatory UI in S/4HANA; `BAPI_GOODSMVT_CREATE` for APIs).
- **Symptoms & Business Impact:** `MIGO` blocks posting with `M7 021` when the movement tries to consume, transfer, or reverse more stock/reference quantity than is currently available.
- **Verified Error Meaning:** `M7 021` (`M7021`) — *"Deficit of & & & &"* (common variants include *unrestricted-use stock*, *stock in quality inspection*, *blocked stock*, or `PU` purchasing-document GR quantity deficits during returns/cancellations).
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Stock exists physically or in total, but sits in **Quality Inspection** or **Blocked** status rather than **Unrestricted-Use**.
  - Requested quantity is reserved by another order or open outbound delivery (`MD04`).
  - Incorrect movement type, plant, storage location, batch, or special stock indicator (`E`, `K`, `Q`).
  - Posting date falls before an incoming goods receipt recorded in `MB51`.
  - For returns/cancellations against a PO (`PU`), reversing more quantity than previously received/available.
  - On Stock Transport Orders (STOs) or EWM-integrated plants, pending queue entries (`SMQ2`) leave stock-in-transit out of sync.

### Ordered Read-Only Investigation Steps
1. Record the exact **material**, **plant**, **storage location**, **batch**, **stock type**, **special stock indicator**, **movement type**, **quantity**, and **posting date** from `MIGO`.
2. Inspect current stock balances by stock type and batch in `MMBE` or `MB52`.
3. Check open reservations, orders, and deliveries in `MD04`.
4. Check recent material document history and posting dates in `MB51` (especially for GR cancellations or backdated movements).
5. If cancelling/returning against a PO, inspect PO History in `ME23N` (display mode).
6. If EWM/STO-integrated, note whether related inbound queue entries are stuck in `SMQ2` (coordinate with Integration/BASIS).

### Expected Normal vs. Abnormal Findings
- **Normal:** Available balance in the **exact** target stock type, plant, storage location, batch, and special stock segment is greater than or equal to the requested movement quantity on the posting date.
- **Abnormal:** Target stock type balance is zero/short (even if total stock appears sufficient in another status/batch), PO history shows insufficient GR quantity to reverse, or posting date precedes the GR date.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *Warehouse / Inventory Team:* Correct batch/storage location/posting date, or release stock from QI/blocked status through the proper business process (`QA32` / transfer posting) after physical verification.
- *Authorized MM Config:* Do not enable negative stock solely to bypass genuine inventory discrepancies.

### Validation Steps
1. Re-check `MMBE` / `MB52` to confirm balances reflect physical inventory.
2. Have the user re-post in `MIGO` and verify the resulting material document in `MB51` / `MIGO` (Display).

### Escalation Information
- Material, plant, storage location, batch, movement type, special stock indicator, requested vs. available quantity (`MMBE` screenshot), posting date, and PO/material doc number if returning/cancelling.

### Source References & Verification Status
- **Status:** Verified concept and short text pattern via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact `SE91` wording (class `M7`, number `021`) in your target release.

---

## Scenario B: Ordered Quantity Exceeded During Goods Receipt (`M7 022`)

### Metadata & Error Meaning
- **Business Process:** Goods Receipt against a Purchase Order (`ME23N`), Scheduling Agreement (`ME38`), Service Entry Sheet acceptance (`ML81N`), or inbound STO queue processing (`SMQ2`).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA** (`MIGO` / `ML81N`).
- **Symptoms & Business Impact:** Receiving staff cannot post a goods receipt because the entered quantity exceeds the open quantity on the purchasing document (plus permitted overdelivery tolerance).
- **Verified Error Meaning:** `M7 022` (`M7022`) — *"PU Ordered quantity exceeded by &"* (concept verified; exact placeholder wording varies by document context such as purchasing document vs. stock-in-transit — confirm in `SE91`).
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Cumulative received quantity plus the new GR exceeds the PO item quantity beyond the configured overdelivery tolerance.
  - Prior GR was already posted (duplicate delivery receipt attempt or unrecorded cancellation).
  - Unit-of-measure mismatch (e.g., entering pieces instead of cases/pallets).
  - Scheduling agreement schedule lines do not yet cover the delivered quantity (`ME38`).
  - Pending inbound delivery / confirmation discrepancy (`SMQ2` / EWM sync).

### Ordered Read-Only Investigation Steps
1. Capture the **PO / scheduling agreement number**, **line item**, **entered GR quantity & UoM**, and full `M7 022` message text.
2. Open the PO in `ME23N` (display mode) and inspect:
   - **Item Quantity & Order Unit** vs. **PO History** (all prior GRs, cancellations, and inbound deliveries).
   - **Delivery Tab** — check **Overdelivery Tolerance (%)**, **Unlimited Overdelivery** flag, and **Delivery Completed** indicator.
3. Verify the physical packing slip / vendor delivery note against what was entered in `MIGO` (rule out duplicate entry or UoM conversion error).
4. For scheduling agreements, review open schedule lines in `ME38` (display mode).

### Expected Normal vs. Abnormal Findings
- **Normal:** Cumulative GR + new GR stays within `PO Quantity × (1 + Overdelivery Tolerance %)`, or *Unlimited* overdelivery is explicitly authorized, and UoM matches the PO.
- **Abnormal:** Entered quantity exceeds open PO quantity + tolerance, a prior GR already recorded the same shipment, or UoM/conversion factor differs from the vendor slip.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *Warehouse / Receiving:* Correct the entered quantity or UoM to match actual goods received.
- *Authorized Buyer / Procurement:* Increase PO item quantity or update the overdelivery tolerance on the **Delivery** tab in `ME22N` (subject to approval/release strategy).
- *MM Config (system-wide policy only):* Message control for `M7 022` (`E` vs. `W`) is maintained in **`OMCQ`**, though certain program checks remain hard-coded — never weaken system controls without business sign-off.

### Validation Steps
1. Confirm updated PO quantity/tolerance in `ME23N` (or corrected GR quantity).
2. Re-attempt GR posting in `MIGO` and verify PO History reflects accurate cumulative received quantity.

### Escalation Information
- PO / scheduling agreement number, line item, ordered vs. previously received vs. attempted quantity, UoM, Delivery-tab tolerance screenshot, and vendor packing slip reference.

### Source References & Verification Status
- **Status:** Verified concept (`PU Ordered quantity exceeded by &`, `OMCQ` message control, `ME38` / `ML81N` / `SMQ2` applicability) via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact placeholder variants in `SE91` (class `M7`, number `022`).

---

## Scenario C: Closed Materials Management Posting Period (`MMRV`)

### Metadata & Error Meaning
- **Business Process:** Goods receipts, goods issues, and transfer postings in `MIGO`.
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** Inventory movements fail because the posting date belongs to a closed `MM` period. Analysts frequently confuse `MM` periods (`MMRV`/`MMPV`) with `FI` posting periods (`OB52`).
- **Verified Error Meaning:** Period-control validation blocks inventory postings outside the allowed current/previous `MM` period for the company code.
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - Month-end rollover (`MMPV`) has not yet opened the new `MM` period, or the prior period is closed with *allow back-posting* turned off.
  - User entered an outdated/incorrect posting date.
  - `MM` period is open while `FI` period (`OB52`) is closed (or vice versa).

### Ordered Read-Only Investigation Steps
1. Record the **company code**, **intended posting date**, and **document date**.
2. Run `MMRV` in **display/check mode** for the company code to confirm the current open `MM` period, previous period, and whether *allow posting to previous period* is enabled.
3. Independently check `OB52` (display mode) for the corresponding `FI` posting period (see FI Runbook `F5 201`).

### Expected Normal vs. Abnormal Findings
- **Normal:** Posting date falls in the current open `MM` period (or previous period when back-posting is allowed) **and** the matching `FI` period in `OB52` is open.
- **Abnormal:** Posting date falls in a closed `MM` period, or `MM` and `FI` periods are misaligned.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *User:* Correct the posting date if entered in error.
- *Authorized MM/Finance Admin:* Period close/rollover (`MMPV`) must **only** be executed by authorized staff following month-end governance (never reversibly improvised).

### Validation Steps
1. Confirm `MMRV` and `OB52` reflect approved open periods.
2. Verify user can post in `MIGO` and inspect the material document in `MB51`.

### Escalation Information
- Company code, exact error message, intended posting date, `MMRV` screenshot, and `OB52` display screenshot.

### Source References & Verification Status
- **Status:** Verified standard SAP MM/FI period check workflow (`MMRV`, `MMPV`, `OB52`).

---

## Scenario D: Mandatory Field Missing on Purchasing Document (`ME 083`)

### Metadata & Error Meaning
- **Business Process:** Creating or changing **Purchase Orders** (`ME21N`/`ME22N`), **Purchase Requisitions** (`ME51N`/`ME52N`), and Purchasing **BAPIs** (`BAPI_PO_CREATE1`, `BAPI_PR_CREATE`).
- **Release Applicability:** Both **SAP ECC** and **SAP S/4HANA**.
- **Symptoms & Business Impact:** Saving a PO, PR, or automated BAPI payload fails with `ME 083`, reporting a specific missing mandatory field.
- **Verified Error Meaning:** `ME 083` (`ME083`) — Dynamic required-field message: *"Enter &"* (e.g., *Enter Valuation Price*, *Enter Purchasing Org*, *Enter G/L Account*, *Enter Vendor*, *Enter Requisitioner*).
- **Possible Causes (Unconfirmed Hypotheses — Verify Manually):**
  - User left a required header/item field blank (e.g., material group, plant, storage location, valuation price, or tax code).
  - Account assignment category (e.g., `K` cost center, `F` order, `A` asset) requires additional account assignment fields.
  - Automated BAPI/interface payload omitted a field enforced by purchasing field-selection configuration.
  - Field-selection group rules differ by document type or item category.

### Ordered Read-Only Investigation Steps
1. Record the **exact field name** dynamically displayed after *"Enter"* in `ME 083` and the **document type** (PO vs. PR vs. BAPI call).
2. Inspect the offending document/item in `ME23N` (PO) or `ME53N` (PR) in **display mode** and check header, item, and **Account Assignment** tabs.
3. Compare against a recently saved valid PO/PR with the same **document type**, **item category**, **account assignment category**, and **company code/plant**.
4. For interface/BAPI errors, inspect the incoming payload segment for the exact omitted field (coordinate with Integration support).

### Expected Normal vs. Abnormal Findings
- **Normal:** All mandatory fields required by the document type, item category, and account assignment category are populated consistently with valid comparison documents.
- **Abnormal:** One or more required fields are blank, or a field-selection rule unexpectedly marks a field mandatory for that transaction/BAPI.

### Resolution Options (Administrative / Configuration Actions — Not Read-Only)
- *User / Buyer:* Populate the missing valid business value (do not invent prices, G/L accounts, or cost centers).
- *Integration / Dev:* Map the missing field in the upstream BAPI/interface payload.
- *MM Config Team:* Review field-selection settings only if the requirement itself is incorrect.

### Validation Steps
1. Confirm the document saves cleanly without `ME 083` and displays complete item/account-assignment data in `ME23N` / `ME53N`.

### Escalation Information
- Document type (`PO`/`PR`/`BAPI`), exact `ME 083` message text (including field name), line item number, item/account assignment category, and comparison valid document number.

### Source References & Verification Status
- **Status:** Verified dynamic message pattern (*"Enter &"*) across `ME21N`, `ME51N`, and Purchasing BAPIs via SAP documentation and SAP Community summaries (Phase 7.1). Verify exact `SE91` wording (class `ME`, number `083`) in your target release.
