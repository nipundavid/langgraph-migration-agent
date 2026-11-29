from dataclasses import dataclass
from pathlib import Path


@dataclass
class FileReviewDecision:
    file_path: Path
    approved: bool