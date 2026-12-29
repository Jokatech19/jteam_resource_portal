"""Run separately with project dependencies installed; no external requests."""
import os
import tempfile
import unittest
from unittest.mock import patch

class ExportRoutesTest(unittest.TestCase):
    def test_export_access(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "JTEAM_SQLITE_PATH":tmp+"/db.sqlite","SECRET_KEY":"test-only",
            "DATABASE_URL":"","EMAIL_ENABLED":"false","GOOGLE_ACTIVITY_WEBHOOK":"","ADMIN_EMAIL":""
        }):
            import app as a
            a.app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
            admin=a.app.test_client(); client=a.app.test_client(); anon=a.app.test_client()
            for c,name,mail in [(admin,"Admin","admin@example.test"),(client,"Client","client@example.test")]:
                self.assertEqual(c.post("/register",data={"name":name,"email":mail,"password":"test-pass"}).status_code,302)
            with a.app.app_context():
                db=a.get_db()
                db.execute("UPDATE clients SET is_admin='Yes' WHERE email=?",("admin@example.test",))
                db.commit()
            for c,mail in [(admin,"admin@example.test"),(client,"client@example.test")]:
                c.post("/login",data={"email":mail,"password":"test-pass"})
            admin.get("/billing/new")
            with admin.session_transaction() as sess: token=sess["operations_csrf"]
            response=admin.post("/billing/new",data={"csrf":token,"kind":"Estimate","customer":"Example","email":"demo@example.test",
              "phone":"","address":"","description":"Network job","work_order":"DEMO","issue_date":"2026-12-23","due_date":"",
              "notes":"","hours":"5","miles":"40","late_days":"0","paid":"0","client_id":""})
            self.assertEqual(response.status_code,302)
            path=response.location
            self.assertIn(b"Export CSV",admin.get(path).data)
            for fmt in ("json","csv"):
                uri=path+"/export/"+fmt
                self.assertEqual(client.get(uri).status_code,403)
                self.assertIn(anon.get(uri).status_code,(302,401))
                r=admin.get(uri)
                self.assertEqual(r.status_code,200)
                self.assertIn("attachment",r.headers["Content-Disposition"])
                self.assertEqual(r.headers["Cache-Control"],"private, no-store")
                self.assertIn(b"278.10",r.data)
                if fmt=="json": self.assertEqual(r.json["total"],"278.10")
            self.assertEqual(admin.get(path+"/export/unknown").status_code,404)

if __name__ == "__main__": unittest.main()
