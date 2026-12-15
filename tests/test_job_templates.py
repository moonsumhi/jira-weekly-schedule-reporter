"""Compatibility checks for standalone backoffice settings and job documents."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient

from app.core.config import Settings, settings
from app.db.mongo import MongoClientManager as DB
from app.db.startup import migrate_remove_deprecated_features, seed_job_form_templates
from app.models.form_template import FormTemplateCreate, FormTemplatePatch
from app.routers.form_templates import create_form_template, get_form_template, patch_form_template
from app.services.inspection_work_plans import is_work_plan, is_work_result


class StandaloneSettingsTests(unittest.TestCase):
    def test_legacy_dotenv_cannot_enable_polling(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("JIRA_BASE_URL=https://example.invalid\nJIRA_EMAIL=test@example.com\n"
                           "JIRA_API_TOKEN=unused\nPILOT_ENABLED=true\n")
            with patch.dict(os.environ, clear=True):
                values = dict(MONGO_URI="mongodb://localhost", APP_DB_NAME="test",
                              JWT_SECRET_KEY="test", JWT_ALGORITHM="HS256", ACCESS_TOKEN_EXPIRE_MINUTES=30)
                current = Settings(_env_file=None, **values).model_dump()
                self.assertEqual(Settings(_env_file=env, **values).model_dump(), current)
                self.assertFalse(any(k.startswith(("JIRA_", "PILOT_")) for k in current))


@unittest.skipUnless(os.environ.get("WORK_DOCUMENT_TEST_MONGO") == "1", "Disposable MongoDB only")
class JobTemplateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        client = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=3000)
        self.db = client["job_template_test_" + uuid4().hex]
        self.addCleanup(client.close)
        self.addAsyncCleanup(client.drop_database, self.db.name)
        self.enterContext(patch.object(DB, "get_db", return_value=self.db))

    async def test_form_identifiers_survive_repeated_startups(self):
        plans, results = ObjectId(), ObjectId()
        await self.db.form_templates.insert_many([
            {"_id": plans, "title": "서비스 계획", "menu": "Job", "jira_issue_key": "JOB-PLAN-SERVICE"},
            {"_id": results, "title": "서비스 결과", "menu": "Job",
             "template_key": "JOB-RESULT", "jira_issue_key": "OLD"},
        ])
        entry = {"_id": ObjectId(), "template_id": str(plans), "data": {"title": "원본"}}
        await self.db.form_entries.insert_one(entry)
        for _ in range(2):
            await seed_job_form_templates()
        self.assertEqual(await self.db.form_templates.count_documents({}), 5)
        plan = await get_form_template("JOB-PLAN-SERVICE")
        self.assertEqual(plan.id, str(plans))
        self.assertEqual(plan, await get_form_template(str(plans)))
        self.assertNotIn("jira_issue_key", plan.model_dump())
        self.assertTrue(is_work_plan(await self.db.form_templates.find_one({"_id": plans})))
        self.assertTrue(is_work_result(await self.db.form_templates.find_one({"_id": results})))
        self.assertEqual(await self.db.form_entries.find_one({}), entry)
        updated = await patch_form_template(plan.template_key, FormTemplatePatch(sort_order=7))
        self.assertEqual((updated.id, updated.sort_order), (plan.id, 7))

    async def test_new_templates_use_only_the_job_key(self):
        data = dict(title="신규 양식", menu="Job", sections=[])
        template = await create_form_template(FormTemplateCreate(template_key="CUSTOM", **data))
        legacy = await create_form_template(FormTemplateCreate(jira_issue_key="CUSTOM", **data))
        self.assertEqual(legacy.id, template.id)
        self.assertEqual(await self.db.form_templates.count_documents({}), 1)
        self.assertNotIn("jira_issue_key", await self.db.form_templates.find_one({}))

    async def test_retired_task_links_do_not_remove_internal_work_or_history(self):
        await self.db.menus.insert_many([
            {"slug": "pilot"}, {"slug": "jira"},
            {"slug": "pm", "submenus": [{"link": "/pilot/tasks"}, {"link": "/jira/forms/a"},
                                        {"link": "/pm/annual-work"}, {"link": "/job/forms/JOB-RESULT"}]},
        ])
        await self.db.users.insert_one({"permissions": ["pm", "job", "jira", "pilot"]})
        await self.db.pilot_poll_state.insert_one({"_id": "processed:old"})
        for _ in range(2):
            await migrate_remove_deprecated_features()
        self.assertEqual(await self.db.menus.count_documents({}), 1)
        menu = await self.db.menus.find_one({"slug": "pm"})
        self.assertEqual([item["link"] for item in menu["submenus"]], ["/pm/annual-work", "/job/forms/JOB-RESULT"])
        self.assertEqual((await self.db.users.find_one({}))["permissions"], ["pm", "job"])
        self.assertEqual(await self.db.pilot_poll_state.count_documents({}), 1)
