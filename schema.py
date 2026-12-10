from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


FIELD_LABELS = {
    "material_type": "物料类型",
    "size": "尺寸",
    "quantity": "数量",
    "deadline": "截止日期",
    "channel": "使用渠道",
}
ID_FIELD = "需求编号"
DESCRIPTION_FIELD = "需求描述"
SUBMITTED_FIELD = "提交日"
STATUS_FIELD = "状态"
MISSING_FIELD = "缺失信息"
FOLLOW_UP_FIELD = "追问话术"

MissingField = Literal["material_type", "size", "quantity", "deadline", "channel"]
Status = Literal["可排期", "需补充", "需人工"]
STATUSES = ("可排期", "需补充", "需人工")
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Extraction(BaseModel):
    """Required JSON keys with nullable values for facts not supplied by the requester."""

    model_config = ConfigDict(extra="forbid", strict=True)

    material_type: ShortText | None = Field(description="物料类型")
    size: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]*x[1-9][0-9]*$")] | None = Field(
        description="宽x高，例如 1080x1920"
    )
    quantity: Annotated[int, Field(gt=0)] | None = Field(description="确定的正整数数量")
    deadline: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")] | None = Field(
        description="截止日期，YYYY-MM-DD"
    )
    channel: ShortText | None = Field(description="使用渠道")
    missing_fields: list[MissingField] = Field(description="所有值为 null 的字段名")
    follow_up: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = Field(
        description="有缺项时面向需求方的一句追问，否则为空字符串"
    )

    @model_validator(mode="after")
    def check_missing_fields(self) -> "Extraction":
        missing = {name for name in FIELD_LABELS if getattr(self, name) is None}
        if set(self.missing_fields) != missing or len(self.missing_fields) != len(missing):
            raise ValueError("missing_fields 必须列出全部且仅列出值为 null 的字段，不可重复")
        if bool(missing) != bool(self.follow_up):
            raise ValueError("有缺项时必须提供追问，无缺项时 follow_up 必须为空")
        return self


@dataclass(frozen=True)
class Brief:
    record_id: str
    brief_id: str
    description: str
    submitted_on: str


@dataclass(frozen=True)
class Review:
    brief: Brief
    status: Status
    attempts: int
    extraction: Extraction | None
    follow_up: str
    errors: list[list[str]] = field(default_factory=list)

    def update_record(self) -> dict:
        fields = {
            label: getattr(self.extraction, name) if self.extraction else None
            for name, label in FIELD_LABELS.items()
        }
        missing = self.extraction.missing_fields if self.extraction else []
        fields.update({
            STATUS_FIELD: self.status,
            MISSING_FIELD: "、".join(FIELD_LABELS[name] for name in missing) or None,
            FOLLOW_UP_FIELD: self.follow_up or None,
        })
        return {"record_id": self.brief.record_id, "fields": fields}
