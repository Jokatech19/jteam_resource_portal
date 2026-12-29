"""Portable invoice data exports; no external service or dependency."""
import csv
import io
import json


def export_record(doc):
    # Explicit allowlist: never expose account IDs, authentication info, or raw form answers.
    rows = [
        {"description": "Total job hours (including travel)", "quantity": doc["hours"],
         "unit_rate": doc["labor_rate"], "amount": doc["labor"]},
        {"description": "Mileage", "quantity": doc["miles"],
         "unit_rate": doc["mileage_rate"], "amount": doc["travel"]},
        {"description": "Late payment days", "quantity": doc["late_days"],
         "unit_rate": doc["daily_delay"], "amount": doc["delay"]},
    ]
    rows.extend({"description": i["description"], "quantity": i["quantity"],
                 "unit_rate": i["rate"], "amount": i["amount"]} for i in doc["items"])
    return {
        "schema_version": "1.0", "document_id": doc["id"],
        "document_type": doc["kind"],
        "status": "shared" if doc.get("released") else "not_shared",
        "currency": "USD",
        "issue_date": doc["issue_date"], "due_date": doc["due_date"],
        "work_order_reference": doc["work_order"],
        "seller": {k: doc["seller"].get(k, "") for k in ("business", "email", "address")},
        "customer": {"name": doc["customer"], "email": doc["email"],
                     "phone": doc["phone"], "address": doc["address"]},
        "description": doc["description"], "notes": doc["notes"],
        "line_items": rows,
        "total": doc["total"], "paid": doc["paid"], "balance": doc["balance"]
    }


def json_bytes(doc):
    return (json.dumps(export_record(doc), ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def csv_safe(value):
    # Protect spreadsheet users from formula injection while preserving JSON source values.
    value = str(value)
    return "'" + value if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")) else value


def csv_bytes(doc):
    record = export_record(doc)
    common = {
        "schema_version": record["schema_version"], "document_id": record["document_id"],
        "document_type": record["document_type"], "status": record["status"],
        "currency": record["currency"], "issue_date": record["issue_date"], "due_date": record["due_date"],
        "work_order_reference": record["work_order_reference"],
        "seller": record["seller"]["business"], "seller_email": record["seller"]["email"], "seller_address": record["seller"]["address"],
        "customer": record["customer"]["name"], "customer_email": record["customer"]["email"],
        "customer_phone": record["customer"]["phone"], "customer_address": record["customer"]["address"],
        "document_description": record["description"], "notes": record["notes"],
    }
    columns = list(common) + ["line_number", "item_description", "quantity", "unit_rate", "line_amount", "document_total", "document_paid", "document_balance"]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for n, item in enumerate(record["line_items"], 1):
        row = {**common, "line_number": n, "item_description": item["description"],
               "quantity": item["quantity"], "unit_rate": item["unit_rate"], "line_amount": item["amount"],
               "document_total": record["total"] if n == 1 else "",
               "document_paid": record["paid"] if n == 1 else "",
               "document_balance": record["balance"] if n == 1 else ""}
        writer.writerow({k: csv_safe(v) for k, v in row.items()})
    return output.getvalue().encode("utf-8-sig")
