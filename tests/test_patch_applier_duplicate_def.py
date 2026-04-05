"""
Regression test for PatchApplier duplicate-definition false-positive.

Risk: the duplicate-def check uses a substring match:
    name = line.split("(")[0].split(":")[0]   # -> "def test_user_email"
    if name in content:                        # True if file has "def test_user_email_validation"

A patch adding a new method whose name is a prefix of an existing method name is
silently dropped even though it is genuinely new.
"""
import os
import pytest
from state.patch_applier import PatchApplier


def _make_applier(tmp_path):
    return PatchApplier(str(tmp_path))


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
# Core regression: shorter name is a prefix of existing longer name
# ---------------------------------------------------------------------------

def test_new_method_not_dropped_when_longer_sibling_exists(tmp_path):
    """
    Existing file has test_user_email_validation.
    Patch adds test_user_email.
    "def test_user_email" is a substring of "def test_user_email_validation",
    so the naive substring check would falsely treat it as a duplicate.
    The new method must be inserted, not dropped.
    """
    target = tmp_path / "tests" / "test_user.py"
    _write(target, (
        "import unittest\n"
        "\n"
        "class TestUser(unittest.TestCase):\n"
        "    def test_user_email_validation(self):\n"
        "        self.assertIn('@', 'a@b.com')\n"
    ))

    patch_content = (
        "def test_user_email(self):\n"
        "    self.assertEqual('a@b.com', 'a@b.com')\n"
    )

    applier = _make_applier(tmp_path)
    result = applier.apply({
        "patches": [{
            "file": "tests/test_user.py",
            "action": "modify",
            "operation": "append",
            "content": patch_content,
            "instruction": "add test_user_email",
            "reason": "new field coverage",
            "change_hint": {"target_area": "test"},
        }]
    })

    assert result["status"] == "success"
    final = target.read_text(encoding="utf-8")

    # The new method must be present
    assert "def test_user_email(self):" in final, (
        "test_user_email was silently dropped — substring false-positive in duplicate-def check"
    )
    # The original method must still be present
    assert "def test_user_email_validation(self):" in final


def test_new_method_not_dropped_when_prefix_match_on_class(tmp_path):
    """
    Existing schema file has class UserSchemaV2.
    Patch adds a field block that begins with 'class UserSchema' (no V2).
    The substring check would falsely match 'class UserSchema' inside 'class UserSchemaV2'.
    The patch must be applied.
    """
    target = tmp_path / "app" / "schemas" / "user_schema.py"
    _write(target, (
        "class UserSchemaV2:\n"
        "    name: str\n"
        "    email: str\n"
    ))

    patch_content = (
        "class UserSchema:\n"
        "    name: str\n"
        "    email: str\n"
        "    is_active: bool = True\n"
    )

    applier = _make_applier(tmp_path)
    result = applier.apply({
        "patches": [{
            "file": "app/schemas/user_schema.py",
            "action": "modify",
            "operation": "append",
            "content": patch_content,
            "instruction": "add UserSchema",
            "reason": "new class",
            "change_hint": {"target_area": "schema"},
        }]
    })

    assert result["status"] == "success"
    final = target.read_text(encoding="utf-8")

    # UserSchema (without V2) must now be present
    assert "class UserSchema:" in final or "class UserSchema\n" in final or "class UserSchema(" in final, (
        "UserSchema was silently dropped — substring false-positive: "
        "'class UserSchema' is a substring of 'class UserSchemaV2'"
    )


# ---------------------------------------------------------------------------
# Baseline: genuine duplicates must still be skipped
# ---------------------------------------------------------------------------

def test_exact_duplicate_def_is_still_skipped(tmp_path):
    """
    A patch whose method name already exists exactly in the file must be skipped.
    This ensures the fix does not break real duplicate detection.
    """
    target = tmp_path / "tests" / "test_user.py"
    _write(target, (
        "import unittest\n"
        "\n"
        "class TestUser(unittest.TestCase):\n"
        "    def test_user_email(self):\n"
        "        self.assertEqual('a@b.com', 'a@b.com')\n"
    ))

    patch_content = (
        "def test_user_email(self):\n"
        "    self.assertEqual('a@b.com', 'a@b.com')\n"
    )

    applier = _make_applier(tmp_path)
    result = applier.apply({
        "patches": [{
            "file": "tests/test_user.py",
            "action": "modify",
            "operation": "append",
            "content": patch_content,
            "instruction": "add test_user_email",
            "reason": "duplicate",
            "change_hint": {"target_area": "test"},
        }]
    })

    final = target.read_text(encoding="utf-8")
    # Should appear exactly once (not twice)
    assert final.count("def test_user_email(self):") == 1, (
        "Genuine duplicate was inserted a second time — duplicate guard is broken"
    )
