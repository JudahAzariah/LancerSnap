from fastapi import APIRouter
from pydantic import BaseModel

from app.authz import CurrentProfile, Role
from app.db import Db

router = APIRouter(tags=["account"])


class MyTeam(BaseModel):
    id: str
    name: str
    # An inactive team receives no new reports; existing ones stay visible.
    is_active: bool


class Me(BaseModel):
    id: str
    email: str | None
    role: Role
    team_ids: list[str]
    # The teams named, so staff can see which queues they handle (LS-26).
    # Empty unless the caller is staff, like team_ids.
    teams: list[MyTeam]


@router.get("/me")
def read_me(profile: CurrentProfile, db: Db) -> Me:
    """Return the authenticated caller's identity, role, and team scope."""
    team_ids = sorted(str(team_id) for team_id in profile.team_ids)
    teams = (
        db.execute(
            "select id::text as id, name, is_active from public.teams"
            " where id = any(%s::uuid[]) order by name",
            (team_ids,),
        ).fetchall()
        if team_ids
        else []
    )
    return Me(
        id=str(profile.id),
        email=profile.email,
        role=profile.role,
        team_ids=team_ids,
        teams=[MyTeam(**team) for team in teams],
    )
