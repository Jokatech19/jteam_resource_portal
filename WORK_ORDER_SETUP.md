# J-Team Resource — Google Forms work-order integration

This is an incremental update for the latest J-Team Portal package (December 23, 2026).
It adds a private incoming work-order queue to Billing and an authenticated endpoint for the
J-Team Service Form. It does not change the payroll formula, add AI, or send invoices automatically.

## 1. Install and deploy the Flask update

Back up the current project and database. Review and merge the files from this archive
into the corresponding paths in your local Git repository (do not put the ZIP itself in Git).
If you edited any of these files after installing the previous update, merge those changes
rather than blindly overwriting them. Leave app.py, requirements.txt, database and environment
settings intact. The new tables are created by the existing initialization logic.

Run the existing and new offline tests from the repository root:
    python test_portal.py
    python test_work_orders.py

Use your existing Python environment with requirements.txt installed.
Inspect git status and git diff, then stage:
    git add portal_modules.py templates/admin_dashboard.html templates/operations/billing.html templates/operations/compose.html templates/operations/work_orders.html templates/operations/work_order_detail.html google_forms/JTeamWorkOrder.gs test_work_orders.py WORK_ORDER_SETUP.md
    git commit -m "Integrate Google Forms work orders with billing"
    git push

Push to the production branch configured for your Render service. Wait until Render shows
the new deploy succeeded. Log in as administrator, then visit Billing > Incoming work orders.
Direct address: https://jteam-resource-portal.onrender.com/work-orders

## 2. Set up the Google Form script

Use your existing form, not the linked spreadsheet. Its editor URL is:
https://docs.google.com/forms/d/1I5IkOKbIb7pjblcxxJj4gsMAPU6mkHul_LgSiTfzPgM/edit

Open Apps Script from the form's three-dot menu (or its existing form-bound script project).
Create a new script file and paste google_forms/JTeamWorkOrder.gs into it. If you already
have a sendWorkOrder function, replace that function rather than keeping duplicates.
Avoid duplicate constant or function names. Keep your unrelated scripts and existing properties.

Ensure the Render environment and this script project's Project Settings > Script properties
both have PORTAL_WEBHOOK_SECRET, with the exact same long random value (at least 32 characters).
This is separate from Flask SECRET_KEY. Do not put secrets in source code or commit them.
If your Render URL differs from the constant PORTAL_URL in the script, update that constant.
Save.

## 3. Test the connection

In the Apps Script function dropdown, select testPortalConnection and click Run. Authorize
the script when prompted. This sends a fictional free consultation request only, not a real
customer response, and does not create or email a billing document.
The Execution log should show Test status: 201 on the first run or 200 on repeated runs.
Confirm Fictional Test Customer is visible in the private Incoming work orders queue.

If it fails: 404 = wrong URL or old deployment; 401 = wrong webhook secret;
503 = missing/short server webhook secret; 400 = invalid form ID or payload.
For unexpected errors inspect Render logs and Apps Script Executions. Never share secret values.
Render instances can take time to start; retry if the service was asleep.

## 4. Install the real trigger

In the form-bound Apps Script editor, select Triggers (clock icon) then Add Trigger.
Choose sendWorkOrder, event source From form, event type On form submit. Save and authorize.
If that trigger already exists, do not install it again. No Apps Script web-app deployment is needed.
Open the published responder link and submit a fictional form response. Verify execution success,
the new private queue entry, and all captured question/answer values. Your three existing
responses are not automatically imported. Failed triggers require investigation/retry.

## 5. Use work orders in billing

Open a work order, select Prepare billing document, review the populated fields and fill in
any missing customer data and approved hours, miles, payment delay or line items. Save a draft,
verify totals and review before releasing or emailing. Requests marked free consultation cannot
be given charges unless you explicitly confirm separate paid work. There is no automatic
portal account assignment, even if a collected email matches an account.
Your form advertises $50/hour, but the earlier billing default is $50.82/hour. Check your
billing settings and align the advertised and configured rate before invoicing customers;
this update intentionally preserves the original calculation and rate.

The screenshot shows only the visible question titles. Additional answers are stored and
displayed, but unfamiliar names may not fill billing fields automatically. Review them.

Use persistent production storage (your existing PostgreSQL database or a properly configured
persistent disk); a temporary SQLite filesystem could lose work orders after a redeploy.
Keep access limited to trusted administrators. No live deployment, Google authorization, or
real form submission was performed by the developer; tests used temporary local SQLite.
Onboarding quiz integration is separate and will need the quiz details and grading policy.
