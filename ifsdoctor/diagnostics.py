"""Diagnostic record shared by the parser and the checks."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import rules


@dataclass
class Diagnostic:
    rule: str
    message: str
    file: str
    line: int
    col: int = 1
    severity: str | None = None
    fix: str | None = None
    related: list = field(default_factory=list)  # [(file, line, message)]

    def __post_init__(self):
        if self.severity is None:
            self.severity = rules.get(self.rule).severity

    @property
    def name(self) -> str:
        return rules.get(self.rule).name

    def sort_key(self):
        return (self.file, self.line, self.col, self.rule)

    def to_dict(self) -> dict:
        d = {"rule": self.rule, "name": self.name, "severity": self.severity,
             "message": self.message, "file": self.file, "line": self.line,
             "col": self.col}
        if self.fix:
            d["fix"] = self.fix
        if self.related:
            d["related"] = [{"file": f, "line": ln, "message": m} for f, ln, m in self.related]
        return d
