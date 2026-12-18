import unittest
from pydantic import ValidationError

from app.models.pm.issue import (
    ISSUE_STATUS_ORDER,
    IssueCreate,
    IssuePatch,
    canonical_issue_status,
)
from app.models.pm.recurring_issue import IssueBlueprint


class IssueTypeTests(unittest.TestCase):
    def test_removed_type_cannot_be_written(self):
        for model in (IssueCreate, IssuePatch, IssueBlueprint):
            with self.subTest(model=model.__name__):
                with self.assertRaises(ValidationError):
                    model(title="일감", type="BUG")
                for kind in ("EPIC", "STORY", "TASK", "SUB_TASK"):
                    self.assertEqual(model(title="일감", type=kind).type, kind)


class IssueStatusCompatibilityTests(unittest.TestCase):
    def test_legacy_implemented_input_is_saved_as_done(self):
        self.assertEqual(IssueCreate(title="완료 업무", status="IMPLEMENTED").status, "DONE")
        self.assertEqual(IssuePatch(status="IMPLEMENTED").status, "DONE")

    def test_legacy_records_share_the_done_column(self):
        self.assertEqual(canonical_issue_status("IMPLEMENTED"), "DONE")
        self.assertEqual(ISSUE_STATUS_ORDER, ["BACKLOG", "TODO", "IN_PROGRESS", "DONE"])


if __name__ == "__main__":
    unittest.main()
