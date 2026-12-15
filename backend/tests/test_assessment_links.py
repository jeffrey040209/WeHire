"""External IQ test links are retired: DISC and IQ are completed in WeHire, so no catalogue is managed or offered."""
from test_admin import administrator  # noqa: F401 -- fixture
from test_auth import ORIGIN, harness  # noqa: F401


def test_admin_test_catalogue_and_candidate_links_are_gone(administrator):
    h = administrator
    assert h.client.get("/admin/tests").status_code == 404
    assert h.client.post("/admin/tests", headers=h.headers,
        json={"kind": "iq", "name": "Mensa Norway", "url": "https://test.mensa.no/"}).status_code in {404, 405}
    assert h.client.patch("/admin/tests/1", headers=h.headers, json={}).status_code in {404, 405}
    assert h.client.delete("/admin/tests/1", headers=h.headers).status_code in {404, 405}
    assert "tests" not in h.client.get("/admin/summary").json()
    h.login(who="bob")
    assert h.client.get("/candidate/assessment-links").status_code == 404
