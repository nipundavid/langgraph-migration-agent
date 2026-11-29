from pathlib import Path

from langgraph_migration_agent.reviewing.file_review_decision import (
    FileReviewDecision,
)


class HumanReviewer:

    def review_file(
        self,
        file_path: Path,
        diff: str,
    ) -> FileReviewDecision:

        print(f"\nReviewing: {file_path}")

        if diff:
            print(diff)
        else:
            print("No changes detected.")

        while True:
            response = input("Approve this file? [y/n]: ").strip().lower()

            if response in ("y", "yes"):
                return FileReviewDecision(
                    file_path=file_path,
                    approved=True,
                )

            if response in ("n", "no"):
                return FileReviewDecision(
                    file_path=file_path,
                    approved=False,
                )

            print("Invalid input. Please enter y or n.")