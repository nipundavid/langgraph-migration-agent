from textwrap import dedent

from langgraph_migration_agent.validation.syntax_validator import SyntaxValidator


def test_valid_python_code():
    source_code = dedent("""
        def hello():
            print("Hello")
    """)

    validator = SyntaxValidator()

    is_valid, error = validator.validate(source_code)

    assert is_valid is True
    assert error is None


def test_invalid_python_code():
    source_code = dedent("""
        def hello(
            print("Hello")
    """)

    validator = SyntaxValidator()

    is_valid, error = validator.validate(source_code)

    assert is_valid is False
    assert error is not None


def test_empty_source_code():
    validator = SyntaxValidator()

    is_valid, error = validator.validate("")

    assert is_valid is True
    assert error is None