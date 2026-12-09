from dataclasses import dataclass, field
from enum import Enum


class AnalysisOutcome(str, Enum):
    """Conclusion reached from source analysis, independent of execution."""

    MIGRATION_REQUIRED = "MIGRATION_REQUIRED"
    NO_MIGRATION_REQUIRED = "NO_MIGRATION_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"
    ANALYSIS_INCONCLUSIVE = "ANALYSIS_INCONCLUSIVE"


class ExecutionStrategy(str, Enum):
    """How an eligible migration is executed."""

    DIRECT = "DIRECT"
    LLM_ASSISTED = "LLM_ASSISTED"


@dataclass(frozen=True)
class AnalysisResult:
    """Analysis decision and diagnostics for one logical migration scenario."""

    outcome: AnalysisOutcome
    diagnostics: list[str] = field(default_factory=list)
    migration_unit_id: str | None = None
