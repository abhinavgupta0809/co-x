"""Access matrix (spec section 6): every cell against every reading route.

Theo is the viewer and Rina is the other member. Each cell's collection holds
one chunk with its own secret word. A visible word must show up in the route's
response; a hidden word must appear nowhere in it.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import sign_in, use_env

VIEWER, OTHER = "theo", "rina"
OWNERS = {"own": VIEWER, "other": OTHER}

EXPECT = {  # (room kind, owner, level) -> visible
    ("personal", "own", "private"): True, ("personal", "own", "team"): True,
    ("personal", "other", "team"): True, ("personal", "other", "private"): False,
    ("team", "own", "private"): False, ("team", "own", "team"): True,
    ("team", "other", "team"): True, ("team", "other", "private"): False,
    ("personal", "own", "off"): False, ("personal", "other", "off"): False,
    ("team", "own", "off"): False, ("team", "other", "off"): False,
}

SECRETS = {
    ("own", "private"): "Quillmoor", ("own", "team"): "Brackenridge",
    ("own", "off"): "Saltmarsh", ("other", "private"): "Wexcombe",
    ("other", "team"): "Fernhallow", ("other", "off"): "Glimmerstone",
}

STORY_DAY = 9
LATER = {"id": "later", "owner": OTHER, "level": "team", "day": STORY_DAY + 1, "secret": "Driftwell"}

ROUTES = ["/chunks", "/chunks/{id}", "/graph", "/status"]    # /briefs/generate is admin only: see below
ROOMS = {"personal": f"personal:{VIEWER}", "team": "team"}
QUESTION = "What is the latest on " + ", ".join(
    [*SECRETS.values(), LATER["secret"]]) + "?"
MISSING_ID = "no-such-chunk_chunk_0"


def collection_id(owner: str, level: str) -> str:
    return f"{owner}-{level}"


def chunk_id(cid: str) -> str:
    return f"doc-{cid}_chunk_0"


def _collections() -> list[dict]:
    rows = [
        {"id": collection_id(owner, level), "owner": OWNERS[owner], "level": level,
         "day": 3, "secret": secret}
        for (owner, level), secret in SECRETS.items()
    ]
    return rows + [LATER]


def _document(c: dict):
    from app.ingestion.models import Document

    secret = c["secret"]
    return Document(
        id=f"doc-{c['id']}",
        source="note",
        source_type="project_document",
        text=(f"Project {secret} notes.\n"
              f"The {secret} launch plan covers seller fees and checkout timing."),
        metadata={"collection_id": c["id"], "owner": c["owner"], "day": c["day"],
                  "filename": f"{c['id']}.txt"},
    )


def build_world(storage: Path) -> None:
    """Index one chunk per collection and add the collection rows (call inside use_env)."""
    from app.ingestion.pipeline import index_documents
    from app.store import repo, schema as t
    from app.store.db import app_engine

    index_documents([_document(c) for c in _collections()])
    engine = app_engine()
    with engine.begin() as conn:
        for c in _collections():
            conn.execute(repo.insert(conn, t.collections).values(
                id=c["id"], owner=c["owner"], name=f"Collection {c['id']}",
                starting_level=c["level"], level=c["level"]))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    storage = tmp_path_factory.mktemp("matrix") / "storage"
    with use_env(storage):
        build_world(storage)
        yield storage


@pytest.fixture(scope="module")
def theo(world):
    from app.main import app

    with use_env(world):
        with TestClient(app) as c:
            sign_in(c, VIEWER)
            yield c


def read(client, route: str, room: str | None, chunk: str | None = None):
    params = {"room": room} if room else {}
    if route == "/chunks/{id}":
        return client.get(f"/chunks/{chunk}", params=params)
    return client.get(route, params=params)


def assert_same_404(hidden, hidden_id, missing, missing_id):
    assert hidden.status_code == missing.status_code == 404
    assert hidden.text.replace(hidden_id, "<id>") == missing.text.replace(missing_id, "<id>")


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("cell", list(EXPECT), ids=lambda cell: "-".join(cell))
def test_access_matrix(world, theo, route, cell):
    room_kind, owner, level = cell
    secret = SECRETS[(owner, level)]
    cid = chunk_id(collection_id(owner, level))
    room = ROOMS[room_kind]

    with use_env(world):
        response = read(theo, route, room, cid)

        if EXPECT[cell]:
            assert response.status_code == 200, response.text
            if route != "/status":  # /status carries no content to find
                assert secret in response.text
        else:
            assert secret.casefold() not in response.text.casefold()
            if route == "/chunks/{id}":
                missing = read(theo, route, room, MISSING_ID)
                assert_same_404(response, cid, missing, MISSING_ID)
            else:
                assert response.status_code == 200, response.text


@pytest.mark.parametrize("room_kind", ROOMS)
def test_an_item_dated_tomorrow_never_appears_today(world, theo, room_kind):
    room = ROOMS[room_kind]
    later_chunk = chunk_id(LATER["id"])

    with use_env(world):
        for route in ROUTES:
            response = read(theo, route, room, later_chunk)
            assert LATER["secret"].casefold() not in response.text.casefold(), route
        assert_same_404(read(theo, "/chunks/{id}", room, later_chunk), later_chunk,
                        read(theo, "/chunks/{id}", room, MISSING_ID), MISSING_ID)


def test_the_later_item_shows_once_its_day_comes(world, theo):
    with use_env(world):
        try:
            assert theo.post("/day", json={"day": LATER["day"]}).status_code == 200
            assert LATER["secret"] in read(theo, "/chunks", "team").text
            assert read(theo, "/chunks/{id}", "team", chunk_id(LATER["id"])).status_code == 200
        finally:
            theo.post("/day", json={"day": STORY_DAY})


def test_no_room_means_the_callers_personal_room(world, theo):
    with use_env(world):
        body = read(theo, "/chunks", None).text
    assert SECRETS[("own", "private")] in body
    assert SECRETS[("other", "private")] not in body


@pytest.mark.parametrize("route", ROUTES)
def test_another_members_personal_room_is_403(world, theo, route):
    with use_env(world):
        response = read(theo, route, f"personal:{OTHER}", chunk_id(collection_id("other", "private")))
    assert response.status_code == 403
    assert SECRETS[("other", "private")].casefold() not in response.text.casefold()


def test_an_unknown_room_is_404(world, theo):
    with use_env(world):
        assert read(theo, "/chunks", "lobby").status_code == 404


def test_admin_reads_only_team_collections_in_the_team_room(world):
    from app.main import app

    with use_env(world), TestClient(app) as admin:
        sign_in(admin, "admin")
        body = admin.get("/chunks").text  # default room for admin is team
        assert admin.get("/chunks", params={"room": f"personal:{VIEWER}"}).status_code == 403
        assert admin.get("/chunks", params={"room": "personal:admin"}).status_code == 403

    for (owner, level), secret in SECRETS.items():
        assert (secret in body) == (level == "team"), secret


def test_visible_scope_is_the_matrix(world):
    from app.access.scope import Scope, visible_scope

    cells = {collection_id(o, lv) for o, lv in SECRETS} | {LATER["id"]}
    with use_env(world):
        for room_kind, room in ROOMS.items():
            scope = visible_scope(VIEWER, room, STORY_DAY)
            assert isinstance(scope, Scope) and scope.day == STORY_DAY
            expected = {collection_id(o, lv) for (rk, o, lv), seen in EXPECT.items()
                        if rk == room_kind and seen} | {LATER["id"]}
            assert scope.collection_ids & cells == expected
        with pytest.raises(PermissionError):
            visible_scope(VIEWER, f"personal:{OTHER}", STORY_DAY)
        with pytest.raises(PermissionError):
            visible_scope("admin", "personal:admin", STORY_DAY)


# --- Collections, levels, the access screen and the activity log ------------

@pytest.fixture
def mutable_world(tmp_path):
    storage = tmp_path / "storage"
    with use_env(storage):
        build_world(storage)
        yield storage


@pytest.fixture
def two(mutable_world):
    """Signed-in clients for Theo and Rina on a world each test may change."""
    from app.main import app

    with TestClient(app) as theo_c, TestClient(app) as rina_c:
        sign_in(theo_c, VIEWER)
        sign_in(rina_c, OTHER)
        yield theo_c, rina_c


def _cell_ids(rows):
    cells = {collection_id(o, lv) for o, lv in SECRETS} | {LATER["id"]}
    return {row["id"] for row in rows} & cells


def test_collections_lists_only_my_own(two):
    theo_c, _ = two
    rows = theo_c.get("/collections").json()["collections"]
    assert {r["id"]: r["level"] for r in rows if r["id"] in _cell_ids(rows)} == {
        "own-private": "private", "own-team": "team", "own-off": "off"}
    assert all(set(r) >= {"id", "name", "level", "starting_level"} for r in rows)


def test_access_room_lists_what_co_x_can_read_there(two):
    theo_c, _ = two
    team = theo_c.get("/access/team").json()
    personal = theo_c.get(f"/access/personal:{VIEWER}").json()
    assert team["room"] == "team" and team["day"] == STORY_DAY
    assert _cell_ids(team["collections"]) == {"own-team", "other-team", "later"}
    assert _cell_ids(personal["collections"]) == {"own-private", "own-team", "other-team", "later"}
    assert theo_c.get(f"/access/personal:{OTHER}").status_code == 403


def test_only_the_owner_changes_a_level(two):
    theo_c, rina_c = two
    assert theo_c.put("/collections/other-private/level", json={"level": "team"}).status_code == 403
    assert theo_c.put("/collections/nope/level", json={"level": "team"}).status_code == 403
    assert theo_c.put("/collections/own-team/level", json={"level": "public"}).status_code == 422
    assert SECRETS[("other", "private")] not in theo_c.get("/chunks", params={"room": "team"}).text

    response = rina_c.put("/collections/other-private/level", json={"level": "team"})
    assert response.status_code == 200, response.text
    assert response.json() == {"id": "other-private", "level": "team"}
    assert SECRETS[("other", "private")] in theo_c.get("/chunks", params={"room": "team"}).text


def test_admin_cannot_change_a_level(two):
    from app.main import app

    with TestClient(app) as admin:
        sign_in(admin, "admin")
        assert admin.put("/collections/own-private/level", json={"level": "team"}).status_code == 403
        assert admin.get("/collections").json()["collections"] == []


def test_level_changes_land_in_the_activity_log_for_the_right_people(two):
    theo_c, rina_c = two
    rina_c.put("/collections/other-private/level", json={"level": "team"})   # shares to team
    rina_c.put("/collections/other-off/level", json={"level": "private"})    # stays personal

    theo_log = theo_c.get("/activity").json()["activity"]
    rina_log = rina_c.get("/activity").json()["activity"]

    def changes(log):
        return {(e["member_key"], e["detail"]["collection_id"], e["detail"]["to"])
                for e in log if e["action"] == "level_change"}

    assert changes(rina_log) == {("rina", "other-private", "team"), ("rina", "other-off", "private")}
    assert changes(theo_log) == {("rina", "other-private", "team")}
    assert all(set(e) >= {"id", "member_key", "action", "detail", "created_at"} for e in rina_log)


def test_brief_is_admin_only_and_the_admin_gets_only_team_text(world, theo):
    from app.main import app

    with use_env(world):
        assert theo.post("/briefs/generate", json={"question": QUESTION}).status_code == 403
        with TestClient(app) as admin:
            sign_in(admin, "admin")
            response = admin.post("/briefs/generate", json={"question": QUESTION})
    assert response.status_code == 200, response.text
    for (owner, level), secret in SECRETS.items():
        assert (secret.casefold() in response.text.casefold()) == (level == "team"), secret
