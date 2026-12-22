from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["personal", "project", "knowledge"]
    chat_id: str | None = Field(default=None, min_length=1)
    project_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.kind == "project" and not self.project_id:
            raise ValueError("Project ID required")
        return self


class FileInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    media_type: str = Field(min_length=1)
    scope: Scope

    text_status: Literal[
        "uploaded", "queued", "processing",
        "ready", "failed"
    ]

    index_status: Literal[
        "not_started", "queued", "processing",
        "indexed", "failed"
    ]

    version: str | None = Field(default=None, min_length=1)
    error_code: str | None = Field(default=None, min_length=1)
    text_stage: Literal["extracting", "ocr"] | None = None

    @model_validator(mode="after")
    def validate_text_stage(self):
        if self.text_status == "processing":
            if self.text_stage is None:
                raise ValueError("Text stage required")
        elif self.text_stage is not None:
            raise ValueError("Unexpected text stage")

        return self

    def serialize(self):
        return self.model_dump(exclude_none=True)


class FilePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FileInfo]
    next_cursor: str | None = Field(default=None, min_length=1)

    def serialize(self):
        return self.model_dump(exclude_none=True)
