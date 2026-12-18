from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.models.mention import MentionedUser
from app.models.comment_reaction import CommentReactionOut, CommentReactionToggle
from app.models.asset_link import AssetSelection, LinkedAsset


class Attachment(BaseModel):
    file_id: str
    original_name: str
    url: str
    size: int
    content_type: str


IssueType = Literal["EPIC", "STORY", "TASK", "SUB_TASK"]
# Keep historical issues and recurring templates intact. New writes use IssueType.
STORED_TASK_TYPES = ("TASK", "BUG")
IssueStatus = Literal["BACKLOG", "TODO", "IN_PROGRESS", "IMPLEMENTED", "DONE"]
IssuePriority = Literal["LOWEST", "LOW", "MEDIUM", "HIGH", "HIGHEST"]

ISSUE_STATUS_ORDER = ["BACKLOG", "TODO", "IN_PROGRESS", "DONE"]


def canonical_issue_type(value: str) -> str:
    return "TASK" if value in STORED_TASK_TYPES else value


def canonical_issue_status(value: str) -> str:
    """Keep old IMPLEMENTED records readable while using DONE going forward."""
    return "DONE" if value == "IMPLEMENTED" else value


class IssueCreate(AssetSelection):
    annual_work_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    type: IssueType = "TASK"
    status: IssueStatus = "BACKLOG"
    priority: IssuePriority = "MEDIUM"
    assignee_id: Optional[str] = None
    sprint_id: Optional[str] = None
    epic_id: Optional[str] = None
    parent_issue_id: Optional[str] = None
    label_ids: List[str] = []
    start_date: Optional[datetime] = None
    due_date: Optional[datetime] = None
    story_points: Optional[int] = Field(None, ge=0, le=999)
    estimated_effort_md: Optional[str] = None
    effort_md: Optional[str] = None
    attachments: List[Attachment] = []
    show_on_dashboard: bool = False

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        return canonical_issue_status(value)


class InspectionCompletion(BaseModel):
    source_month: str = Field(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
    month: str = Field(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
    version: int = Field(ge=1)


class IssuePatch(AssetSelection):
    inspection_completion: Optional[InspectionCompletion] = None
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    type: Optional[IssueType] = None
    status: Optional[IssueStatus] = None
    priority: Optional[IssuePriority] = None
    assignee_id: Optional[str] = None
    sprint_id: Optional[str] = None
    epic_id: Optional[str] = None
    parent_issue_id: Optional[str] = None
    label_ids: Optional[List[str]] = None
    start_date: Optional[datetime] = None
    due_date: Optional[datetime] = None
    story_points: Optional[int] = Field(None, ge=0, le=999)
    estimated_effort_md: Optional[str] = None
    effort_md: Optional[str] = None
    attachments: Optional[List[Attachment]] = None
    order: Optional[float] = None
    show_on_dashboard: Optional[bool] = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        return canonical_issue_status(value) if value is not None else None


class SubtaskSummary(BaseModel):
    id: str
    number: int
    title: str
    status: IssueStatus
    priority: IssuePriority
    assignee_name: Optional[str] = None


class IssueOut(BaseModel):
    id: str
    project_id: str
    project_key: Optional[str] = None
    project_name: Optional[str] = None
    number: int
    title: str
    description: Optional[str]
    type: IssueType
    status: IssueStatus
    priority: IssuePriority
    assignee_id: Optional[str]
    assignee_name: Optional[str]
    reporter_id: Optional[str]
    reporter_name: Optional[str]
    sprint_id: Optional[str]
    epic_id: Optional[str]
    effective_epic_id: Optional[str] = None
    epic_number: Optional[int] = None
    epic_title: Optional[str] = None
    parent_issue_id: Optional[str] = None
    parent_issue_number: Optional[int] = None
    parent_issue_title: Optional[str] = None
    label_ids: List[str]
    start_date: Optional[datetime] = None
    due_date: Optional[datetime]
    story_points: Optional[int] = None
    estimated_effort_md: Optional[str] = None
    effort_md: Optional[str] = None
    attachments: List[Attachment] = []
    show_on_dashboard: bool = False
    order: float
    linked_sr_id: Optional[str] = None
    linked_sr_no: Optional[str] = None
    subtasks: List[SubtaskSummary] = []
    created_at: datetime
    updated_at: datetime
    linked_assets: list[LinkedAsset] = Field(default_factory=list)


class IssueCommentCreate(BaseModel):
    content: str = Field('', min_length=0)
    parent_id: Optional[str] = None
    attachments: List[Attachment] = []
    mentioned_user_ids: List[str] = []


class IssueCommentPatch(BaseModel):
    content: str = Field(..., min_length=1)
    mentioned_user_ids: List[str] = []


class IssueCommentOut(BaseModel):
    id: str
    issue_id: str
    parent_id: Optional[str] = None
    author_id: str
    author_name: str
    content: str
    attachments: List[Attachment] = []
    mentioned_users: List[MentionedUser] = []
    reactions: List[CommentReactionOut] = []
    created_at: datetime
    updated_at: datetime


class IssueHistoryOut(BaseModel):
    id: str
    issue_id: str
    user_id: str
    user_name: str
    field: str
    old_value: Optional[str]
    new_value: Optional[str]
    created_at: datetime


class LabelCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    color: str = Field("#6B7280", pattern=r"^#[0-9A-Fa-f]{6}$")


class LabelOut(BaseModel):
    id: str
    project_id: str
    name: str
    color: str
