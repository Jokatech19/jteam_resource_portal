# J-Team Resource — billing data exports
This incremental update is based on the December 23 work-order integration.
It adds per-document CSV and JSON downloads for administrators, on the existing document detail page. It does not change calculations or send data elsewhere.

## Installation
Back up your repository/database. If you made local changes since the work-order update, merge the changes to portal_modules.py and templates/operations/detail.html rather than overwriting them. The additional billing_exports.py file contains only formatting helpers.
Copy files into the corresponding project paths. No new environment variables, packages, or tables are required.
From the repository root, test (with the existing requirements installed):
    python test_portal.py
    python test_work_orders.py
    python test_billing_exports.py
    python test_export_routes.py
Review git status and git diff, then:
    git add portal_modules.py billing_exports.py templates/operations/detail.html test_billing_exports.py test_export_routes.py EXPORT_SETUP.md
    git commit -m "Add CSV and JSON billing document exports"
    git push
Wait for Render deployment to succeed. As administrator, open a saved estimate, invoice, or receipt and click Export CSV or Export JSON. Use fictional documents for demonstrations.

## Format notes
Both formats represent the same existing saved document and use USD (the current dollar-based billing interface). JSON preserves decimal values as strings for exact parsing; schema_version is 1.0.
CSV uses a line per charge, repeating document identifiers and customer metadata. Total/paid/balance are present only in the first row so they are not added repeatedly. It has a UTF-8 BOM for spreadsheet compatibility. Text beginning with spreadsheet formula characters is prefixed with an apostrophe in CSV for safety; JSON contains the original text. These are generic interchange formats, not guaranteed vendor-specific import formats.
Exports exclude passwords, keys, internal account IDs and raw work order answers, but real documents can still contain customer details. Share only fictional samples or authorized records.

## Current limitations
Per-document downloads only; no bulk export or automatic Power Apps/QuickBooks integration. Real vendor import schemas require mapping. Exam integration and any user-specific portal tweaks are not included. Local SQLite workflow tests and isolated export tests passed; no production deployment was performed.
