from dataclasses import dataclass, field

from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisResult,
    ExecutionStrategy,
    ProviderRecord,
)


@dataclass
class MigrationResult:
    """Candidate source and execution metadata for one processed file."""

    code: str
    diagnostics: list[str]
    analysis: AnalysisResult
    strategy: ExecutionStrategy | None = None
    provider_record: ProviderRecord | None = None
    scenario_analyses: dict[str, AnalysisResult] = field(default_factory=dict)
