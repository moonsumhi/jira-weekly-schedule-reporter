from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.routers.sr.admin_requests import _apply_server_infra_expiry
from app.routers.sr.requests import _validate_server_infra_detail
from app.utils import mail_notify


def _request(**overrides):
    row = {
        "requestKind": "new",
        "environment": "production",
        "serviceName": "Inventory API",
        "purpose": "Internal service",
        "managerId": "507f1f77bcf86cd799439011",
        "managerName": "Example Owner",
        "managerEmail": "owner@example.com",
        "department": "데이터운영팀",
        "usagePeriod": "3months",
        "extensionYears": "",
        "existingExpiryDate": "",
        "targetVm": "",
        "notes": "",
    }
    row.update(overrides)
    return row


class ServerInfraWorkflowTests(unittest.TestCase):
    def test_legacy_server_infra_request_is_validated(self):
        _validate_server_infra_detail(
            "SERVER_INFRA",
            {
                "serverInfraApplicationType": "LEGACY",
                "targetServer": "app-01",
                "workType": "restart",
                "workDatetime": "2026-12-20T10:00",
                "serviceImpact": "none",
            },
            submit=True,
            description="운영 점검 후 서버 재기동",
        )

    def test_legacy_server_infra_request_requires_work_details(self):
        with self.assertRaises(HTTPException) as raised:
            _validate_server_infra_detail(
                "SERVER_INFRA",
                {"serverInfraApplicationType": "LEGACY", "targetServer": "app-01"},
                submit=True,
                description="",
            )
        self.assertIn("요청 작업 유형", raised.exception.detail)

    def test_unmarked_historical_server_infra_request_remains_accepted(self):
        _validate_server_infra_detail(
            "SERVER_INFRA",
            {"targetServer": "legacy-server", "workType": "restart"},
            submit=True,
        )

    def test_server_infra_submission_accepts_multiple_request_rows(self):
        _validate_server_infra_detail(
            "SERVER_INFRA",
            {"serverInfraRequests": [_request(), _request(serviceName="Batch Worker")]},
            submit=True,
        )

    def test_server_infra_permanent_usage_is_production_only(self):
        with self.assertRaises(HTTPException) as raised:
            _validate_server_infra_detail(
                "SERVER_INFRA",
                {"serverInfraRequests": [_request(environment="development", usagePeriod="permanent")]},
                submit=True,
            )
        self.assertIn("운영 환경", raised.exception.detail)

    def test_server_infra_extension_requires_vm_and_expiry_date(self):
        with self.assertRaises(HTTPException) as raised:
            _validate_server_infra_detail(
                "SERVER_INFRA",
                {"serverInfraRequests": [_request(
                    requestKind="extend", usagePeriod="", extensionYears="1",
                    existingExpiryDate="2027-02-28", targetVm="",
                )]},
                submit=True,
            )
        self.assertIn("대상 VM", raised.exception.detail)

    def test_server_infra_expiry_uses_kst_completion_day_and_clamps_month_end(self):
        detail = {"serverInfraRequests": [
            _request(),
            _request(
                requestKind="extend", usagePeriod="", extensionYears="1",
                existingExpiryDate="2024-02-29", targetVm="vm-01",
            ),
        ]}
        updated = _apply_server_infra_expiry(
            detail,
            datetime(2026, 1, 31, 16, 30, tzinfo=timezone.utc),  # 2026-02-01 in KST
        )
        self.assertEqual(updated["serverInfraRequests"][0]["expiryDate"], "2026-05-01")
        self.assertEqual(updated["serverInfraRequests"][0]["processedAt"], "2026-02-01")
        self.assertEqual(updated["serverInfraRequests"][1]["expiryDate"], "2025-02-28")

class VmTaskEmailTests(unittest.IsolatedAsyncioTestCase):
    async def test_vm_task_creation_sends_mail_to_configured_recipients(self):
        with (
            patch.object(mail_notify, "_load_vm_emails", new_callable=AsyncMock) as load_recipients,
            patch.object(mail_notify, "_post_mail", new_callable=AsyncMock) as post_mail,
        ):
            load_recipients.return_value = ["vm-owner@example.com"]
            await mail_notify.send_vm_task_created_notification(
                {
                    "request_type": "SERVER_INFRA",
                    "sr_no": "SR-2026-1000",
                    "title": "New VM",
                    "requester_name": "Requester",
                    "type_detail": {"serverInfraRequests": [_request(targetVm="vm-01")]},
                },
                "507f1f77bcf86cd799439012",
                "507f1f77bcf86cd799439013",
                12,
            )

        load_recipients.assert_awaited_once()
        post_mail.assert_awaited_once()
        recipients = post_mail.await_args.args[1]
        data_map = post_mail.await_args.args[2]
        self.assertEqual(recipients, ["vm-owner@example.com"])
        self.assertIn("VM 일감 생성", data_map["subject"])
        self.assertIn("vm-01", data_map["description"])
        self.assertIn("issueId=507f1f77bcf86cd799439012", data_map["link"])

def test_server_infra_expiry_uses_kst_completion_day_and_clamps_month_end():
    detail = {"serverInfraRequests": [
        _request(),
        _request(
            requestKind="extend", usagePeriod="", extensionYears="1",
            existingExpiryDate="2024-02-29", targetVm="vm-01",
        ),
    ]}
    updated = _apply_server_infra_expiry(
        detail,
        datetime(2026, 1, 31, 16, 30, tzinfo=timezone.utc),  # 2026-02-01 in KST
    )
    assert updated["serverInfraRequests"][0]["expiryDate"] == "2026-05-01"
    assert updated["serverInfraRequests"][0]["processedAt"] == "2026-02-01"
    assert updated["serverInfraRequests"][1]["expiryDate"] == "2025-02-28"


def test_vm_task_creation_sends_mail_to_configured_recipients(monkeypatch):
    sent = {}

    async def load_recipients():
        return ["vm-owner@example.com"]

    async def post_mail(url, recipients, data_map, log_prefix):
        sent.update(url=url, recipients=recipients, data_map=data_map, log_prefix=log_prefix)

    monkeypatch.setattr(mail_notify, "_load_vm_emails", load_recipients)
    monkeypatch.setattr(mail_notify, "_post_mail", post_mail)
    asyncio.run(mail_notify.send_vm_task_created_notification(
        {
            "request_type": "SERVER_INFRA",
            "sr_no": "SR-2026-1000",
            "title": "New VM",
            "requester_name": "Requester",
            "type_detail": {"serverInfraRequests": [_request(targetVm="vm-01")]},
        },
        "507f1f77bcf86cd799439012",
        "507f1f77bcf86cd799439013",
        12,
    ))

    assert sent["recipients"] == ["vm-owner@example.com"]
    assert "VM 일감 생성" in sent["data_map"]["subject"]
    assert "vm-01" in sent["data_map"]["description"]
    assert "issueId=507f1f77bcf86cd799439012" in sent["data_map"]["link"]
