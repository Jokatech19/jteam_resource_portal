// Bind to the technician quiz itself, not its response spreadsheet.
// Script properties: EXAM_WEBHOOK_SECRET = same long random value as Render.
const TECH_EXAM_FORM_ID = '1X0uNphmFWIWpUvOP9lj1GUakUtSWLJ3d37AtZZ15iXk';
const TECH_EXAM_ENDPOINT = 'https://jteam-resource-portal.onrender.com/api/exam-results';

function examPost_(payload) {
  const secret = PropertiesService.getScriptProperties().getProperty('EXAM_WEBHOOK_SECRET');
  if (!secret || secret.length < 32) throw new Error('Configure EXAM_WEBHOOK_SECRET.');
  const r = UrlFetchApp.fetch(TECH_EXAM_ENDPOINT, {
    method: 'post', contentType: 'application/json',
    headers: {Authorization: 'Bearer ' + secret},
    payload: JSON.stringify(Object.assign({form_id: TECH_EXAM_FORM_ID}, payload)),
    muteHttpExceptions: true
  });
  const status = r.getResponseCode();
  if (status !== 200 && status !== 201) throw new Error('Exam webhook HTTP ' + status);
  return JSON.parse(r.getContentText());
}

function checkTechExam_(form) {
  if (!form || form.getId() !== TECH_EXAM_FORM_ID) throw new Error('Wrong form.');
  if (!form.isQuiz() || !form.collectsEmail()) throw new Error('Enable quiz mode and verified email collection.');
}

// Explicit safe connection test: no examination attempt is created.
function testExamConnection() {
  checkTechExam_(FormApp.getActiveForm());
  console.log('Exam connection: ' + examPost_({probe: true}).status);
}

// Installable From form / On form submit trigger. Records pending attempt only.
function sendExamSubmission(e) {
  if (!e || !e.response) throw new Error('Use a real form submission, not Run.');
  checkTechExam_(e.source);
  sendExamResponse_(e.response, false);
}

function sendExamResponse_(response, includeScore) {
  const email = response.getRespondentEmail();
  if (!email) throw new Error('No collected respondent email.');
  const payload = {response_id: response.getId(), respondent_email: email,
    submitted_at: response.getTimestamp().toISOString()};
  if (includeScore) {
    const grades = response.getGradableItemResponses().map(function(item) { return item.getScore(); });
    if (grades.length && grades.every(function(s) { return typeof s === 'number' && Number.isFinite(s) && s >= 0; })) {
      const score = grades.reduce(function(a,b) { return a+b; }, 0);
      if (score <= 4) payload.suggested_score = score;
    }
  }
  return examPost_(payload);
}

// Run explicitly after grading (and saving/releasing grades) in Google Forms.
// Replays existing responses safely and suggests scores, but NEVER finalizes them.
// This is suitable for small cohorts; for large forms, batch by timestamps.
function syncExamScores() {
  const form = FormApp.getActiveForm();
  checkTechExam_(form);
  let ok=0, unmatched=0, failures=0;
  form.getResponses().forEach(function(response) {
    try {
      const result = sendExamResponse_(response, true);
      ok++;
      if (!result.matched) unmatched++;
    } catch (err) {
      failures++;
      console.log('Skipped response: ' + err.message);
    }
  });
  console.log('Synced: ' + ok + '; unmatched: ' + unmatched + '; failed: ' + failures);
  if (failures) throw new Error('Some responses failed; fix the configuration and rerun sync.');
}
