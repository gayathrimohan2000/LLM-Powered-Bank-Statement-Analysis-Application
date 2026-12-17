"""Who sees which case.

- Registering creates a new workspace owned by the new user; workspaces never see each other's cases.
- Owners and admins add members with a role; the role decides what a member may do.
- Owners and admins see every case of their workspace and can list the cases of one member.
- Analysts, reviewers and viewers see only the cases they created or were given access to.
"""
import uuid

from tests.conftest import Api, SAMPLES, new_api

PW = "member-password-1"


def member(client, owner: Api, role: str) -> tuple[Api, dict]:
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/workspaces/current/members", headers=owner.h, json={"email": email, "full_name": role.title(), "role": role, "password": PW})
    assert r.status_code == 201, r.text
    tok = client.post("/api/auth/login", json={"email": email, "password": PW}).json()["access_token"]
    return Api(client, tok, owner.ws), r.json()


def case_ids(api: Api, **params) -> set[str]:
    r = api.get("/cases", params=params)
    assert r.status_code == 200, r.text
    return {c["case_id"] for c in r.json()["items"]}


def test_every_registration_gets_its_own_workspace_as_owner(client):
    a = new_api(client, "tenant-a", with_case=False)
    b = new_api(client, "tenant-b", with_case=False)
    assert a.ws != b.ws
    for api in (a, b):
        ws = client.get("/api/auth/me", headers=api.h).json()["workspaces"]
        assert [w["role"] for w in ws] == ["owner"]
    # the other tenant's workspace does not exist for me
    assert client.get("/api/cases", headers={**a.h, "X-Workspace-ID": b.ws}).status_code == 404


def test_cases_never_cross_workspaces(client):
    a = new_api(client, "iso-a")
    b = new_api(client, "iso-b")
    a.upload("01_SBI_Ravi_Jan.csv")
    assert a.case not in case_ids(b) and b.case not in case_ids(a)
    assert b.get(f"/cases/{a.case}").status_code == 404
    assert b.patch(f"/cases/{a.case}", json={"name": "taken"}).status_code == 404
    assert b.put(f"/cases/{a.case}/members", json={"user_ids": []}).status_code == 404
    # even with the other workspace's case id in the header, nothing of it is reachable
    other = Api(client, b.token, b.ws, a.case)
    for url in ("/transactions", "/persons", "/files", "/dashboard/summary"):
        assert other.get(url).status_code == 404, url
    # and a user of another workspace cannot be given access to my case
    b_user = client.get("/api/auth/me", headers=b.h).json()["user"]["user_id"]
    assert a.put(f"/cases/{a.case}/members", json={"user_ids": [b_user]}).status_code == 422


def test_members_see_only_their_own_cases_and_admins_see_all(client):
    owner = new_api(client, "acl-owner", with_case=False)
    analyst_a, ma = member(client, owner, "analyst")
    analyst_b, mb = member(client, owner, "analyst")
    admin, _ = member(client, owner, "admin")
    case_a = analyst_a.new_case("Analyst A's case")
    case_b = analyst_b.new_case("Analyst B's case")
    case_o = owner.new_case("Owner's case")

    assert case_ids(analyst_a) == {case_a}
    assert case_ids(analyst_b) == {case_b}
    assert case_ids(owner) == case_ids(admin) == {case_a, case_b, case_o}
    # the creator is listed as member and by name
    c = analyst_a.get(f"/cases/{case_a}").json()
    assert c["created_by_name"] == "Analyst" and [m["user_id"] for m in c["members"]] == [ma["user_id"]]

    # another member's case is invisible in every way
    assert analyst_a.get(f"/cases/{case_b}").status_code == 404
    assert analyst_a.patch(f"/cases/{case_b}", json={"name": "mine now"}).status_code == 404
    assert analyst_a.in_case(case_b).get("/transactions").status_code == 404
    assert analyst_a.in_case(case_b).post("/files/upload", files=[("files", ("x.csv", b"a,b"))]).status_code == 404

    # owners and admins: the cases of one selected member
    assert case_ids(owner, user_id=ma["user_id"]) == {case_a}
    assert case_ids(admin, user_id=mb["user_id"]) == {case_b}
    assert analyst_a.get("/cases", params={"user_id": mb["user_id"]}).status_code == 403
    counts = {m["user_id"]: m["case_count"] for m in owner.get("/workspaces/current/members").json()}
    assert counts[ma["user_id"]] == 1 and counts[mb["user_id"]] == 1

    # admins open any case of the workspace
    assert admin.in_case(case_a).get("/transactions").status_code == 200


def test_owner_gives_and_takes_case_access_and_roles_still_apply(client):
    owner = new_api(client, "grant-owner")
    owner.upload("01_SBI_Ravi_Jan.csv")
    viewer, mv = member(client, owner, "viewer")
    reviewer, mr = member(client, owner, "reviewer")
    analyst, _ = member(client, owner, "analyst")
    assert case_ids(viewer) == set() and case_ids(reviewer) == set()
    assert viewer.in_case(owner.case).get("/transactions").status_code == 404

    # only owners and admins decide who may open a case
    assert analyst.put(f"/cases/{owner.case}/members", json={"user_ids": [mv["user_id"]]}).status_code in (403, 404)
    r = owner.put(f"/cases/{owner.case}/members", json={"user_ids": [mv["user_id"], mr["user_id"]]})
    assert r.status_code == 200 and {m["user_id"] for m in r.json()["members"]} == {mv["user_id"], mr["user_id"]}

    v = viewer.in_case(owner.case)
    assert case_ids(viewer) == {owner.case}
    assert v.get("/transactions").json()["total"] == 12  # can read the case
    # ... but the viewer role still cannot upload, export, create cases or change access
    assert v.post("/files/upload", files=[("files", ("01.csv", (SAMPLES / "01_SBI_Ravi_Jan.csv").read_bytes()))]).status_code == 403
    assert v.get("/reports/export", params={"report_type": "transactions", "format": "csv"}).status_code == 403
    assert viewer.post("/cases", json={"name": "viewer case"}).status_code == 403
    assert viewer.put(f"/cases/{owner.case}/members", json={"user_ids": []}).status_code == 403
    # the reviewer can work the review queue of the case it was given
    assert reviewer.in_case(owner.case).get("/review").status_code == 200

    # taking access away closes the case for them at once
    owner.put(f"/cases/{owner.case}/members", json={"user_ids": [mr["user_id"]]})
    assert v.get("/transactions").status_code == 404 and case_ids(viewer) == set()
    actions = [a["action"] for a in owner.get("/audit-logs").json()["items"]]
    assert "case.members" in actions


def test_removing_a_member_ends_their_case_access(client, db):
    from app.models import CaseMember
    owner = new_api(client, "remove-owner", with_case=False)
    analyst, ma = member(client, owner, "analyst")
    case = analyst.new_case("Soon orphaned")
    assert owner.delete(f"/workspaces/current/members/{ma['member_id']}").status_code == 204
    assert db.query(CaseMember).filter(CaseMember.user_id == uuid.UUID(ma["user_id"])).count() == 0
    assert analyst.get("/cases").status_code == 404  # no longer in the workspace at all
    assert case in case_ids(owner)  # the case and its data stay with the workspace


def test_demoting_an_admin_narrows_what_they_see(client):
    owner = new_api(client, "demote-owner", with_case=False)
    admin, madm = member(client, owner, "admin")
    other = owner.new_case("Not theirs")
    mine = admin.new_case("Theirs")
    assert case_ids(admin) == {other, mine}
    owner.patch(f"/workspaces/current/members/{madm['member_id']}", json={"role": "analyst"})
    assert case_ids(admin) == {mine}
    assert admin.in_case(other).get("/transactions").status_code == 404


def test_me_lists_what_each_role_may_do(client):
    """The UI builds its menus and buttons from these permissions, so they must match what the API enforces."""
    from app.core.deps import PERMISSIONS

    owner = new_api(client, "perm-owner", with_case=False)
    for role in ("owner", "admin", "analyst", "reviewer", "viewer"):
        api = owner if role == "owner" else member(client, owner, role)[0]
        ws = client.get("/api/auth/me", headers=api.h).json()["workspaces"]
        mine = next(w for w in ws if w["workspace_id"] == owner.ws)
        assert mine["role"] == role
        assert set(mine["permissions"]) == {p for p, roles in PERMISSIONS.items() if role in roles}, role
    viewer = member(client, owner, "viewer")[0]
    perms = next(w for w in client.get("/api/auth/me", headers=viewer.h).json()["workspaces"])["permissions"]
    assert "view" in perms and "upload" not in perms and "manage_users" not in perms
    # and the API agrees: a viewer cannot create a case or manage members
    assert viewer.post("/cases", json={"name": "nope"}).status_code == 403
    assert client.get("/api/workspaces/current/members", headers=viewer.h).status_code == 403
