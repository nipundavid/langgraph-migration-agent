from pathlib import Path


class OutputManager:
    """Prepare a fresh candidate directory without deleting existing data."""

    def prepare(self, input_path: Path, output_path: Path | None = None) -> Path:
        if output_path is None:
            output_path = input_path.parent / f"{input_path.name}_migration_output"
        input_resolved, output_resolved = input_path.resolve(), output_path.resolve()
        if (output_resolved == input_resolved
                or input_resolved.is_relative_to(output_resolved)
                or output_resolved.is_relative_to(input_resolved)):
            raise RuntimeError("Output path must be separate from the input path.")
        if output_path.exists():
            if not output_path.is_dir():
                raise ValueError(f"Output path {output_path} exists but is not a directory.")
            raise FileExistsError(f"Candidate output already exists: {output_path}. Choose a fresh run directory.")
        output_path.mkdir(parents=True, exist_ok=False)
        return output_path
