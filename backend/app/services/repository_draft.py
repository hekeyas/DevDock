import json

from pydantic import BaseModel, Field, ValidationError

from app.services.agent_settings import Connection
from app.services.agent_model import TEXT, structured
from app.services.github import DesktopError, valid_repo_part
from app.services.page_skills import load as load_skill


class Draft(BaseModel):
    name: str
    description: str = Field(max_length=350)
    readme: str = Field(min_length=1, max_length=65536)


def generate(
    brief: str, name: str, description: str, *, connection: Connection | None = None
) -> dict:
    if not brief.strip():
        raise DesktopError("请先描述项目的用途。", 422)
    prompt = (
        load_skill("/new").instructions
        + "\n"
        + "你是仓库文档编辑。根据后面的用户资料生成可编辑的仓库草稿。"
        "有现有名称时尽量保留，否则拟一个可用作 GitHub 仓库名的英文名称（最多 100 字符）。"
        "简介最多 350 字符，README 使用 Markdown 和用户的语言。只写已给定的功能、用法和技术，"
        "不要虚构安装命令、许可证或已完成的实现。仅返回 JSON，不读取文件，不使用工具。\n"
        + json.dumps(
            {"项目构想": brief, "现有名称": name, "现有描述": description},
            ensure_ascii=False,
        )
    )
    try:
        draft = Draft.model_validate(
            structured(
                prompt, {key: TEXT for key in Draft.model_fields}, connection=connection
            )
        )
        if not valid_repo_part(draft.name) or not draft.readme.strip():
            raise ValueError("invalid draft")
        return draft.model_dump()
    except (ValueError, ValidationError):
        raise DesktopError("草稿格式有误，请重新生成。", 502) from None
