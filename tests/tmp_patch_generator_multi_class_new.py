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
