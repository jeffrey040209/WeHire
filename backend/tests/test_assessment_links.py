"""Administrator-managed IQ test links: admin-only writes, validation, candidate visibility."""
from app.models import AssessmentLink

from test_admin import administrator  # noqa: F401 -- fixture
from test_auth import harness, ORIGIN  # noqa: F401


def candidate_links(h):
    h.login(who="bob")
    links = h.client.get("/candidate/assessment-links").json()
    h.login()
    h.headers = {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}
    return links


def test_admin_manages_links_and_candidates_see_only_active_ones(administrator):
    h = administrator
    created = h.client.post("/admin/tests", headers=h.headers, json={"kind": "iq", "name": "  Mensa   Norway ", "url": " https://test.mensa.no/ "})
    assert created.status_code == 201, created.text
    link = created.json()
    assert (link["kind"], link["name"], link["url"]) == ("iq", "Mensa Norway", "https://test.mensa.no/")
    assert link["id"] in [item["id"] for item in h.client.get("/admin/tests?q=norway").json()["items"]]
    assert h.client.get("/admin/summary").json()["tests"] >= 1
    assert {"name": "Mensa Norway", "url": "https://test.mensa.no/"} in candidate_links(h)["iq"]

    renamed = h.client.patch(f"/admin/tests/{link['id']}", headers=h.headers, json={"kind": "iq", "name": "Mensa Norway IQ", "url": "https://test.mensa.no/Home/Test"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Mensa Norway IQ"
    assert h.client.delete(f"/admin/tests/{link['id']}", headers=h.headers).status_code == 204
    assert all(item["name"] != "Mensa Norway IQ" for item in candidate_links(h)["iq"])
    assert link["id"] not in [item["id"] for item in h.client.get("/admin/tests").json()["items"]]
    assert link["id"] in [item["id"] for item in h.client.get("/admin/tests?include_archived=true").json()["items"]]


def test_link_validation_and_duplicates(administrator):
    h = administrator
    body = {"kind": "iq", "name": "Open IQ", "url": "https://example.org/iq"}
    assert h.client.post("/admin/tests", headers=h.headers, json=body).status_code == 201
    assert h.client.post("/admin/tests", headers=h.headers, json={**body, "url": "https://example.org/other"}).status_code == 409
    assert h.client.post("/admin/tests", headers=h.headers, json={**body, "name": "open iq"}).status_code == 409
    assert h.client.post("/admin/tests", headers=h.headers, json={**body, "kind": "disc"}).status_code == 422
    for bad in [{"url": "http://example.org/x"}, {"url": "https://user:pw@example.org/x"}, {"url": "javascript:alert(1)"},
                {"url": "https://localhost/x"}, {"name": "   "}, {"name": "x" * 33}, {"kind": "big5"}, {"extra": 1}]:
        assert h.client.post("/admin/tests", headers=h.headers, json={**body, "name": "Unique", **bad}).status_code == 422, bad


def test_only_administrators_can_write_and_only_candidates_read_the_catalogue(harness):
    h = harness
    for who in ["hr", "manager", "bob"]:
        h.login(who=who)
        csrf = h.client.get("/auth/csrf").json()["csrf_token"]
        assert h.client.get("/admin/tests").status_code == 403
        assert h.client.post("/admin/tests", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
            json={"kind": "iq", "name": "Attack", "url": "https://example.org/"}).status_code == 403
    h.login(who="hr")
    assert h.client.get("/candidate/assessment-links").status_code == 403


def test_legacy_disc_links_are_not_offered_or_manageable(administrator):
    h=administrator
    row=AssessmentLink(kind="disc",name="Legacy DISC",url="https://example.org/disc")
    h.db.add(row);h.db.commit()
    assert row.id not in [item["id"] for item in h.client.get("/admin/tests?include_archived=true").json()["items"]]
    assert "disc" not in candidate_links(h)
    assert h.client.patch(f"/admin/tests/{row.id}",headers=h.headers,
        json={"kind":"iq","name":"Converted","url":"https://example.org/converted"}).status_code==409
    h.db.refresh(row);assert row.kind=="disc" and row.deleted_at is None
