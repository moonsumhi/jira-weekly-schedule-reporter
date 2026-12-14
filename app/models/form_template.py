from typing import Any
from pydantic import AliasChoices, BaseModel, Field


class FormTemplateCreate(BaseModel):
    title: str
    template_key: str = Field(validation_alias=AliasChoices("template_key", "jira_issue_key"))
    sections: list[Any]
    menu: str | None = None
    sort_order: int | None = None


class FormTemplatePatch(BaseModel):
    sort_order: int | None = None


class FormTemplateOut(BaseModel):
    id: str
    title: str
    template_key: str
    sections: list[Any]
    menu: str | None = None
    sort_order: int | None = None
    is_deleted: bool = False
    created_at: str | None = None
