from state.patch_generator import PatchGenerator


def test_patch_generator_scopes_multi_class_source_to_target_domain(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    target_dir = project_root / "app" / "contracts"

    source_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = target_dir / "user_contract.py"

    source_file.write_text(
        (
            "class User:\n"
            "    id: int\n"
            "    email: str\n"
            "    is_active: bool = True\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class UserContract:\n"
            "    id: int\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return (
            "# PATCH_START\n"
            "email: str\n"
            "is_active: bool\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user.py",
        candidate_file="app/contracts/user_contract.py",
        required_action="Update contract based on model changes",
        action="modify",
        target_area="contract",
    )

    assert content is not None
    assert "ProductContract" not in content
    assert "sku" not in content
    assert "email" in content
    assert "is_active" in content


def test_patch_generator_scopes_multi_class_source_to_schema_target(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    target_dir = project_root / "app" / "schemas"

    source_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = target_dir / "user_schema.py"

    source_file.write_text(
        (
            "class User:\n"
            "    id: int\n"
            "    email: str\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class UserSchema:\n"
            "    id: int\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return (
            "# PATCH_START\n"
            "email: str\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user.py",
        candidate_file="app/schemas/user_schema.py",
        required_action="Update schema based on model changes",
        action="modify",
        target_area="schema",
    )

    assert content is not None
    assert "ProductSchema" not in content
    assert "sku" not in content
    assert "price" not in content
    assert "email" in content


def test_patch_generator_multi_class_allows_no_change_when_target_already_matches(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    target_dir = project_root / "app" / "contracts"

    source_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = target_dir / "user_contract.py"

    source_file.write_text(
        (
            "class User:\n"
            "    id: int\n"
            "    email: str\n"
            "    is_active: bool\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class UserContract:\n"
            "    id: int\n"
            "    email: str\n"
            "    is_active: bool\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return "NO_CHANGE"

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user.py",
        candidate_file="app/contracts/user_contract.py",
        required_action="Update contract based on model changes",
        action="modify",
        target_area="contract",
    )

    assert content is None


def test_patch_generator_multi_class_fallback_when_target_class_not_found(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    target_dir = project_root / "app" / "contracts"

    source_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = target_dir / "user_contract.py"

    source_file.write_text(
        (
            "class Account:\n"
            "    id: int\n"
            "    email: str\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class UserContract:\n"
            "    id: int\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return (
            "# PATCH_START\n"
            "email: str\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user.py",
        candidate_file="app/contracts/user_contract.py",
        required_action="Update contract based on model changes",
        action="modify",
        target_area="contract",
    )

    assert content is not None


def test_patch_generator_scopes_multi_class_source_to_test_target(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    test_dir = project_root / "tests"

    source_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = test_dir / "test_user_service.py"

    source_file.write_text(
        (
            "class User:\n"
            "    id: int\n"
            "    email: str\n"
            "    is_active: bool = True\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class TestUserService:\n"
            "    def test_existing(self):\n"
            "        assert True\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return (
            "# PATCH_START\n"
            "def test_user_email(self):\n"
            "    assert True\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user.py",
        candidate_file="tests/test_user_service.py",
        required_action="Update tests based on model changes",
        action="modify",
        target_area="test",
    )

    prompt = captured["prompt"]

    assert content is not None
    assert "STRICT SCOPE RULE:" in prompt
    assert "target_domain: user" in prompt
    assert "target_class_name: User" in prompt
    assert "AUTHORITATIVE SOURCE CLASS BLOCK:" in prompt
    assert "class User" in prompt
    assert "class Product" not in prompt.split("AUTHORITATIVE SOURCE CLASS BLOCK:")[1].split("NOTE:")[0]

    assert "def test_user_email(self):" in content
    assert "assert True" in content
    assert "Product" not in content
    assert "sku" not in content
    assert "price" not in content


def test_patch_generator_scopes_multi_word_domain_test_target(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    test_dir = project_root / "tests"

    source_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user_profile.py"
    target_file = test_dir / "test_user_profile_service.py"

    source_file.write_text(
        (
            "class UserProfile:\n"
            "    id: int\n"
            "    display_name: str\n"
            "    avatar_url: str\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
            "    price: float\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class TestUserProfileService:\n"
            "    def test_existing(self):\n"
            "        assert True\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return (
            "# PATCH_START\n"
            "def test_user_profile_display_name(self):\n"
            "    assert True\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    content = generator._generate_content(
        changed_file="app/models/user_profile.py",
        candidate_file="tests/test_user_profile_service.py",
        required_action="Update tests based on model changes",
        action="modify",
        target_area="test",
    )

    prompt = captured["prompt"]

    assert content is not None
    assert "STRICT SCOPE RULE:" in prompt
    assert "target_domain: user_profile" in prompt
    assert "target_class_name: UserProfile" in prompt
    assert "AUTHORITATIVE SOURCE CLASS BLOCK:" in prompt
    assert "class UserProfile" in prompt
    assert "class Product" not in prompt.split("AUTHORITATIVE SOURCE CLASS BLOCK:")[1].split("NOTE:")[0]

    assert "def test_user_profile_display_name(self):" in content
    assert "Product" not in content
    assert "sku" not in content
    assert "price" not in content


def test_patch_generator_generate_returns_append_patch_for_existing_test_target(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    test_dir = project_root / "tests"

    source_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user_profile.py"
    target_file = test_dir / "test_user_profile_service.py"

    source_file.write_text(
        (
            "class UserProfile:\n"
            "    id: int\n"
            "    display_name: str\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class TestUserProfileService:\n"
            "    def test_existing(self):\n"
            "        assert True\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return (
            "# PATCH_START\n"
            "def test_user_profile_display_name(self):\n"
            "    assert True\n"
            "# PATCH_END"
        )

    generator.llm.generate = fake_generate

    context = {
        "changed_file": "app/models/user_profile.py",
        "file_update_plan": {
            "file_update_tasks": [
                {
                    "is_primary": True,
                    "required_action": "Update tests based on model changes",
                    "candidate_file": "tests/test_user_profile_service.py",
                    "exists": True,
                    "reason": "test coverage must reflect model changes",
                }
            ]
        },
    }

    result = generator.generate(context)

    assert result["status"] == "success"
    assert len(result["patches"]) == 1

    patch = result["patches"][0]
    assert patch["file"] == "tests/test_user_profile_service.py"
    assert patch["action"] == "modify"
    assert patch["operation"] == "append"
    assert patch["change_hint"]["target_area"] == "test"
    assert patch["change_hint"]["source"] == "app/models/user_profile.py"
    assert "def test_user_profile_display_name(self):" in patch["content"]
    assert "Product" not in patch["content"]


def test_patch_generator_generate_skips_patch_when_no_change(tmp_path):
    project_root = tmp_path

    source_dir = project_root / "app" / "models"
    contract_dir = project_root / "app" / "contracts"

    source_dir.mkdir(parents=True, exist_ok=True)
    contract_dir.mkdir(parents=True, exist_ok=True)

    source_file = source_dir / "user.py"
    target_file = contract_dir / "user_contract.py"

    source_file.write_text(
        (
            "class User:\n"
            "    id: int\n"
            "    email: str\n"
            "\n"
            "class Product:\n"
            "    id: int\n"
            "    sku: str\n"
        ),
        encoding="utf-8",
    )

    target_file.write_text(
        (
            "class UserContract:\n"
            "    id: int\n"
            "    email: str\n"
        ),
        encoding="utf-8",
    )

    generator = PatchGenerator(str(project_root))

    def fake_generate(prompt: str) -> str:
        return "NO_CHANGE"

    generator.llm.generate = fake_generate

    context = {
        "changed_file": "app/models/user.py",
        "file_update_plan": {
            "file_update_tasks": [
                {
                    "is_primary": True,
                    "required_action": "Update contract based on model changes",
                    "candidate_file": "app/contracts/user_contract.py",
                    "exists": True,
                    "reason": "contract must reflect model changes",
                }
            ]
        },
    }

    result = generator.generate(context)

    assert result["status"] == "skipped"
    assert result["patches"] == []
    assert result["message"] == "No primary file found"
