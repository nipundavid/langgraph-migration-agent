from dataclasses import dataclass

@dataclass
class MigrationResult:
    code: str
    diagnostics: list[str]
