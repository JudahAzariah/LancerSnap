"""Admin users & teams, end to end (LS-26; SDD §2.2, RC-01, RC-05, US-07, US-09).

The LS-25 live run found no staff on any team, so nobody could be assigned a
report. This checks the whole path the new screen uses: an administrator
makes an account staff and adds it to a team, and that person can then see
and be assigned the team's reports.
"""

from typing import Any

import psycopg
from fastapi.testclient import TestClient

from tests.conftest import auth_as, create_location, create_team, create_user
from tests.test_duplicates import make_report

Db = psycopg.Connection[Any]


def test_admin_makes_someone_staff_on_a_team_and_they_can_be_assigned(
    client: TestClient, db: Db
) -> None:
    admin = auth_as(create_user(db, "administrator"))
    person = create_user(db)  # signs up as a student
    team = create_team(db, "IT (example)")
    report = make_report(db, create_location(db, "Library"), team=team)
    db.execute("update public.reports set status = 'assigned' where id = %s", (report,))

    # Before: not staff, not on the team, cannot be assigned.
    workflow = client.get(f"/reports/{report}/workflow", headers=admin).json()
    assert workflow["team_members"] == []

    # The screen's two calls.
    response = client.patch(f"/admin/users/{person}", headers=admin, json={"role": "staff"})
    assert response.status_code == 200, response.text
    response = client.put(f"/admin/users/{person}/teams/{team}", headers=admin)
    assert response.status_code == 200, response.text
    assert response.json()["team_ids"] == [str(team)]

    # After: they see the team's queue and can be assigned the report.
    queue = client.get("/staff/queue", headers=auth_as(person)).json()
    assert [item["id"] for item in queue] == [str(report)]
    workflow = client.get(f"/reports/{report}/workflow", headers=admin).json()
    assert [member["id"] for member in workflow["team_members"]] == [str(person)]
    response = client.put(
        f"/reports/{report}/assignee", headers=admin, json={"user_id": str(person)}
    )
    assert response.status_code == 200, response.text
    assert response.json()["assignee"]["id"] == str(person)

    # Removing them from the team takes the report out of their scope again.
    response = client.delete(f"/admin/users/{person}/teams/{team}", headers=admin)
    assert response.status_code == 204
    assert client.get("/staff/queue", headers=auth_as(person)).json() == []
    assert client.get(f"/reports/{report}", headers=auth_as(person)).status_code == 404
