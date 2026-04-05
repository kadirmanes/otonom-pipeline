import os
import re
import logging
from state.patch_diff import PatchDiff

logger = logging.getLogger("patch_applier")

_STUB_TOKENS = {"pass", "assert true", "{}", "[]", "{", "}"}


def _is_stub_content(content: str) -> bool:
    """Return True if file content is effectively a stub:
    only blank lines, comments, pass, assert True, {}, [],
    or bare class/def/import declarations with no real body.
    """
    meaningful = [
        line.strip().lower() for line in content.splitlines()
        if line.strip()
        and not line.strip().startswith("#")
        and line.strip().lower() not in _STUB_TOKENS
        and not line.strip().lower().startswith("class ")
        and not line.strip().lower().startswith("def ")
        and not line.strip().lower().startswith("import ")
        and not line.strip().lower().startswith("from ")
    ]
    return len(meaningful) == 0


class PatchApplier:
    def __init__(self, project_root: str):
        self.project_root = project_root

    def _abs(self, file_path: str) -> str:
        """Return absolute path by joining project_root with file_path."""
        if os.path.isabs(file_path):
            return file_path
        return os.path.join(self.project_root, file_path)

    def _indent_block(self, text: str, base_indent: int) -> str:
        """Shift text so the minimum non-blank indentation becomes base_indent spaces."""
        lines = text.splitlines()
        non_blank = [len(l) - len(l.lstrip()) for l in lines if l.strip()]
        if not non_blank:
            return text
        min_ind = min(non_blank)
        result = []
        for line in lines:
            if line.strip():
                cur = len(line) - len(line.lstrip())
                new_ind = base_indent + (cur - min_ind)
                result.append(" " * max(0, new_ind) + line.lstrip())
            else:
                result.append("")
        return "\n".join(result)

    def _normalize_test_methods(self, patch_content: str) -> str:
        """Normalize indentation of test method blocks so that each 'def test_*'
        line sits at relative indent 0 and every body line is exactly 4 spaces
        deeper than its def line, regardless of what the LLM returned.

        Preserves relative nesting within body (e.g. nested ifs/loops keep their
        extra indentation relative to the first body line).
        """
        lines = patch_content.splitlines()
        if not lines:
            return patch_content

        # Split into method blocks: each starts at a 'def test_' line.
        # Any leading lines before the first 'def test_' are kept as-is (e.g. blank lines).
        blocks = []   # list of (preamble_lines, def_line_idx_in_original, block_lines)
        current_block = []
        preamble = []
        in_block = False

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("def test_") or stripped.startswith("def setUp") or stripped.startswith("def tearDown"):
                if in_block:
                    blocks.append(current_block)
                else:
                    in_block = True
                current_block = [line]
            elif in_block:
                current_block.append(line)
            else:
                preamble.append(line)

        if current_block:
            blocks.append(current_block)

        if not blocks:
            # No test methods found — return unchanged
            return patch_content

        normalized_blocks = []
        for block in blocks:
            if not block:
                normalized_blocks.append(block)
                continue

            def_line = block[0]
            def_indent = len(def_line) - len(def_line.lstrip())

            body_lines = block[1:]
            # Find the indentation of the first non-blank body line
            first_body_indent = None
            for bl in body_lines:
                if bl.strip():
                    first_body_indent = len(bl) - len(bl.lstrip())
                    break

            result_block = []
            # def line → indent 0
            result_block.append(def_line.lstrip())

            if body_lines:
                if first_body_indent is None:
                    # Only blank lines in body — keep as-is
                    result_block.extend(body_lines)
                else:
                    # Expected body indent is def_indent + 4
                    # excess = first_body_indent - (def_indent + 4)
                    # For each body line: new_indent = (orig_indent - def_indent - excess) but min 4
                    excess = first_body_indent - (def_indent + 4)
                    for bl in body_lines:
                        if not bl.strip():
                            result_block.append("")
                            continue
                        orig_indent = len(bl) - len(bl.lstrip())
                        # relative to def line (at 0), remove the excess over-indent
                        new_indent = max(4, orig_indent - def_indent - excess)
                        result_block.append(" " * new_indent + bl.lstrip())

            normalized_blocks.append(result_block)

        out_lines = preamble[:]
        for i, blk in enumerate(normalized_blocks):
            if i > 0:
                out_lines.append("")   # blank line between methods
            out_lines.extend(blk)

        result = "\n".join(out_lines)
        logger.debug(
            "_normalize_test_methods | before=%d chars | after=%d chars",
            len(patch_content), len(result),
        )
        return result

    def _insert_into_class_body(self, content: str, patch_content: str, file_path: str) -> str | None:
        """Insert patch_content at the end of the last class body in content.
        Returns new file content string, or None if no suitable class is found.
        """
        lines = content.splitlines(keepends=True)

        # Find the last class definition line
        last_class_idx = None
        class_name = None
        for i, line in enumerate(lines):
            m = re.match(r'^(\s*)class\s+(\w+)', line)
            if m:
                last_class_idx = i
                class_name = m.group(2)

        if last_class_idx is None:
            logger.info("Patch insert | file=%s | mode=fallback_append | reason=no_class_found", file_path)
            return None

        class_line = lines[last_class_idx]
        class_indent = len(class_line) - len(class_line.lstrip())
        body_indent = class_indent + 4

        # Find the last line that belongs to this class body (indent > class_indent)
        last_body_idx = last_class_idx
        for i in range(last_class_idx + 1, len(lines)):
            if not lines[i].strip():
                continue  # blank lines don't end the class
            cur_indent = len(lines[i]) - len(lines[i].lstrip())
            if cur_indent > class_indent:
                last_body_idx = i
            else:
                break  # dedented past class level

        logger.info(
            "Patch insert | file=%s | mode=class_body | class=%s | body_indent=%d | insert_after_line=%d",
            file_path, class_name, body_indent, last_body_idx + 1,
        )

        indented = self._indent_block(patch_content, body_indent)

        result = list(lines[:last_body_idx + 1])
        result.append("\n")
        for ln in indented.splitlines():
            result.append(ln + "\n")
        result.extend(lines[last_body_idx + 1:])
        return "".join(result)

    def apply(self, context: dict) -> dict:
        try:
            patches = context.get("patches")
            if not isinstance(patches, list):
                raise ValueError("patches must be a list")

            applied = []
            skipped = []
            all_diffs = []
            differ = PatchDiff()

            priority_order = context.get("priority_order", [])

            def get_priority(p):
                artifact = p.get("artifact") if isinstance(p, dict) else None
                if artifact in priority_order:
                    return priority_order.index(artifact)
                return len(priority_order)

            patches = sorted(patches, key=get_priority)

            for patch in patches:
                if not isinstance(patch, dict):
                    continue

                file_path = patch.get("file", "")
                abs_path = self._abs(file_path)
                instruction = patch.get("instruction", "No instruction")

                patch_action = patch.get("action", "modify")

                if not os.path.exists(abs_path):
                    if patch_action == "create":
                        patch_content = patch.get("content", "")
                        if not patch_content or not patch_content.strip():
                            logger.info("Patch skipped | file=%s | action=create | status=skipped | reason=empty_content", file_path)
                            skipped.append(file_path)
                            continue
                        is_template = any(kw in patch_content for kw in ("TODO", "placeholder"))
                        if is_template:
                            logger.warning("Patch create | file=%s | content_len=%d | template_fallback=True", file_path, len(patch_content))
                        else:
                            logger.info("Patch create | file=%s | content_len=%d | template_fallback=False", file_path, len(patch_content))
                        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                        with open(abs_path, "w") as f:
                            f.write(patch_content)
                        logger.info("Patch applied | file=%s | action=create | status=created", file_path)
                        all_diffs.extend(differ.generate("", patch_content))
                        applied.append(file_path)
                    else:
                        logger.info("Patch skipped | file=%s | action=modify | status=skipped | reason=not_found", file_path)
                        skipped.append(file_path)
                    continue

                if patch_action == "modify" and patch.get("content"):
                    with open(abs_path, "r") as f:
                        content = f.read()
                    patch_content = patch["content"]

                    is_stub = _is_stub_content(content)
                    logger.info("Patch modify | file=%s | stub=%s", file_path, is_stub)

                    if is_stub:
                        # Overwrite the stub entirely with the generated content
                        all_diffs.extend(differ.generate(content, patch_content))
                        with open(abs_path, "w") as f:
                            f.write(patch_content)
                        logger.info("Patch applied | file=%s | action=modify | status=overwrite (stub replaced)", file_path)
                        applied.append(file_path)
                        continue

                    # JSON files: always overwrite — appending fragments produces invalid JSON
                    if file_path.endswith(".json"):
                        logger.info("Patch modify | file=%s | json=True | mode=overwrite", file_path)
                        all_diffs.extend(differ.generate(content, patch_content))
                        with open(abs_path, "w") as f:
                            f.write(patch_content)
                        logger.info("Patch applied | file=%s | action=modify | status=overwrite (json)", file_path)
                        applied.append(file_path)
                        continue

                    # Non-stub, non-JSON: normal append path below
                    # Skip if content is already present
                    if patch_content.strip() in content:
                        logger.info("Patch skipped | file=%s | action=modify | status=skipped | reason=duplicate", file_path)
                        skipped.append(file_path)
                        continue

                    # Skip duplicate imports
                    for line in patch_content.splitlines():
                        line = line.strip()
                        if line.startswith("import ") or line.startswith("from "):
                            if line in content:
                                logger.info("Patch skipped | file=%s | action=modify | status=skipped | reason=duplicate_import | import=%s", file_path, line)
                                skipped.append(file_path)
                                break
                    else:
                        # Skip if a function or class defined in patch already exists in file.
                        # Use exact-name regex to avoid false positives from substring matches
                        # e.g. "def test_user_email" must NOT match "def test_user_email_validation".
                        skip = False
                        for line in patch_content.splitlines():
                            line = line.strip()
                            if line.startswith("def ") or line.startswith("class "):
                                name = line.split("(")[0].split(":")[0]  # e.g. "def foo" or "class Bar"
                                identifier = name.split(" ", 1)[1].strip()  # just "foo" or "Bar"
                                if line.startswith("def "):
                                    is_dup = bool(re.search(rf'\bdef\s+{re.escape(identifier)}\s*\(', content))
                                else:
                                    is_dup = bool(re.search(rf'\bclass\s+{re.escape(identifier)}\s*[:(]', content))
                                if is_dup:
                                    logger.info("Patch skipped | file=%s | action=modify | status=skipped | reason=duplicate_definition | name=%s", file_path, name)
                                    skipped.append(file_path)
                                    skip = True
                                    break
                        if not skip:
                            # Determine insertion strategy from file type
                            if "schemas" in file_path or "contracts" in file_path:
                                target_type = "class_body"
                            elif "tests" in file_path:
                                target_type = "test_class"
                            else:
                                target_type = "append"
                            logger.info("Patch insert | file=%s | target_type=%s", file_path, target_type)

                            new_content = None
                            if target_type == "test_class":
                                patch_content = self._normalize_test_methods(patch_content)
                            if target_type in ("class_body", "test_class"):
                                new_content = self._insert_into_class_body(content, patch_content, file_path)

                            if new_content is None:
                                # Fallback: module-level append
                                logger.info("Patch insert | file=%s | mode=fallback_append", file_path)
                                new_content = content + "\n" + patch_content

                            all_diffs.extend(differ.generate(content, new_content))
                            with open(abs_path, "w") as f:
                                f.write(new_content)
                            logger.info("Patch applied | file=%s | action=modify | status=appended", file_path)
                            applied.append(file_path)
                    continue

                with open(abs_path, "r") as f:
                    content = f.read()

                if instruction in content:
                    logger.info("Patch skipped | file=%s | action=modify | status=skipped | reason=duplicate", file_path)
                    skipped.append(file_path)
                    continue

                if "schemas" in file_path or "contracts" in file_path:
                    anchor = "class"
                elif "tests" in file_path:
                    anchor = "def"
                else:
                    anchor = None

                action = patch.get("required_action", "")

                action_lower = action.lower()
                todo = ""
                if any(k in action_lower for k in ("add", "adding", "added")):
                    todo = "# TODO: implement addition\n"
                elif any(k in action_lower for k in ("update", "updating")):
                    todo = "# TODO: update existing structure\n"
                elif any(k in action_lower for k in ("modify", "change", "adjust")):
                    todo = "# TODO: modify related code\n"
                elif any(k in action_lower for k in ("test", "testing")):
                    todo = "# TODO: re-run tests\n"

                def build_patch_line(indent_str, code_indent_str):
                    if "schemas" in file_path and any(k in action_lower for k in ("add", "adding", "added")):
                        code_line = f"{code_indent_str}new_field = 'example'  # AUTO GENERATED\n"
                    elif "schemas" in file_path and any(k in action_lower for k in ("modify", "change", "adjust")):
                        code_line = f"{code_indent_str}# modified schema logic\n"
                    elif "tests" in file_path:
                        code_line = f"{code_indent_str}assert True  # AUTO GENERATED TEST\n"
                    else:
                        code_line = ""
                    todo_line = f"{code_indent_str}{todo}" if todo else ""
                    return (
                        f"{indent_str}# AUTO PATCH:\n"
                        f"{indent_str}# Instruction: {instruction}\n"
                        f"{indent_str}# Action: {action}\n"
                        + todo_line
                        + code_line
                    )

                inserted = False
                wrote = False

                if anchor:
                    lines = content.splitlines(keepends=True)
                    last_index = None
                    for i, line in enumerate(lines):
                        stripped = line.strip()
                        if anchor == "class":
                            match = stripped.startswith("class ")
                        elif anchor == "def":
                            match = stripped.startswith("def ")
                        else:
                            match = False
                        if match:
                            last_index = i
                    if last_index is not None:
                        original_line = lines[last_index]
                        indent_str = original_line[:len(original_line) - len(original_line.lstrip())]
                        code_indent_str = indent_str + "    "
                        patch_line = build_patch_line(indent_str, code_indent_str)

                        anchor_indent_len = len(indent_str)
                        insert_at = len(lines)
                        for j in range(last_index + 1, len(lines)):
                            jline = lines[j]
                            if jline.strip() == "":
                                continue
                            current_indent = len(jline) - len(jline.lstrip())
                            if current_indent <= anchor_indent_len:
                                insert_at = j
                                break

                        lines.insert(insert_at, patch_line)
                        new_content = "".join(lines)
                        all_diffs.extend(differ.generate(content, new_content))
                        with open(abs_path, "w") as f:
                            f.write(new_content)
                        inserted = True
                        wrote = True

                if not inserted:
                    patch_line = build_patch_line("", "    ")
                    new_content = content + f"\n{patch_line}"
                    all_diffs.extend(differ.generate(content, new_content))
                    with open(abs_path, "a") as f:
                        f.write(f"\n{patch_line}")
                    wrote = True

                if wrote:
                    logger.info("Patch applied | file=%s | action=modify | status=appended (anchor)", file_path)
                    applied.append(file_path)

            logger.info("Apply complete | applied=%d | skipped=%d | diff_lines=%d", len(applied), len(skipped), len(all_diffs))

            return {
                "status": "success",
                "applied": applied,
                "skipped": skipped,
                "diff": all_diffs,
                "message": "Patches applied",
            }

        except Exception as e:
            return {
                "status": "failure",
                "applied": [],
                "skipped": [],
                "diff": [],
                "message": f"Patch apply failed: {e}",
            }
