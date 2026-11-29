import ast


class SyntaxValidator:

    def validate(self, source_code: str) -> tuple[bool, str | None]:
        """
        Validate Python source code syntax.

        Returns:
            tuple[bool, str | None]:
                (True, None) if syntax is valid.
                (False, error_message) if syntax is invalid.
        """

        try:
            ast.parse(source_code)
            return True, None

        except SyntaxError as exc:
            return False, str(exc)