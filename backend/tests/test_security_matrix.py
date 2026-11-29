"""Whole-application access control (LS-24; RC-01, RC-09, RISK-07, SDD §5.7).

The per-feature test files check each endpoint in depth. This file checks the
application as a whole:

1. **Inventory.** Every endpoint the app serves is listed in `ACCESS` with who
   may call it. A new endpoint that is not classified here fails the suite, so
   nothing can ship without an access decision.
2. **Sign-in and roles.** Without a token every endpoint except `/health` is
   refused (401). Each role is refused (403) by every endpoint meant for
   another role.
3. **Records.** For one report and its photo, each kind of user gets exactly
   the access the rules allow. Outsiders get 404, never a hint that the
   record exists.
"""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import (
    FakeStorage,
    add_member,
    auth_as,
    create_location,
    create_team,
    create_user,
)
from tests.test_duplicates import make_report

Db = psycopg.Connection[Any]

# Who may call each endpoint, before any record-level check:
# public: anyone; signed_in: any signed-in user; student: students only;
# staff: staff and administrators; admin: administrators only.
ACCESS: dict[tuple[str, str], str] = {
    ("GET", "/health"): "public",
    ("GET", "/me"): "signed_in",
    ("GET", "/locations"): "signed_in",
    ("GET", "/categories"): "signed_in",
    ("GET", "/notifications/mine"): "signed_in",
    ("GET", "/notifications/unread-count"): "signed_in",
    ("POST", "/notifications/read-all"): "signed_in",
    ("POST", "/notifications/{notification_id}/read"): "signed_in",
    ("GET", "/reports/mine"): "signed_in",
    ("GET", "/reports/{report_id}"): "signed_in",
    ("GET", "/media/{media_id}/url"): "signed_in",
    ("POST", "/media/uploads"): "student",
    ("POST", "/reports"): "student",
    ("POST", "/reports/{report_id}/reopen"): "student",
    ("GET", "/reports/{report_id}/analysis"): "staff",
    ("POST", "/reports/{report_id}/analysis"): "staff",
    ("GET", "/reports/{report_id}/duplicates"): "staff",
    ("PATCH", "/reports/{report_id}/duplicates/{candidate_id}"): "staff",
    ("PUT", "/reports/{report_id}/category"): "staff",
    ("GET", "/teams"): "staff",
    ("GET", "/review-queue"): "staff",
    ("POST", "/reports/{report_id}/route"): "staff",
    ("GET", "/staff/queue"): "staff",
    ("GET", "/reports/{report_id}/workflow"): "staff",
    ("POST", "/reports/{report_id}/status"): "staff",
    ("PUT", "/reports/{report_id}/assignee"): "staff",
    ("PUT", "/reports/{report_id}/team"): "staff",
    ("GET", "/admin/users"): "admin",
    ("PATCH", "/admin/users/{user_id}"): "admin",
    ("PUT", "/admin/users/{user_id}/teams/{team_id}"): "admin",
    ("DELETE", "/admin/users/{user_id}/teams/{team_id}"): "admin",
    ("GET", "/admin/teams"): "admin",
    ("POST", "/admin/teams"): "admin",
    ("PATCH", "/admin/teams/{team_id}"): "admin",
    ("GET", "/admin/routing-rules"): "admin",
    ("POST", "/admin/routing-rules"): "admin",
    ("PATCH", "/admin/routing-rules/{rule_id}"): "admin",
    ("GET", "/admin/analytics"): "admin",
    ("GET", "/admin/locations"): "admin",
    ("POST", "/admin/locations"): "admin",
    ("PATCH", "/admin/locations/{location_id}"): "admin",
    ("GET", "/admin/categories"): "admin",
    ("POST", "/admin/categories"): "admin",
    ("PATCH", "/admin/categories/{category_id}"): "admin",
}

ALLOWED_ROLES = {
    "signed_in": {"student", "staff", "administrator"},
    "student": {"student"},
    "staff": {"staff", "administrator"},
    "admin": {"administrator"},
}


def served_operations() -> set[tuple[str, str]]:
    spec = create_app().openapi()
    return {(method.upper(), path) for path, ops in spec["paths"].items() for method in ops}


def concrete(path: str) -> str:
    """The path with every parameter filled by a random id."""
    parts = []
    for part in path.split("/"):
        parts.append(str(uuid4()) if part.startswith("{") else part)
    return "/".join(parts)


def call(client: TestClient, method: str, path: str, headers: dict[str, str] | None = None) -> Any:
    kwargs: dict[str, Any] = {"headers": headers or {}}
    if method in ("POST", "PUT", "PATCH"):
        kwargs["json"] = {}
    return client.request(method, path, **kwargs)


# --- 1. Inventory -----------------------------------------------------------------


def test_every_endpoint_has_an_access_decision() -> None:
    served = served_operations()
    assert served - ACCESS.keys() == set(), "New endpoints need an entry in ACCESS"
    assert ACCESS.keys() - served == set(), "ACCESS lists endpoints that no longer exist"


# --- 2. Sign-in and roles -----------------------------------------------------------


@pytest.mark.parametrize(("method", "path"), sorted(ACCESS))
def test_every_protected_endpoint_needs_sign_in(client: TestClient, method: str, path: str) -> None:
    response = call(client, method, concrete(path))
    if ACCESS[(method, path)] == "public":
        assert response.status_code == 200
    else:
        assert response.status_code == 401, response.text


@pytest.mark.parametrize("role", ["student", "staff", "administrator"])
def test_each_role_is_refused_by_endpoints_for_other_roles(
    client: TestClient, db: Db, role: str
) -> None:
    headers = auth_as(create_user(db, role))
    for (method, path), level in sorted(ACCESS.items()):
        if level == "public" or role in ALLOWED_ROLES[level]:
            continue
        response = call(client, method, concrete(path), headers)
        assert response.status_code == 403, f"{role} {method} {path}: {response.status_code}"


def test_a_signed_in_user_unknown_to_lancersnap_is_refused(client: TestClient, db: Db) -> None:
    stranger = auth_as(uuid4())  # valid token, but no profile
    for (method, path), level in sorted(ACCESS.items()):
        if level == "public":
            continue
        response = call(client, method, concrete(path), stranger)
        assert response.status_code == 403, f"{method} {path}: {response.status_code}"


# --- 3. Records ---------------------------------------------------------------------


@pytest.fixture
def world(client: TestClient, db: Db, storage: FakeStorage) -> dict[str, Any]:
    location = create_location(db, "Library")
    team_a, team_b = create_team(db, "Team A"), create_team(db, "Team B")
    report = make_report(db, location, team=team_a, summary="A broken light.")
    db.execute("update public.reports set status = 'assigned' where id = %s", (report,))
    owner = db.execute(
        "select submitter_id from public.reports where id = %s", (report,)
    ).fetchone()["submitter_id"]
    media = db.execute(
        """
        insert into public.report_media
          (report_id, uploader_id, bucket, object_path, content_type, size_bytes)
        values (%s, %s, 'report-media', %s, 'image/jpeg', 1000) returning id
        """,
        (report, owner, f"{owner}/{uuid4()}.jpg"),
    ).fetchone()["id"]
    staff_a, staff_b = create_user(db, "staff"), create_user(db, "staff")
    add_member(db, team_a, staff_a)
    add_member(db, team_b, staff_b)
    return {
        "report": report,
        "media": media,
        "users": {
            "owner": owner,
            "other_student": create_user(db),
            "staff_on_team": staff_a,
            "staff_on_other_team": staff_b,
            "staff_on_no_team": create_user(db, "staff"),
            "admin": create_user(db, "administrator"),
        },
    }


# For each record endpoint: who gets in. Everyone else is refused with the code
# shown (404 hides whether the record exists; 403 is a role refusal).
RECORD_RULES: list[tuple[str, str, set[str], dict[str, int]]] = [
    (
        "GET",
        "/reports/{report}",
        {"owner", "staff_on_team", "admin"},
        {"other_student": 404, "staff_on_other_team": 404, "staff_on_no_team": 404},
    ),
    (
        "GET",
        "/media/{media}/url",
        {"owner", "staff_on_team", "admin"},
        {"other_student": 404, "staff_on_other_team": 404, "staff_on_no_team": 404},
    ),
    (
        "GET",
        "/reports/{report}/analysis",
        {"staff_on_team", "admin"},
        {"owner": 403, "other_student": 403, "staff_on_other_team": 404, "staff_on_no_team": 404},
    ),
    (
        "GET",
        "/reports/{report}/duplicates",
        {"staff_on_team", "admin"},
        {"owner": 403, "other_student": 403, "staff_on_other_team": 404, "staff_on_no_team": 404},
    ),
    (
        "GET",
        "/reports/{report}/workflow",
        {"staff_on_team", "admin"},
        {"owner": 403, "other_student": 403, "staff_on_other_team": 404, "staff_on_no_team": 404},
    ),
    (
        "POST",
        "/reports/{report}/reopen",
        {"owner"},
        {
            "other_student": 404,
            "staff_on_team": 403,
            "staff_on_other_team": 403,
            "staff_on_no_team": 403,
            "admin": 403,
        },
    ),
]


@pytest.mark.parametrize(("method", "template", "allowed", "refused"), RECORD_RULES)
def test_each_user_gets_exactly_the_record_access_the_rules_allow(
    client: TestClient,
    world: dict[str, Any],
    method: str,
    template: str,
    allowed: set[str],
    refused: dict[str, int],
) -> None:
    path = template.format(report=world["report"], media=world["media"])
    # Every kind of user is classified, so nobody is skipped silently.
    assert allowed | refused.keys() == world["users"].keys()
    for who, user in world["users"].items():
        response = call(client, method, path, auth_as(user))
        if who in allowed:
            assert response.status_code not in (401, 403, 404), f"{who}: {response.text}"
        else:
            assert response.status_code == refused[who], f"{who}: {response.status_code}"


def test_changes_by_outsiders_leave_the_report_untouched(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    report = world["report"]
    writes = [
        ("POST", f"/reports/{report}/status", {"status": "in_progress"}),
        ("PUT", f"/reports/{report}/assignee", {"user_id": None}),
        ("PUT", f"/reports/{report}/team", {"team_id": str(uuid4())}),
        ("PUT", f"/reports/{report}/category", {"category_id": str(uuid4())}),
        (
            "POST",
            f"/reports/{report}/route",
            {"category_id": str(uuid4()), "team_id": str(uuid4())},
        ),
        ("POST", f"/reports/{report}/reopen", {}),
    ]
    before = db.execute(
        "select status, assigned_team_id, assigned_to, category_id from public.reports"
        " where id = %s",
        (report,),
    ).fetchone()
    for who in ("other_student", "staff_on_other_team", "staff_on_no_team"):
        headers = auth_as(world["users"][who])
        for method, path, body in writes:
            response = client.request(method, path, headers=headers, json=body)
            assert response.status_code in (403, 404), f"{who} {method} {path}"
    after = db.execute(
        "select status, assigned_team_id, assigned_to, category_id from public.reports"
        " where id = %s",
        (report,),
    ).fetchone()
    assert after == before
    history = db.execute(
        "select count(*) as n from public.status_history where report_id = %s", (report,)
    ).fetchone()
    assert history["n"] == 0


def test_staff_queues_show_only_their_own_teams(client: TestClient, world: dict[str, Any]) -> None:
    users = world["users"]
    report = str(world["report"])

    def queue(who: str) -> list[str]:
        response = client.get("/staff/queue", headers=auth_as(users[who]))
        assert response.status_code == 200
        return [item["id"] for item in response.json()]

    assert queue("staff_on_team") == [report]
    assert queue("staff_on_other_team") == []
    assert queue("staff_on_no_team") == []
    assert report in queue("admin")


def test_students_see_only_their_own_reports(client: TestClient, world: dict[str, Any]) -> None:
    users = world["users"]
    mine = client.get("/reports/mine", headers=auth_as(users["owner"])).json()
    assert [item["id"] for item in mine] == [str(world["report"])]
    assert client.get("/reports/mine", headers=auth_as(users["other_student"])).json() == []


def test_photo_links_are_short_lived_signed_urls(
    client: TestClient, world: dict[str, Any], storage: FakeStorage
) -> None:
    response = client.get(f"/media/{world['media']}/url", headers=auth_as(world["users"]["owner"]))
    assert response.status_code == 200
    [(path, expires_in)] = storage.download_requests
    assert path.endswith(".jpg")
    assert 0 < expires_in <= 600  # minutes, not a permanent link
    assert "token=" in response.json()["url"]


def test_unknown_report_ids_look_the_same_as_forbidden_ones(
    client: TestClient, world: dict[str, Any]
) -> None:
    outsider = auth_as(world["users"]["other_student"])
    forbidden = client.get(f"/reports/{world['report']}", headers=outsider)
    missing = client.get(f"/reports/{UUID(int=7)}", headers=outsider)
    assert (forbidden.status_code, forbidden.json()) == (missing.status_code, missing.json())
