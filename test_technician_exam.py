"""Offline integration test; fictional participants, disposable SQLite, no network."""
import os
import tempfile
import unittest
from unittest.mock import patch

class ExamTest(unittest.TestCase):
    def test_exam(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "JTEAM_SQLITE_PATH":tmp+"/db.sqlite","SECRET_KEY":"test-only-not-production",
            "DATABASE_URL":"","EMAIL_ENABLED":"false","GOOGLE_ACTIVITY_WEBHOOK":"","ADMIN_EMAIL":"",
            "EXAM_WEBHOOK_SECRET":"test-only-exam-secret-at-least-32-characters"
        }):
            import app as a
            import portal_modules as m
            a.app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
            admin=a.app.test_client(); tech=a.app.test_client(); other=a.app.test_client(); api=a.app.test_client()
            for c,name,mail in [(admin,"Admin","admin@example.test"),(tech,"Tech","tech@example.test"),(other,"Other","other@example.test")]:
                self.assertEqual(c.post("/register",data={"name":name,"email":mail,"password":"test-pass"}).status_code,302)
            with a.app.app_context():
                db=a.get_db()
                db.execute("UPDATE clients SET is_admin='Yes' WHERE email=?",("admin@example.test",))
                cid=db.execute("SELECT id FROM clients WHERE email=?",("tech@example.test",)).fetchone()["id"]
                db.execute("INSERT INTO jt_lessons(id,track,title,content) VALUES (?,?,?,?)",("prior-exam","Technician onboarding","Exam","Study"))
                db.execute("INSERT INTO jt_assignments(client_id,lesson_id,completed_at) VALUES (?,?,?)",(cid,"prior-exam","2026-12-23"))
                db.commit()
            for c,mail in [(admin,"admin@example.test"),(tech,"tech@example.test"),(other,"other@example.test")]:
                c.post("/login",data={"email":mail,"password":"test-pass"})
            key={"Authorization":"Bearer "+os.environ["EXAM_WEBHOOK_SECRET"]}
            probe={"form_id":m.TECH_EXAM_FORM_ID,"probe":True}
            self.assertEqual(api.post("/api/exam-results",json=probe).status_code,401)
            self.assertEqual(api.post("/api/exam-results",json=probe,headers=key).status_code,409)
            self.assertEqual(admin.get("/admin/onboarding").status_code,200)
            with admin.session_transaction() as sess: token=sess["operations_csrf"]
            self.assertEqual(admin.post("/admin/onboarding/technician-exam",data={"csrf":token,"confirm":"yes","lesson_id":"prior-exam"}).status_code,302)
            self.assertEqual(api.post("/api/exam-results",json=probe,headers=key).status_code,200)
            self.assertEqual(api.post("/api/exam-results",json={**probe,"form_id":"other"},headers=key).status_code,400)
            self.assertIn(b"0 of 1 completed",tech.get("/onboarding").data)
            lesson="/onboarding/prior-exam"
            self.assertIn(b"Open examination",tech.get(lesson).data)
            with tech.session_transaction() as sess: tt=sess["operations_csrf"]="test-valid-csrf"
            self.assertEqual(tech.post(lesson,data={"csrf":tt}).status_code,403)
            self.assertEqual(other.get(lesson).status_code,404)
            payload={"form_id":m.TECH_EXAM_FORM_ID,"response_id":"first","respondent_email":"tech@example.test","submitted_at":"2026-12-29T16:00:00.000Z"}
            self.assertEqual(api.post("/api/exam-results",json={**payload,"suggested_score":5},headers=key).status_code,400)
            self.assertEqual(api.post("/api/exam-results",json=payload,headers=key).status_code,201)
            self.assertEqual(api.post("/api/exam-results",json={**payload,"suggested_score":4},headers=key).status_code,200)
            self.assertIn(b"0 of 1 completed",tech.get("/onboarding").data)
            self.assertEqual(api.post("/api/exam-results",json={**payload,"respondent_email":"other@example.test"},headers=key).status_code,409)
            dashboard="/admin/onboarding/exams"
            self.assertEqual(tech.get(dashboard).status_code,403)
            self.assertEqual(tech.get(dashboard+"/export.csv").status_code,403)
            self.assertIn(b"Awaiting review",admin.get(dashboard).data)
            review={"csrf":token,"response_id":"first","score":"3","confirm":"yes"}
            self.assertEqual(admin.post(dashboard+"/review",data=review).status_code,302)
            self.assertIn(b"Retake required",admin.get(dashboard).data)
            self.assertIn(b"0 of 1 completed",tech.get("/onboarding").data)
            # A later sync does not overwrite the reviewed grade.
            api.post("/api/exam-results",json={**payload,"suggested_score":4},headers=key)
            self.assertEqual(admin.post(dashboard+"/review",data={**review,"score":"4"}).status_code,302)
            self.assertIn(b"0 of 1 completed",tech.get("/onboarding").data)
            payload["response_id"]="second"
            self.assertEqual(api.post("/api/exam-results",json={**payload,"suggested_score":4},headers=key).status_code,201)
            self.assertEqual(admin.post(dashboard+"/review",data={**review,"response_id":"second","score":"4"}).status_code,302)
            self.assertIn(b"1 of 1 completed",tech.get("/onboarding").data)
            self.assertIn(b"Passed",tech.get(lesson).data)
            self.assertIn(b"Failed",admin.get(dashboard).data)
            export=admin.get(dashboard+"/export.csv")
            self.assertEqual(export.status_code,200)
            self.assertIn(b"tech_competency_v1",export.data)
            self.assertIn(b"Failed",export.data);self.assertIn(b"Passed",export.data)
            # An unassigned email cannot complete training via administrator review.
            self.assertEqual(api.post("/api/exam-results",json={**payload,"response_id":"unassigned","respondent_email":"other@example.test"},headers=key).status_code,201)
            admin.post(dashboard+"/review",data={**review,"response_id":"unassigned","score":"4"})
            with a.app.app_context():
                db=a.get_db()
                self.assertIsNone(db.execute("SELECT reviewed_at FROM jt_exam_attempts WHERE response_id='unassigned'").fetchone()["reviewed_at"])
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM jt_exam_attempts").fetchone()["n"],3)
if __name__=="__main__":unittest.main()
