"""Offline tests for service form intake; no live emails or Google requests."""
import os, tempfile, unittest
from unittest.mock import patch

class WorkOrderTests(unittest.TestCase):
    def test_intake(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "JTEAM_SQLITE_PATH":tmp+"/test.db","SECRET_KEY":"test-only","DATABASE_URL":"",
            "EMAIL_ENABLED":"false","GOOGLE_ACTIVITY_WEBHOOK":"","ADMIN_EMAIL":"",
            "PORTAL_WEBHOOK_SECRET":"test-webhook-secret-for-local-tests-only"
        }):
            import app as a
            import portal_modules as m
            a.app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
            api=a.app.test_client(); admin=a.app.test_client(); client=a.app.test_client()
            form={"form_id":m.SERVICE_FORM_ID,"response_id":"fake-id-1","respondent_email":"fictional@example.test",
                  "answers":[{"title":"Date of Request","answer":"2026-12-23"},
                    {"title":"Which Service will you Choose","answer":"Consultation, System Check, Education, and Recommendations- $FREE - 30 min"},
                    {"title":"Customer Name","answer":"Fictional Customer"},
                    {"title":"Unknown question","answer":"Keep original answer"}]}
            key={"Authorization":"Bearer "+os.environ["PORTAL_WEBHOOK_SECRET"]}
            self.assertEqual(api.post("/api/work-orders",json=form).status_code,401)
            self.assertEqual(api.post("/api/work-orders",json={**form,"form_id":"wrong"},headers=key).status_code,400)
            response=api.post("/api/work-orders",json=form,headers=key)
            self.assertEqual(response.status_code,201)
            oid=response.json["work_order_id"]
            dupe=api.post("/api/work-orders",json=form,headers=key)
            self.assertEqual(dupe.status_code,200); self.assertEqual(dupe.json["work_order_id"],oid)
            for c,name,mail in [(admin,"Admin","admin@example.test"),(client,"Client","fictional@example.test")]:
                self.assertEqual(c.post("/register",data={"name":name,"email":mail,"password":"test-pass"}).status_code,302)
            with a.app.app_context():
                db=a.get_db(); db.execute("UPDATE clients SET is_admin='Yes' WHERE email=?",("admin@example.test",));db.commit()
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM jt_work_orders").fetchone()["n"],1)
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM jt_documents").fetchone()["n"],0)
            for c,mail in [(admin,"admin@example.test"),(client,"fictional@example.test")]:
                c.post("/login",data={"email":mail,"password":"test-pass"})
            self.assertEqual(client.get("/work-orders").status_code,403)
            self.assertEqual(admin.get("/admin").status_code,200)
            self.assertIn(b"Incoming work orders",admin.get("/billing").data)
            self.assertIn(b"Free consultation",admin.get("/work-orders").data)
            self.assertIn(b"Keep original answer",admin.get("/work-orders/"+oid).data)
            draft=admin.get("/billing/new?work_order_id="+oid)
            self.assertIn(b"fictional@example.test",draft.data)
            self.assertIn(b"Fictional Customer",draft.data)
            with admin.session_transaction() as session: token=session["operations_csrf"]
            payload={"csrf":token,"source_order_id":oid,"kind":"Estimate","customer":"Fictional Customer",
              "email":"fictional@example.test","phone":"","address":"","description":"Free consultation","work_order":"WO-test",
              "issue_date":"2026-12-23","due_date":"","notes":"","hours":"2","miles":"0","late_days":"0","paid":"0","client_id":""}
            self.assertIn(b"Confirm separately authorized paid work",admin.post("/billing/new",data=payload).data)
            payload["hours"]="0"
            r=admin.post("/billing/new",data=payload)
            self.assertEqual(r.status_code,302)
            self.assertIn(b"$0.00",admin.get(r.location).data)
            self.assertIn(b"Estimate",admin.get("/work-orders/"+oid).data)
            payload["hours"]="2"
            self.assertIn(b"Confirm separately authorized paid work",admin.post(r.location+"/edit",data=payload).data)
            paid_form={**form,"response_id":"fake-id-2","answers":[{"title":"Which Service will you Choose","answer":"IT Service hourly $50 with mileage and payment delays calculated using PayMeNow app"}]}
            r=api.post("/api/work-orders",json=paid_form,headers=key)
            self.assertEqual(r.status_code,201)
            self.assertIn(b"Paid IT service",admin.get("/work-orders").data)
            self.assertIn(b"Name not provided",admin.get("/work-orders").data)

if __name__=="__main__": unittest.main()
