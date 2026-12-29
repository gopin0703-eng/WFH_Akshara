import json

from test_health import auth, c


def test_list_and_view_seeded_knowledge():
    emp_headers = auth("employee")
    resp = c.get("/api/v1/knowledge/documents", headers=emp_headers)
    assert resp.status_code == 200
    docs = resp.json()
    assert len(docs) >= 3
    first_id = docs[0]["id"]
    detail = c.get(f"/api/v1/knowledge/documents/{first_id}", headers=emp_headers)
    assert detail.status_code == 200
    assert "content" in detail.json()


def test_rbac_on_knowledge_mutations():
    emp_headers = auth("employee")
    mgr_headers = auth("manager")

    payload = {
        "title": "SOP: Expense Claims",
        "category": "SOP",
        "content": "Submit receipts within 7 business days via the Employee Portal.",
        "tags": "expenses,finance",
        "published_at": "2026-12-28",
    }
    assert c.post("/api/v1/knowledge/documents", headers=emp_headers, json=payload).status_code == 403

    created = c.post("/api/v1/knowledge/documents", headers=mgr_headers, json=payload)
    assert created.status_code == 201
    doc_id = created.json()["id"]

    assert c.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=emp_headers).status_code == 403
    assert c.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=mgr_headers).status_code == 200


def test_import_markdown_and_json_and_chat():
    admin_headers = auth("admin")
    emp_headers = auth("employee")

    md_bytes = b"# SOP: VPN & Security Access\n\nAll remote engineers must connect to the Akshara WireGuard VPN before accessing staging databases.\n"
    md_resp = c.post(
        "/api/v1/knowledge/documents/import",
        headers=admin_headers,
        files={"file": ("vpn_sop.md", md_bytes, "text/markdown")},
        data={"category": "SOP", "tags": "vpn,security", "published_at": "2026-12-27"},
    )
    assert md_resp.status_code == 201
    assert md_resp.json()["imported"] == 1

    json_payload = {
        "announcements": [
            {
                "title": "New Year All-Hands Townhall",
                "content": "Join the Q1 kickoff townhall on January 5 at 11:00 IST with leadership.",
                "published_at": "2026-12-29",
                "tags": ["townhall", "q1"],
            }
        ]
    }
    json_resp = c.post(
        "/api/v1/knowledge/documents/import",
        headers=admin_headers,
        files={"file": ("announcements.json", json.dumps(json_payload).encode("utf-8"), "application/json")},
        data={"category": "ANNOUNCEMENT"},
    )
    assert json_resp.status_code == 201
    assert json_resp.json()["imported"] == 1

    # Employee asks about VPN SOP
    chat_sop = c.post(
        "/api/v1/knowledge/chat",
        headers=emp_headers,
        json={"question": "How do engineers connect to the VPN?", "category": "SOP"},
    )
    assert chat_sop.status_code == 200
    data_sop = chat_sop.json()
    assert data_sop["mode"] == "retrieval"
    assert any("VPN" in src["title"] for src in data_sop["sources"])

    # Employee asks about latest announcements
    chat_ann = c.post(
        "/api/v1/knowledge/chat",
        headers=emp_headers,
        json={"question": "What is the latest announcement about townhall?", "category": "ANNOUNCEMENT"},
    )
    assert chat_ann.status_code == 200
    data_ann = chat_ann.json()
    assert any("Townhall" in src["title"] for src in data_ann["sources"])
