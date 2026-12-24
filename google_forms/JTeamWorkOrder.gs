// Bind this script to the J-Team Service Form (not its response spreadsheet).
// Project Settings > Script properties: PORTAL_WEBHOOK_SECRET = same as Render.
const SERVICE_FORM_ID = '1I5IkOKbIb7pjblcxxJj4gsMAPU6mkHul_LgSiTfzPgM';
const PORTAL_URL = 'https://jteam-resource-portal.onrender.com/api/work-orders';

function sendWorkOrder(e) {
  if (!e || !e.response || !e.source) {
    throw new Error('Submit the actual Google Form to test the installable trigger; do not run this function manually.');
  }
  if (e.source.getId() !== SERVICE_FORM_ID) {
    throw new Error('This trigger is bound to the wrong form.');
  }
  const secret = PropertiesService.getScriptProperties()
      .getProperty('PORTAL_WEBHOOK_SECRET');
  if (!secret || secret.length < 32) {
    throw new Error('Set PORTAL_WEBHOOK_SECRET in Script properties.');
  }
  const data = {
    form_id: SERVICE_FORM_ID,
    response_id: e.response.getId(),
    respondent_email: e.response.getRespondentEmail() || '',
    answers: e.response.getItemResponses().map(function(item) {
      return {
        title: item.getItem().getTitle(),
        answer: item.getResponse()
      };
    })
  };
  const response = UrlFetchApp.fetch(PORTAL_URL, {
    method: 'post',
    contentType: 'application/json',
    headers: {Authorization: 'Bearer ' + secret},
    payload: JSON.stringify(data),
    muteHttpExceptions: true
  });
  const code = response.getResponseCode();
  console.log('Work order webhook status: ' + code);
  if (code !== 200 && code !== 201) {
    throw new Error('Portal rejected the work order: HTTP ' + code);
  }
}

// Safe test: sends a fictional request, not one of your existing responses.
// After deployment run this once; then test the actual form-trigger separately.
function testPortalConnection() {
  const secret = PropertiesService.getScriptProperties()
      .getProperty('PORTAL_WEBHOOK_SECRET');
  if (!secret || secret.length < 32) throw new Error('Missing script property.');
  const payload = {
    form_id: SERVICE_FORM_ID,
    response_id: 'manual-test-001',
    respondent_email: 'test@example.test',
    answers: [
      {title: 'Date of Request', answer: Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd')},
      {title: 'Which Service will you Choose', answer: 'Consultation, System Check, Education, and Recommendations- $FREE - 30 min'},
      {title: 'Customer Name', answer: 'Fictional Test Customer'}
    ]
  };
  const r = UrlFetchApp.fetch(PORTAL_URL, {
    method: 'post',
    contentType: 'application/json',
    headers: {Authorization: 'Bearer ' + secret},
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });
  console.log('Test status: ' + r.getResponseCode());
  if (![200,201].includes(r.getResponseCode())) throw new Error('HTTP ' + r.getResponseCode());
}
