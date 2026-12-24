"""Offline integration test; uses disposable SQLite database and mocked email."""
import os
import tempfile
import unittest
from unittest.mock import patch

class PortalTests(unittest.TestCase):
    def test_portal_workflow(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "JTEAM_SQLITE_PATH":tmp+"/test.db","SECRET_KEY":"test-only-not-production",
            "DATABASE_URL":"","EMAIL_ENABLED":"false","GOOGLE_ACTIVITY_WEBHOOK":"","ADMIN_EMAIL":"",
        }):
            import app as a
            import portal_modules as m
            a.app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
            admin=a.app.test_client(); client=a.app.test_client(); other=a.app.test_client()
            for c,name,mail in [(admin,"Admin","admin@example.test"),(client,"Client","client@example.test"),(other,"Other","other@example.test")]:
                self.assertEqual(c.post("/register",data={"name":name,"email":mail,"password":"test-pass"}).status_code,302)
            with a.app.app_context():
                db=a.get_db();db.execute("UPDATE clients SET is_admin='Yes' WHERE email=?",("admin@example.test",));db.commit()
                cid=db.execute("SELECT id FROM clients WHERE email=?",("client@example.test",)).fetchone()["id"]
            for c,mail in [(admin,"admin@example.test"),(client,"client@example.test"),(other,"other@example.test")]:
                self.assertEqual(c.post("/login",data={"email":mail,"password":"test-pass"}).status_code,302)
            for route in ["/admin","/dashboard","/billing","/billing/new","/billing/settings","/billing/catalog","/onboarding","/admin/onboarding","/trainings","/software-catalog","/my-software","/tickets"]:
                self.assertEqual(admin.get(route).status_code,200,route)
            with admin.session_transaction() as sess: token=sess["operations_csrf"]
            self.assertEqual(client.get("/billing/new").status_code,403)
            self.assertEqual(admin.post("/billing/new",data={}).status_code,400)
            form={"csrf":token,"kind":"Estimate","customer":"Client","email":"client@example.test","phone":"","address":"",
                  "description":"Network job","work_order":"T-1","issue_date":"2026-12-23","due_date":"2026-12-31","notes":"Thanks",
                  "hours":"5","miles":"40","late_days":"2","paid":"0","client_id":str(cid),"item_description":["Cable"],"item_qty":["2"],"item_rate":["10"]}
            response=admin.post("/billing/new",data=form)
            self.assertEqual(response.status_code,302)
            docpath=response.location
            doc=admin.get(docpath)
            self.assertIn(b"$308.10",doc.data)
            self.assertEqual(admin.get(docpath+"/edit").status_code,200)
            self.assertTrue(admin.get(docpath+"/pdf").data.startswith(b"%PDF"))
            self.assertEqual(client.get(docpath).status_code,404)
            self.assertEqual(client.get(docpath+"/pdf").status_code,404)
            self.assertEqual(admin.post(docpath+"/share",data={"csrf":token}).status_code,302)
            self.assertEqual(client.get(docpath).status_code,200)
            self.assertEqual(other.get(docpath).status_code,404)
            self.assertEqual(admin.get(docpath+"/edit").status_code,409)
            # Mock email, verify attachment bytes and that no network is used.
            def fake_send(to,subject,body,attachment_path,attachment_name):
                self.assertEqual(to,"client@example.test")
                with open(attachment_path,"rb") as f:self.assertTrue(f.read().startswith(b"%PDF"))
                return True
            with patch.object(m,"_send_email",side_effect=fake_send) as sender, patch.dict(os.environ,{"EMAIL_ENABLED":"true","SMTP_SERVER":"fake","SMTP_USERNAME":"fake","SMTP_PASSWORD":"fake"}):
                self.assertEqual(admin.post(docpath+"/email",data={"csrf":token,"confirm":"yes"}).status_code,302)
                self.assertEqual(admin.post(docpath+"/email",data={"csrf":token,"confirm":"yes"}).status_code,302)
                self.assertEqual(sender.call_count,1)
            self.assertEqual(m.calculate("5","40","2")["total"],"288.10")
            self.assertEqual(admin.post("/admin/onboarding/starters",data={"csrf":token}).status_code,302)
            self.assertEqual(admin.post("/admin/onboarding/assign",data={"csrf":token,"client_id":str(cid),"lesson_ids":"client-welcome"}).status_code,302)
            self.assertEqual(client.get("/onboarding").status_code,200)
            self.assertEqual(other.get("/onboarding/client-welcome").status_code,404)
            self.assertEqual(client.get("/onboarding/client-welcome").status_code,200)
            with client.session_transaction() as sess: ct=sess["operations_csrf"]
            self.assertEqual(client.post("/onboarding/client-welcome",data={"csrf":ct,"answer":"wrong"}).status_code,200)
            self.assertEqual(client.post("/onboarding/client-welcome",data={"csrf":ct,"answer":"tickets"}).status_code,302)
            self.assertIn(b"1 of 1 completed", client.get("/onboarding").data)
            # Existing ticket workflow still works.
            self.assertEqual(client.post("/new-ticket",data={"subject":"Test","category":"IT","priority":"Normal","description":"Test ticket"}).status_code,302)
            self.assertIn(b"Test",client.get("/tickets").data)

if __name__=="__main__":unittest.main()
