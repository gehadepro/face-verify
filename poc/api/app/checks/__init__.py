from dataclasses import dataclass, field


@dataclass
class CheckResult:
    name: str
    status: str  # pass | fail | warn | advisory | not_available
    reason: str = ""
    severity: str = ""  # only for status == "fail": retry | review | reject
    score: float | None = None
    details: dict = field(default_factory=dict)
    model_version: str | None = None


def passed(name: str, reason: str = "", **details) -> CheckResult:
    return CheckResult(name=name, status="pass", reason=reason, details=details)


def failed(name: str, severity: str, reason: str, **details) -> CheckResult:
    return CheckResult(name=name, status="fail", severity=severity, reason=reason, details=details)


def warned(name: str, reason: str, **details) -> CheckResult:
    return CheckResult(name=name, status="warn", reason=reason, details=details)
