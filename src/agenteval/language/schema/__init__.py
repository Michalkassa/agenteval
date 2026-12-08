"""Pydantic models, one per file kind (design 6.2, 14).

Check trees are kept as raw mappings here: their shape depends on user-defined
words, so they are validated by the expander, not by these models.
"""

from pydantic import BaseModel

from agenteval.language.schema.agent import AgentFile
from agenteval.language.schema.define import DefineFile
from agenteval.language.schema.group import GroupSpec
from agenteval.language.schema.project import ProjectFile
from agenteval.language.schema.user import UserFile
from agenteval.language.schema.workflow import WorkflowFile

SCHEMAS: dict[str, type[BaseModel]] = {
    "group": GroupSpec,
    "define": DefineFile,
    "agent": AgentFile,
    "user": UserFile,
    "workflow": WorkflowFile,
    "project": ProjectFile,
}

__all__ = [
    "SCHEMAS",
    "AgentFile",
    "DefineFile",
    "GroupSpec",
    "ProjectFile",
    "UserFile",
    "WorkflowFile",
]
