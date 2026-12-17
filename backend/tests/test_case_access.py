"""Who sees which case.

- Registering creates a new workspace owned by the new user; workspaces never see each other's cases.
- Owners and admins add members with a role; the role decides what a member may do.
- Every member sees every case of their workspace and can list the cases of one member; the role still decides what
  they may do inside a case.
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
    # even with the other workspace's case id in the header, nothing of it is reachable
    other = Api(client, b.token, b.ws, a.case)
    for url in ("/transactions", "/persons", "/files", "/dashboard/summary"):
        assert other.get(url).status_code == 404, url
    # nor does the member filter or the directory reach into another workspace
    b_user = client.get("/api/auth/me", headers=b.h).json()["user"]["user_id"]
    assert case_ids(a, user_id=b_user) == set()
    assert b_user not in {e["user_id"] for e in a.get("/workspaces/current/directory").json()}


def test_every_member_sees_every_case_of_the_workspace(client):
    owner = new_api(client, "all-owner", with_case=False)
    analyst_a, ma = member(client, owner, "analyst")
    analyst_b, mb = member(client, owner, "analyst")
    admin, _ = member(client, owner, "admin")
    reviewer, _ = member(client, owner, "reviewer")
    viewer, _ = member(client, owner, "viewer")
    case_a = analyst_a.new_case("Analyst A's case")
    case_b = analyst_b.new_case("Analyst B's case")
    case_o = owner.new_case("Owner's case")
    everything = {case_a, case_b, case_o}
    for api in (owner, admin, analyst_a, analyst_b, reviewer, viewer):
        assert case_ids(api) == everything
    c = viewer.get(f"/cases/{case_a}").json()
    assert c["created_by_name"] == "Analyst" and [m["user_id"] for m in c["members"]] == [ma["user_id"]]

    # anyone can list the cases of one member
    assert case_ids(viewer, user_id=ma["user_id"]) == {case_a}
    assert case_ids(analyst_a, user_id=mb["user_id"]) == {case_b}
    counts = {m["user_id"]: m["case_count"] for m in owner.get("/workspaces/current/members").json()}
    assert counts[ma["user_id"]] == 1 and counts[mb["user_id"]] == 1
    # the directory gives every member names and roles for that filter, without e-mails
    d = viewer.get("/workspaces/current/directory").json()
    assert {ma["user_id"], mb["user_id"]} <= {e["user_id"] for e in d} and "email" not in d[0]


def test_roles_still_decide_what_members_do_in_a_case(client):
    owner = new_api(client, "roles-owner")
    owner.upload("01_SBI_Ravi_Jan.csv")
    viewer, _ = member(client, owner, "viewer")
    reviewer, _ = member(client, owner, "reviewer")
    analyst, _ = member(client, owner, "analyst")
    v = viewer.in_case(owner.case)
    assert v.get("/transactions").json()["total"] == 12  # reads every case
    # ... but a viewer cannot upload, export, create or change cases
    assert v.post("/files/upload", files=[("files", ("01.csv", (SAMPLES / "01_SBI_Ravi_Jan.csv").read_bytes()))]).status_code == 403
    assert v.get("/reports/export", params={"report_type": "transactions", "format": "csv"}).status_code == 403
    assert viewer.post("/cases", json={"name": "viewer case"}).status_code == 403
    assert viewer.patch(f"/cases/{owner.case}", json={"name": "renamed"}).status_code == 403
    # a reviewer works the review queue, an analyst uploads, neither deletes
    assert reviewer.in_case(owner.case).get("/review").status_code == 200
    assert reviewer.in_case(owner.case).post("/files/upload", files=[("files", ("x.csv", b"a,b"))]).status_code == 403
    assert analyst.in_case(owner.case).get("/reports/export", params={"report_type": "transactions", "format": "csv"}).status_code == 200
    assert analyst.delete(f"/cases/{owner.case}", params={"confirm": "x"}).status_code == 403


def test_removing_a_member_ends_their_access(client, db):
    from app.models import CaseMember
    owner = new_api(client, "remove-owner", with_case=False)
    analyst, ma = member(client, owner, "analyst")
    case = analyst.new_case("Soon orphaned")
    assert owner.delete(f"/workspaces/current/members/{ma['member_id']}").status_code == 204
    assert db.query(CaseMember).filter(CaseMember.user_id == uuid.UUID(ma["user_id"])).count() == 0
    assert analyst.get("/cases").status_code == 404  # no longer in the workspace at all
    assert analyst.in_case(case).get("/transactions").status_code == 404
    assert case in case_ids(owner)  # the case and its data stay with the workspace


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

