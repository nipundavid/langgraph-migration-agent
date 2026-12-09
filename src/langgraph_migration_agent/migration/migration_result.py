from dataclasses import dataclass

from langgraph_migration_agent.migration.migration_contracts import (
    AnalysisResult,
    ExecutionStrategy,
)


@dataclass
class MigrationResult:
    """Candidate source and execution metadata for one processed file."""

    code: str
    diagnostics: list[str]
    analysis: AnalysisResult
    strategy: ExecutionStrategy | None = None
