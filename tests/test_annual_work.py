"""통합 검증은 ANNUAL_TEST_MONGO=1 및 별도 MongoDB에서만 실행한다."""
import asyncio
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient

from app.core.config import settings
from app.db.mongo import MongoClientManager as DB
from app.db.pm_indexes import create_pm_indexes
from app.models.user import UserPublic
from app.routers import pm
from app.routers.auth import get_current_user
from app.services.pm import recurring_issue_service as engine
from app.services.pm.annual_work import _rule_info, copy_previous_year
from app.services import recurring_issue_scheduler as scheduler


class AnnualPreviewTests(unittest.TestCase):
    def test_midyear_rule_requires_only_its_actual_dates_from_creation_in_korea(self):
        link = {"id": ObjectId()}
        tpl = {"name": "개인정보 접속기록 점검", "created_at": datetime(2026, 10, 15),
               "rule": {"mode": "weekday", "weekdays": [{"week": 4, "weekday": 3}]}}
        dates = {"2026-10-22", "2026-11-26", "2026-12-24"}
        info = _rule_info(link, tpl, 2026, "2026-12-14", dates)
        self.assertEqual(info["expected"], 12)
        self.assertTrue(info["all_generated"])
        self.assertEqual(info["missing"], [])
        self.assertIsNone(info["next_date"])
        # 생성 전 회차를 수동 등록해도 누락된 회차를 대신할 수 없다.
        missing = (dates - {"2026-11-26"}) | {"2026-09-24"}
        info = _rule_info(link, tpl, 2026, "2026-12-14", missing)
        self.assertFalse(info["all_generated"])
        self.assertEqual(info["missing"], ["2026-11-26"])
        info = _rule_info(link, tpl, 2026, "2026-12-14", dates - {"2026-12-24"})
        self.assertFalse(info["all_generated"])
        self.assertEqual(info["next_date"], "2026-12-24")
        self.assertFalse(_rule_info(link, tpl, 2027, "2026-12-14")["all_generated"])

    def test_creation_day_counts_from_korean_midnight(self):
        link = {"id": ObjectId()}
        tpl = {"name": "점검", "created_at": datetime(2026, 12, 14, 15, tzinfo=timezone.utc),
               "rule": {"days_of_month": [14, 15]}}
        self.assertFalse(_rule_info(link, tpl, 2026, "2026-12-15")["all_generated"])
        self.assertTrue(_rule_info(link, tpl, 2026, "2026-12-15", {"2026-12-15"})["all_generated"])

    def test_only_elapsed_automatic_occurrences_under_current_rule_can_be_missing(self):
        tpl = {"name": "점검", "rule": {"days_of_month": [1, 15]}, "auto_enabled": True,
               "active": True, "updated_at": datetime(2026, 2, 10)}
        info = _rule_info({"id": ObjectId()}, tpl, 2026, "2026-03-15", {"2026-02-15"})
        self.assertEqual(info["missing"], ["2026-03-01"])
        tpl["auto_enabled"] = False
        self.assertEqual(_rule_info({"id": ObjectId()}, tpl, 2026, "2026-03-15")["missing"], [])

    def test_preview_skips_nonexistent_dates_and_does_not_guess_unknown_rules(self):
        link = {"id": ObjectId()}
        tpl = {"name": "점검", "rule": {"days_of_month": [1, 31]}}
        info = _rule_info(link, tpl, 2026, "2026-02-03")
        self.assertEqual((info["expected"], info["next_date"]), (19, "2026-03-01"))
        self.assertEqual(info["monthly_expected"], [2, 1, 2, 1, 2, 1, 2, 2, 1, 2, 1, 2])
        tpl["rule"]["freq"] = "unknown"
        info = _rule_info(link, tpl, 2026, "2026-02-03")
        self.assertIsNone(info["expected"])
        self.assertFalse(info["all_generated"])


@unittest.skipUnless(os.environ.get("ANNUAL_TEST_MONGO") == "1", "Disposable MongoDB only")
class AnnualIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mongo = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=3000)
        db = mongo["annual_test_" + uuid4().hex]
        self.addCleanup(mongo.close)
        self.addAsyncCleanup(mongo.drop_database, db.name)
        self.enterContext(patch.object(DB, "get_db", return_value=db))
        await create_pm_indexes()
        self.uid, self.pid = ObjectId(), ObjectId()
        self.user = UserPublic(id=str(self.uid), email="qa@example.com", permissions=["pm"])
        await DB.get_users_collection().insert_one({"_id": self.uid, "email": self.user.email, "full_name": "담당자"})
        await DB.get_pm_projects_collection().insert_one({"_id": self.pid, "key": "QA", "name": "검증"})
        await DB.get_pm_project_members_collection().insert_one({"user_id": self.uid, "project_id": self.pid})
        app = FastAPI()
        app.include_router(pm.router)
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.fields = {"year": 2026, "name": "정기 배포", "owner_id": str(self.uid), "category": "서비스 운영",
                       "manual_target": 3, "description": "기준정보"}
        self.path = "/annual-work"
        self.wid = (await self.request("POST", self.path, self.fields, 201))["id"]
        self.work = f"{self.path}/{self.wid}"
        self.rules = "/recurring-issue-templates"
        self.issues = f"/projects/{self.pid}/issues"
        self.template = {"project_id": str(self.pid), "name": "배포", "rule": {"days_of_month": [1, 15]},
                         "blueprint": {"title": "정기 배포", "assignee_id": str(self.uid)}, "lead_days": 3}

    async def request(self, method, path, data=None, code=200):
        response = await self.client.request(method, path, json=data)
        self.assertEqual(response.status_code, code, response.text)
        return response.json() if response.content else None

    async def row(self, year=2026):
        return (await self.request("GET", f"{self.path}?year={year}"))[0]

    async def test_legacy_target_is_preserved_only_on_original_work(self):
        fields = {k: v for k, v in self.fields.items() if k != "manual_target"}
        await self.request("PUT", self.work, dict(fields, planned_months=[1, 4]))
        self.assertEqual((await self.row())["manual_target"], 3)
        await self.request("POST", self.path + "/copy?year=2027")
        self.assertIsNone((await self.row(2027))["manual_target"])
        await self.request("POST", self.path, dict(fields, year=2028), 201)
        self.assertIsNone((await self.row(2028))["manual_target"])

    async def test_multiple_planned_months_survive_edit_copy_and_clear(self):
        fields = dict(self.fields, year=2025, planned_months=[10, 4, 1, 7, 4])
        created = await self.request("POST", self.path, fields, 201)
        item = f"{self.path}/{created['id']}"
        result = await self.row(2025)
        self.assertEqual(result["planned_months"], [1, 4, 7, 10])
        self.assertEqual(result["planned_month"], 1)
        self.assertEqual((result["issues"], result["templates"]), ([], []))
        for invalid in [[0], [13], [1.5], [True]]:
            await self.request("PUT", item, dict(fields, planned_months=invalid), 422)
        await self.request("PUT", self.work, dict(self.fields, planned_months=[12, 1]))
        await self.request("POST", self.path + "/copy?year=2027")
        self.assertEqual((await self.row(2027))["planned_months"], [1, 12])
        await self.request("PUT", self.work, dict(self.fields, planned_months=[]))
        self.assertEqual((await self.row())["planned_months"], [])
        self.assertIsNone((await self.row())["planned_month"])
        self.assertEqual((await self.row(2027))["planned_months"], [1, 12])

    async def test_single_month_documents_and_legacy_updates(self):
        collection = DB.get_db()[DB.PM_ANNUAL_WORK]
        await collection.update_one({"_id": ObjectId(self.wid)}, {"$set": {"planned_month": 1}, "$unset": {"planned_months": ""}})
        self.assertEqual((await self.row())["planned_months"], [1])
        await self.request("PUT", self.work, dict(self.fields, planned_months=[1, 7]))
        await self.request("PUT", self.work, dict(self.fields, planned_month=1))
        self.assertEqual((await self.row())["planned_months"], [1, 7])
        await self.request("PUT", self.work, dict(self.fields, planned_months=[]))
        self.assertEqual((await self.row())["planned_months"], [])

    async def test_one_off_edit_calendar_completion_copy_and_unlink(self):
        self.assertEqual((await self.row())["issues"], [])
        payload = {"title": "인증서", "annual_work_id": self.wid, "assignee_id": str(self.uid),
                   "due_date": "2026-01-31T15:00:00Z", "show_on_dashboard": True}
        issue = await self.request("POST", self.issues, payload, 201)
        iid = issue["id"]
        self.assertEqual((await self.row())["issues"][0]["due"], "2026-02-01")
        calendar = "/dashboard/my-issues?include_annual=true"
        self.assertEqual((await self.request("GET", calendar))[0]["annual_work_id"], self.wid)
        events = await self.request("GET", "/work-status?start_date=2026-01-01&end_date=2026-02-02")
        self.assertEqual(events[0]["annual_work_id"], self.wid)
        link = f"{self.work}/issues/{iid}"
        await self.request("PUT", link, code=405)
        await self.request("PATCH", f"{self.issues}/{iid}", {"status": "DONE", "due_date": "2026-03-01T00:00:00Z"})
        live = (await self.row())["issues"][0]
        self.assertEqual((live["status"], live["due"], live["assignee"]), ("DONE", "2026-03-01", "담당자"))
        self.assertEqual(await self.request("GET", calendar), [])
        await self.request("PUT", self.work, dict(self.fields, planned_month=13), 422)
        await self.request("PUT", self.work, dict(self.fields, name="갱신", planned_month=4))
        await self.request("POST", self.path + "/copy?year=2027")
        copied = await self.row(2027)
        self.assertEqual((copied["name"], copied["planned_month"], copied["issues"]), ("갱신", 4, []))
        await self.request("DELETE", link, code=204)
        self.assertEqual((await self.row())["issues"], [])
        await self.request("PUT", link, code=405)
        await self.request("DELETE", self.work, code=204)
        await self.request("GET", f"{self.issues}/{iid}")
        self.assertEqual(await DB.get_ddays_collection().count_documents({}), 0)

    async def test_rule_engine_initial_existing_future_and_concurrent_generation(self):
        await self.request("PUT", self.work, dict(self.fields, planned_months=[1, 4, 7, 10]))
        t = await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid), 201)
        tid = t["id"]
        first = await self.row()
        self.assertEqual(first["issues"], [])
        self.assertEqual(first["templates"][0]["expected"], 24)
        tpl = await engine.get_template(tid)
        await asyncio.gather(engine.generate_due(tpl, datetime(2025, 12, 30, tzinfo=timezone.utc)),
                             engine.generate_month(tpl, 2026, 1))
        again = await self.request("POST", f"{self.rules}/{tid}/generate?year=2026&month=1")
        self.assertEqual((len(again["created"]), len(again["skipped"])), (0, 2))
        await engine.generate_month(tpl, 2027, 1)
        self.assertEqual(len((await self.row())["issues"]), 2)
        await self.request("POST", self.path + "/copy?year=2027")
        self.assertEqual((await self.request("POST", self.path + "/copy?year=2027"))["skipped"], 1)
        copied = await self.row(2027)
        self.assertEqual(copied["planned_months"], [1, 4, 7, 10])
        self.assertEqual([t["id"] for t in copied["templates"]], [tid])
        self.assertEqual({i["occurrence_date"] for i in copied["issues"]}, {"2027-01-01", "2027-01-15"})
        await self.request("PUT", f"{self.path}/{copied['id']}/templates/{tid}", code=409)
        self.assertEqual(len((await self.row(2027))["issues"]), 2)
        calendar = await self.request("GET", "/dashboard/my-issues?include_annual=true")
        self.assertCountEqual([i["annual_work_id"] for i in calendar], [self.wid] * 2 + [copied["id"]] * 2)
        events = await self.request("GET", "/work-status?start_date=2026-01-01&end_date=2026-01-31")
        self.assertEqual([i["annual_work_id"] for i in events if i["due_date"].startswith("2026-")], [self.wid] * 2)
        second = await self.request("POST", self.rules, self.template, 201)
        options = await self.request("GET", self.rules + "?accessible_only=true")
        self.assertIn(second["id"], [o["id"] for o in options])
        link = f"{self.work}/templates/{second['id']}"
        await self.request("PUT", link, code=204)
        await self.request("PUT", link, code=409)
        self.assertEqual(len((await self.row())["templates"]), 2)
        await self.request("DELETE", link, code=204)
        await self.request("GET", f"{self.rules}/{second['id']}")
        await self.request("PATCH", f"{self.rules}/{tid}", {"rule": {"days_of_month": [2]}})
        self.assertEqual((await self.row())["templates"][0]["expected"], 12)
        await self.request("DELETE", f"{self.rules}/{tid}", code=204)
        self.assertEqual(len((await self.row())["issues"]), 2)
        self.assertIsNone((await self.row())["templates"][0]["expected"])

    async def test_old_usage_flag_does_not_block_scheduling_or_rollover(self):
        old_fields = dict(self.fields, active=False)
        await self.request("POST", self.path, dict(old_fields, year=2025), 201)
        self.assertTrue((await self.row(2025))["active"])
        await self.request("PUT", self.work, old_fields)
        self.assertTrue((await self.row())["active"])

        # Existing records may still have the old flag set in the database.
        await DB.get_db()[DB.PM_ANNUAL_WORK].update_one({"_id": ObjectId(self.wid)}, {"$set": {"active": False}})
        self.assertTrue((await self.row())["active"])
        await self.request("POST", self.issues, {"title": "일정", "annual_work_id": self.wid}, 201)
        rule = await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid), 201)
        await copy_previous_year(2027)
        copied = await self.row(2027)
        self.assertTrue(copied["active"])
        self.assertEqual([r["id"] for r in copied["templates"]], [rule["id"]])
        self.assertEqual(copied["issues"], [])

    async def test_annual_rollover_keeps_rules_without_copying_schedules_or_reverting_changes(self):
        rule = dict(self.template, annual_work_id=self.wid)
        first = await self.request("POST", self.rules, rule, 201)
        second = await self.request("POST", self.rules, dict(rule, auto_enabled=False), 201)
        await self.request("POST", self.rules, dict(rule, active=False), 201)
        deleted = await self.request("POST", self.rules, rule, 201)
        await self.request("DELETE", f"{self.rules}/{deleted['id']}", code=204)
        await self.request("POST", self.issues, {"title": "별도 작업", "annual_work_id": self.wid}, 201)
        await self.request("POST", self.path, dict(self.fields, name="일회성"), 201)
        inactive_only = await self.request("POST", self.path, dict(self.fields, name="비활성 규칙만 연결"), 201)
        await self.request("POST", self.rules, dict(rule, annual_work_id=inactive_only["id"], active=False), 201)
        tpl = await engine.get_template(first["id"])
        await engine.generate_month(tpl, 2026, 12)
        await engine.generate_due(tpl, datetime(2026, 12, 30, tzinfo=timezone.utc))
        await asyncio.gather(copy_previous_year(2027), copy_previous_year(2027))
        rows = await self.request("GET", self.path + "?year=2027")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertNotEqual(row["id"], self.wid)
        self.assertCountEqual([t["id"] for t in row["templates"]], [first["id"], second["id"]])
        self.assertEqual([i["occurrence_date"] for i in row["issues"]], ["2027-01-01"])
        self.assertEqual(await DB.get_pm_issues_collection().count_documents({}), 4)
        await self.request("DELETE", f"{self.path}/{row['id']}/templates/{first['id']}", code=204)
        await copy_previous_year(2027)
        self.assertEqual((await self.row(2027))["issues"], [])
        originals = await self.request("GET", self.path + "?year=2026")
        self.assertEqual(len(next(w for w in originals if w["id"] == self.wid)["issues"]), 3)
        await copy_previous_year(2028)
        self.assertEqual([t["id"] for t in (await self.row(2028))["templates"]], [second["id"]])
        await self.request("DELETE", f"{self.path}/{row['id']}", code=204)
        await copy_previous_year(2027)
        self.assertEqual(await self.request("GET", self.path + "?year=2027"), [])

    async def test_scheduler_uses_korean_year_even_when_only_manual_rules_exist(self):
        t = await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid, auto_enabled=False), 201)
        with patch.object(scheduler, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 31, 15, 1, tzinfo=timezone.utc)
            await scheduler.RecurringIssueScheduler()._run_once()
        row = await self.row(2027)
        self.assertEqual([rule["id"] for rule in row["templates"]], [t["id"]])
        self.assertEqual(row["issues"], [])

    async def test_rollover_failure_does_not_block_generation(self):
        await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid), 201)
        with patch.object(scheduler, "copy_previous_year", side_effect=RuntimeError("test")), \
                patch.object(engine, "generate_due", new=AsyncMock(return_value=[])) as generate, \
                self.assertLogs(scheduler.logger, level="ERROR"):
            await scheduler.RecurringIssueScheduler()._run_once()
        generate.assert_awaited_once()

    async def test_manual_copy_preserves_project_permissions(self):
        await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid), 201)
        self.user.id = str(ObjectId())
        self.assertEqual(await self.request("POST", self.path + "/copy?year=2027"), {"copied": 0, "skipped": 1})
        await copy_previous_year(2027)
        row = await self.row(2027)
        self.assertTrue(row["restricted"])
        self.assertFalse(row["editable"])
        self.assertEqual(row["templates"], [])

    async def test_permissions_and_duplicate_links(self):
        t = await self.request("POST", self.rules, dict(self.template, annual_work_id=self.wid), 201)
        other = await self.request("POST", self.path, dict(self.fields, name="점검"), 201)
        await self.request("PUT", f"{self.path}/{other['id']}/templates/{t['id']}", code=409)
        self.user.id = str(ObjectId())
        await self.request("DELETE", self.work, code=403)
        self.assertEqual(await self.request("GET", self.rules + "?accessible_only=true"), [])
        rows = await self.request("GET", self.path + "?year=2026")
        self.assertTrue(all(not w["templates"] and not w["issues"] for w in rows))
        self.user.permissions = []
        await self.request("GET", self.path + "?year=2026", code=403)
