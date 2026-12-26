# Starter Sample Runbooks (Educational Sample Material)

All files in this folder are **originally authored educational sample material** created solely for OpsIQ development, retrieval testing, and demos.

- **Not official SAP documentation.**
- **No fabricated SAP Note numbers.**
- **No proprietary content.**
- **Read-only guidance only:** OpsIQ never executes SAP transactions.

| File | Module(s) | Format |
| :--- | :--- | :--- |
| `mm_goods_receipt_troubleshooting.md` | MM | Markdown |
| `sd_billing_account_determination.md` | SD | Markdown |
| `fi_posting_period_and_gl_errors.md` | FI | Markdown |
| `integration_idoc_and_st22_triage.md` | INTEGRATION / ABAP / BASIS | Markdown |
| `sap_error_quick_reference.csv` | MM / SD / FI / INTEGRATION / ABAP | CSV |

## Bulk Ingest Command (from `backend/`)
```powershell
.\venv\Scripts\python.exe scripts\ingest_folder.py data\sample_runbooks --sample
```
Re-running the command safely skips duplicates using SHA-256 content hashes.
