# J-Team Resource — Technician Competency Examination v1
This incremental update is based on the prior Work Order and Billing Export updates. It preserves those features and includes the billing export helper and invoice detail template so the required helper is available even if you have not installed the export update. No new packages are required.

## 1. Back up and deploy
Back up your current repository and persistent database. Review and merge changed files from this archive into the corresponding project paths; if you edited portal_modules.py or templates after the previous update, merge instead of overwriting. Do not replace app.py, the database, requirements.txt, Google work order script, or existing secrets.
Run the new test separately with your existing project dependencies:
    python test_technician_exam.py
If you have the earlier tests, run them separately too.
Add a separate Render environment variable EXAM_WEBHOOK_SECRET containing a long random value (32 characters minimum); locally you can generate one with:
    python -c "import secrets; print(secrets.token_urlsafe(48))"
Store the value privately and never commit it. Retain PORTAL_WEBHOOK_SECRET and SECRET_KEY.
Stage only the intended files from the repo root:
    git add portal_modules.py billing_exports.py templates/operations/detail.html templates/operations/onboarding.html templates/operations/onboarding_admin.html templates/operations/lesson.html templates/operations/exams.html google_forms/JTeamTechnicianExam.gs test_technician_exam.py EXAM_SETUP.md
    git commit -m "Add technician exam compliance tracking"
    git push
Wait for Render to deploy the correct commit. New tables are created by existing initialization logic. Use persistent database storage; ephemeral SQLite on Render can lose assessment history.

## 2. Activate and assign
Log in as admin at https://jteam-resource-portal.onrender.com/admin/onboarding
Find Technician examination. If you already created a lesson for this exact exam, choose that existing Technician onboarding lesson instead of creating a duplicate. Conversion clears all old self-attested completed_at values for that selected lesson, so old checkoffs cannot count as verified passes. Back up beforehand. Otherwise leave Create a new lesson selected. Confirm and activate. Assign the exam to known technician accounts through Assign lessons. The registered account email must match the verified Google email exactly (case-insensitive); confirm account identity before assigning. No unassigned submission can receive completion.
Technicians see the exam in https://jteam-resource-portal.onrender.com/onboarding and cannot self-mark it complete.

## 3. Set up the Google Form
Editor: https://docs.google.com/forms/d/1X0uNphmFWIWpUvOP9lj1GUakUtSWLJ3d37AtZZ15iXk/edit
Responder: https://docs.google.com/forms/d/e/1FAIpQLSfZFzANMFXZKpqxCUk9Y9vMs6uRxxPUwmhLQGlbnyS5YsXBpg/viewform?usp=dialog
Check quiz mode, total points = 4, email collection = Verified (not Responder input), response editing disabled, retakes allowed, and responder access appropriate to your technicians. Manual grading is supported. Google Forms does not enforce the portal passing threshold; the portal requires exactly 4 of 4 reviewed points.
In this quiz's own form-bound Apps Script project (not the work order form or the response spreadsheet), create a file and paste google_forms/JTeamTechnicianExam.gs. Avoid duplicate function names. In Project Settings > Script properties add EXAM_WEBHOOK_SECRET with the exact same value as Render. Save. Select testExamConnection and Run, authorize as required. The log should say Exam connection: ready; no attempt is created by this test.
If 401: secret mismatch; 503: missing/short server secret; 409: exam has not been activated or identity conflict; 404: wrong URL/old deployment. A browser GET to the POST-only API can return 405, which is expected.

## 4. Install trigger
In the quiz's Apps Script editor, Triggers > Add Trigger:
- function: sendExamSubmission
- deployment: Head
- event source: From form
- event type: On form submit
Save once, authorize. No Apps Script web-app deployment is necessary.
Submit a fictional or designated test attempt using a verified Google email registered and assigned in the portal. The exam dashboard at https://jteam-resource-portal.onrender.com/admin/onboarding/exams should show Awaiting review. The onboarding bar must not advance yet.

## 5. Grade and record
For manual grading open Google Forms > Responses > Individual, grade/save/release as appropriate. A form submit trigger runs at submission, not reliably when a human later grades an existing response. After grading, optionally run syncExamScores in Apps Script to import/replay all existing responses and propose numerical scores. It is idempotent for each Google response ID, preserves reviewed grades, and can link previously unmatched submissions after correcting assignments. This manual sync is intended for small cohorts. It transmits all the quiz's existing responses' collected emails, IDs, dates and candidate scores (not answers), so run only if you intend to import those records.
The score suggestion might not reflect a final grade. In the exam compliance page, check the final score against Google Forms, enter/confirm the correct score, and click Record reviewed result. 4/4 passes; any smaller score requires a retake. Pending attempts never count, even if the suggestion says 4. Retakes are separate records; a later failed retake does not cancel a previously earned pass. A reviewed attempt is locked; grade corrections/renewals need an explicit future workflow rather than overwriting history. CSV is admin-only and contains both assignment and attempt rows, including participant emails. Treat it as sensitive.
The update supports this one exam version. Do not reuse the same Form for a materially different exam without a new version. It does not provide automatic renewal/expiration or regulatory certification. The dashboard and exports are evidence of internal assessments, not a guarantee of legal compliance.
All local SQLite integration tests passed, including legacy billing/work-order/export tests; Apps Script syntax checked only. No live Google or Render deployment, real responses, or PostgreSQL server tested.
