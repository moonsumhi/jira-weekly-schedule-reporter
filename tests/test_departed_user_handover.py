import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId

from app.services import departed_user_handover as handover


class AsyncCursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, length=None):
        return self.rows


class FakeCollection:
    def __init__(self, rows=(), single=None):
        self.rows = rows
        self.single = single

    def find(self, *_args):
        return AsyncCursor(self.rows)

    async def find_one(self, *_args):
        return self.single


class DepartedUserHandoverTests(unittest.IsolatedAsyncioTestCase):
    def test_summary_counts_pending_assigned_and_historical_responsibilities(self):
        record = {
            "_id": ObjectId(),
            "former_user_id": str(ObjectId()),
            "former_user_name": "홍길동",
            "items": [
                {"state": "PENDING"}, {"state": "ASSIGNED"}, {"state": "CLOSED"},
                {"state": "HISTORY"}, {"state": "HISTORY"},
            ],
        }

        summary = handover._summary(record)

        self.assertEqual(summary["pending_count"], 1)
        self.assertEqual(summary["assigned_count"], 1)
        self.assertEqual(summary["closed_count"], 1)
        self.assertEqual(summary["history_count"], 2)
        self.assertEqual(summary["item_count"], 5)

    async def test_assignment_updates_menu_access_for_successor(self):
        former_id, target_id, admin_id = ObjectId(), ObjectId(), ObjectId()
        users = SimpleNamespace(update_one=AsyncMock())
        admin = SimpleNamespace(id=str(admin_id), full_name="관리자", email="admin@example.com")
        record = {"former_user_id": str(former_id), "former_user_name": "홍길동"}
        item = {"kind": "MENU_PERMISSION", "reference_id": "asset", "title": "자산 관리"}
        target = {"_id": target_id, "email": "new@example.com", "full_name": "김후임"}

        with patch.object(handover.DB, "get_users_collection", return_value=users):
            await handover._apply_assignment(record, item, target, admin)

        users.update_one.assert_awaited_once_with(
            {"_id": target_id}, {"$addToSet": {"permissions": "asset"}},
        )

    async def test_capture_archives_menu_memberships_and_task_history(self):
        former_id = ObjectId()
        org_id, project_id = ObjectId(), ObjectId()
        open_issue_id, completed_issue_id = ObjectId(), ObjectId()
        sr_id = ObjectId()
        collections = {
            "menus": FakeCollection([{"slug": "asset", "title": "자산 관리"}]),
            "org_members": FakeCollection([{"org_id": org_id, "role": "ADMIN"}]),
            "project_members": FakeCollection([{"project_id": project_id, "role": "DEVELOPER"}]),
            "organizations": FakeCollection([{"_id": org_id, "name": "운영 조직"}]),
            "projects": FakeCollection([{"_id": project_id, "name": "백오피스", "key": "BO"}]),
            "issues": FakeCollection([
                {"_id": open_issue_id, "project_id": project_id, "project_key": "BO", "number": 1, "title": "진행 작업", "status": "IN_PROGRESS"},
                {"_id": completed_issue_id, "project_id": project_id, "project_key": "BO", "number": 2, "title": "완료 작업", "status": "DONE"},
            ]),
            "srs": FakeCollection([{
                "_id": sr_id, "sr_no": "SR-2026-0310", "title": "infrastructure request",
                "status": "IN_PROGRESS",
            }]), "annual": FakeCollection(),
            "boards": FakeCollection(single=None), "posts": FakeCollection(),
            "drive_documents": FakeCollection(), "drive_folders": FakeCollection(),
        }
        db = {"service_requests": collections["srs"]}
        admin = SimpleNamespace(id=str(ObjectId()), email="admin@example.com", full_name="관리자")
        former = {
            "_id": former_id, "email": "former@example.com", "full_name": "홍길동",
            "permissions": ["asset"],
        }
        patches = (
            patch.object(handover.DB, "get_menus_collection", return_value=collections["menus"]),
            patch.object(handover.DB, "get_pm_org_members_collection", return_value=collections["org_members"]),
            patch.object(handover.DB, "get_pm_project_members_collection", return_value=collections["project_members"]),
            patch.object(handover.DB, "get_pm_organizations_collection", return_value=collections["organizations"]),
            patch.object(handover.DB, "get_pm_projects_collection", return_value=collections["projects"]),
            patch.object(handover.DB, "get_pm_issues_collection", return_value=collections["issues"]),
            patch.object(handover.DB, "get_pm_annual_work_collection", return_value=collections["annual"]),
            patch.object(handover.DB, "get_boards_collection", return_value=collections["boards"]),
            patch.object(handover.DB, "get_board_posts_collection", return_value=collections["posts"]),
            patch.object(handover.DB, "get_db", return_value={
                **db, "drive_documents": collections["drive_documents"],
                "drive_folders": collections["drive_folders"],
            }),
        )
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
            archive = await handover.capture_departure(former, admin, handover.datetime.now(handover.timezone.utc))

        by_kind = {entry["kind"]: entry for entry in archive["items"]}
        self.assertEqual(by_kind["MENU_PERMISSION"]["title"], "자산 관리")
        self.assertEqual(by_kind["ORG_MEMBER"]["title"], "운영 조직")
        self.assertEqual(by_kind["PROJECT_MEMBER"]["title"], "백오피스")
        open_issue = next(entry for entry in archive["items"] if entry["reference_id"] == str(open_issue_id))
        self.assertEqual(open_issue["state"], "PENDING")
        service_request = next(entry for entry in archive["items"] if entry["kind"] == "SERVICE_REQUEST")
        self.assertEqual(service_request["reference_id"], str(sr_id))
        self.assertTrue(service_request["title"].startswith("SR-2026-0310"))
        self.assertNotIn("PERSONAL_BOARD", by_kind)
        history_issue = next(entry for entry in archive["items"] if entry["reference_id"] == str(completed_issue_id))
        self.assertEqual(history_issue["state"], "HISTORY")
        self.assertFalse(history_issue["transferable"])

    async def test_personal_board_and_its_posts_are_hidden_from_old_handover_snapshots(self):
        personal_board_id, shared_board_id = ObjectId(), ObjectId()
        personal_post_id, shared_post_id = ObjectId(), ObjectId()
        items = [
            {"id": "private-board", "kind": "PERSONAL_BOARD", "reference_id": str(personal_board_id)},
            {"id": "private-post", "kind": "BOARD_POST", "reference_id": str(personal_post_id)},
            {"id": "shared-post", "kind": "BOARD_POST", "reference_id": str(shared_post_id)},
        ]
        posts = FakeCollection([
            {"_id": personal_post_id, "board_id": str(personal_board_id)},
            {"_id": shared_post_id, "board_id": str(shared_board_id)},
        ])
        boards = FakeCollection([
            {"_id": personal_board_id, "is_personal": True},
            {"_id": shared_board_id, "is_personal": False},
        ])

        with (
            patch.object(handover.DB, "get_board_posts_collection", return_value=posts),
            patch.object(handover.DB, "get_boards_collection", return_value=boards),
        ):
            filtered = await handover._exclude_personal_board_items(items)

        self.assertEqual([item["id"] for item in filtered], ["shared-post"])

    async def test_personal_board_cannot_be_assigned_from_a_legacy_archive(self):
        former_id, target_id = ObjectId(), ObjectId()
        with self.assertRaises(handover.HTTPException) as raised:
            await handover._apply_assignment(
                {"former_user_id": str(former_id)},
                {"kind": "PERSONAL_BOARD", "reference_id": str(ObjectId())},
                {"_id": target_id},
                SimpleNamespace(id=str(ObjectId()), full_name="관리자", email="admin@example.com"),
            )
        self.assertEqual(raised.exception.status_code, 409)

    async def test_old_sr_snapshot_shows_canonical_number_status_and_project_name(self):
        sr_id, project_id = ObjectId(), ObjectId()
        sr = {
            "_id": sr_id,
            "sr_no": "SR-2026-0310",
            "title": "서버 요청",
            "status": "IN_PROGRESS",
            "converted_project_id": str(project_id),
        }
        projects = FakeCollection([{"_id": project_id, "name": "백오피스", "key": "BO"}])
        issues = FakeCollection()
        database = {"service_requests": FakeCollection([sr])}
        items = [{
            "id": "sr-item", "kind": "SERVICE_REQUEST", "reference_id": str(sr_id),
            "title": f"{project_id} · 3535w35", "status": "IN_PROGRESS", "detail": "상태: IN_PROGRESS",
        }]

        with (
            patch.object(handover.DB, "get_pm_projects_collection", return_value=projects),
            patch.object(handover.DB, "get_pm_issues_collection", return_value=issues),
            patch.object(handover.DB, "get_db", return_value=database),
        ):
            refreshed = await handover._refresh_project_labels(items)

        self.assertEqual(refreshed[0]["title"], "SR-2026-0310 · 서버 요청")
        self.assertEqual(refreshed[0]["project_name"], "백오피스")
        self.assertEqual(refreshed[0]["detail"], "프로젝트: 백오피스")
        self.assertEqual(refreshed[0]["status"], "IN_PROGRESS")

    async def test_issue_assignment_changes_assignee_and_records_history(self):
        former_id, target_id, issue_id, admin_id = (ObjectId() for _ in range(4))
        issues = SimpleNamespace(
            find_one=AsyncMock(return_value={"_id": issue_id, "assignee_id": former_id}),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        admin = SimpleNamespace(id=str(admin_id), full_name="관리자", email="admin@example.com")
        record = {"former_user_id": str(former_id), "former_user_name": "홍길동"}
        item = {"kind": "PM_ISSUE", "reference_id": str(issue_id)}
        target = {"_id": target_id, "email": "new@example.com", "full_name": "김후임"}

        with (
            patch.object(handover.DB, "get_pm_issues_collection", return_value=issues),
            patch("app.services.pm.issue_service.record_history", new_callable=AsyncMock) as history,
        ):
            await handover._apply_assignment(record, item, target, admin)

        issues.update_one.assert_awaited_once_with(
            {"_id": issue_id, "assignee_id": former_id},
            {"$set": {"assignee_id": target_id}, "$unset": {"assignee_name_snapshot": ""}},
        )
        history.assert_awaited_once_with(
            issue_id, admin_id, "assignee_id", "홍길동", "김후임",
        )

    async def test_assignment_claim_matches_same_item_state_atomically(self):
        departure_id, former_id, target_id = ObjectId(), ObjectId(), ObjectId()
        target = {"_id": target_id, "email": "new@example.com", "full_name": "김후임"}
        item = {"id": "responsibility-1", "kind": "MENU_PERMISSION", "state": "PENDING", "reference_id": "asset"}
        record = {"_id": departure_id, "former_user_id": str(former_id), "items": [item]}
        updated = {**record, "items": [{**item, "state": "ASSIGNED", "assigned_user_name": "김후임"}]}
        archives = SimpleNamespace(
            find_one=AsyncMock(side_effect=[record, updated]),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        users = SimpleNamespace(find_one=AsyncMock(return_value=target))
        admin = SimpleNamespace(id=str(ObjectId()), full_name="관리자", email="admin@example.com")

        with (
            patch.object(handover.DB, "get_departed_users_collection", return_value=archives),
            patch.object(handover.DB, "get_users_collection", return_value=users),
            patch.object(handover, "_apply_assignment", new_callable=AsyncMock),
        ):
            result = await handover.assign_item(str(departure_id), item["id"], str(target_id), admin)

        claim = archives.update_one.await_args_list[0]
        self.assertEqual(claim.args[0]["items"], {"$elemMatch": {"id": item["id"], "state": "PENDING"}})
        self.assertEqual(claim.kwargs["array_filters"], [{"item.id": item["id"], "item.state": "PENDING"}])
        self.assertEqual(result["assigned_count"], 1)

    async def test_close_without_assignment_records_reason_and_preserves_source(self):
        departure_id = ObjectId()
        item = {"id": "responsibility-1", "kind": "SERVICE_REQUEST", "state": "PENDING", "transferable": True}
        record = {"_id": departure_id, "status": "COMPLETE", "items": [item]}
        archives = SimpleNamespace(
            find_one=AsyncMock(return_value=record),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        admin = SimpleNamespace(id=str(ObjectId()), full_name="관리자", email="admin@example.com")
        with (
            patch.object(handover.DB, "get_departed_users_collection", return_value=archives),
            patch.object(handover, "get_departure", new_callable=AsyncMock, return_value={"closed_count": 1}),
        ):
            result = await handover.close_item(str(departure_id), item["id"], "  추가 배정 불필요  ", admin)

        self.assertEqual(result["closed_count"], 1)
        update = archives.update_one.await_args
        self.assertEqual(update.args[0]["items"], {"$elemMatch": {"id": item["id"], "state": "PENDING"}})
        self.assertEqual(update.args[1]["$set"]["items.$[item].state"], "CLOSED")
        self.assertEqual(update.args[1]["$set"]["items.$[item].close_reason"], "추가 배정 불필요")
        self.assertEqual(update.kwargs["array_filters"], [{"item.id": item["id"], "item.state": "PENDING"}])

    async def test_close_without_assignment_rejects_already_processed_item(self):
        departure_id = ObjectId()
        record = {"_id": departure_id, "status": "COMPLETE", "items": [
            {"id": "responsibility-1", "kind": "SERVICE_REQUEST", "state": "ASSIGNED"},
        ]}
        archives = SimpleNamespace(find_one=AsyncMock(return_value=record), update_one=AsyncMock())
        admin = SimpleNamespace(id=str(ObjectId()), full_name="관리자", email="admin@example.com")
        with patch.object(handover.DB, "get_departed_users_collection", return_value=archives):
            with self.assertRaises(handover.HTTPException) as raised:
                await handover.close_item(str(departure_id), "responsibility-1", "배정 불필요", admin)
        self.assertEqual(raised.exception.status_code, 409)
        archives.update_one.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
