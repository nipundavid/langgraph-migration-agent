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


@dataclass(frozen=True)
class ProviderRecord:
    """Whether R004 called the proposal provider for one file, and what came of it."""

    provider_called: bool
    # Set only when no call was made: no_migration_unit, no_hook,
    # hook_not_eligible, direct_strategy, provider_not_configured, context_error.
    skip_reason: str | None = None
    # Set only when a call was made: accepted, rejected, provider_error.
    proposal_status: str | None = None
    provider_id: str | None = None
    # The model's own warnings about an accepted proposal: unverified text.
    risk_flags: tuple[str, ...] = ()
