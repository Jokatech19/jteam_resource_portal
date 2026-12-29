import csv
import io
import json
import unittest
from decimal import Decimal
from billing_exports import json_bytes, csv_bytes

def sample_document():
    return dict(id="DEMO-EST-001", kind="Estimate", released=0, issue_date="2026-12-23", due_date="",
        work_order="DEMO-WO-001", seller={"business":"J-Team Resource", "email":"", "address":""},
        customer="Example Business LLC", email="demo@example.test", phone="", address="",
        description="Fictional network troubleshooting demonstration", notes="Demonstration only; not a request for payment.",
        hours="5", miles="40", late_days="0", labor_rate="50.82", mileage_rate="0.60",
        labor="254.10", travel="24.00", daily_delay="5", delay="0.00",
        items=[{"description":"Network cable", "quantity":"2", "rate":"10", "amount":"20.00"}],
        total="298.10", paid="0.00", balance="298.10",
        payload="DO_NOT_EXPORT", client_id=123, secret="DO_NOT_EXPORT")

class ExportTests(unittest.TestCase):
    def test_formats(self):
        doc=sample_document()
        data=json.loads(json_bytes(doc))
        self.assertEqual(data["total"], "298.10")
        self.assertEqual(sum(Decimal(x["amount"]) for x in data["line_items"]), Decimal(data["total"]))
        self.assertNotIn("DO_NOT_EXPORT", json_bytes(doc).decode())
        self.assertNotIn("client_id",data)
        rows=list(csv.DictReader(io.StringIO(csv_bytes(doc).decode("utf-8-sig"))))
        self.assertEqual(len(rows),4)
        self.assertEqual(sum(Decimal(x["line_amount"]) for x in rows),Decimal(data["total"]))
        self.assertEqual([r["document_total"] for r in rows],["298.10","","",""])
        doc["customer"]="  =SUM(1,2)"
        self.assertTrue(list(csv.DictReader(io.StringIO(csv_bytes(doc).decode("utf-8-sig"))))[0]["customer"].startswith("'"))
        self.assertEqual(json.loads(json_bytes(doc))["customer"]["name"],doc["customer"])

if __name__ == "__main__":unittest.main()
