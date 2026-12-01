"""AST-based mapping from source line diffs to architectural blocks."""

import ast
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

import yaml

from otagate.diff.gitdiff import FileChange


@dataclass(frozen=True)
class BlockMappingResult:
    """Result of mapping a diff to architectural blocks."""

    blocks: set[str]
    unmapped: bool
    is_non_functional: bool
    changed_symbols: list[str]
    warning: str | None = None


class ControllerASTMapper:
    """Parses controller source and maps changed line ranges to blocks."""

    def __init__(self, blocks_yaml_path: Path | str):
        with open(blocks_yaml_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)

        self.blocks_config = cfg.get("blocks", {})
        self.non_safety_globs = cfg.get("non_safety_globs", [])

        # Build symbol to block lookup
        self.func_to_block: dict[str, str] = {}
        self.const_to_block: dict[str, str] = {}

        for block_name, block_info in self.blocks_config.items():
            for fn in block_info.get("functions", []):
                self.func_to_block[fn] = block_name
            for c in block_info.get("constants", []):
                self.const_to_block[c] = block_name

    def is_non_safety_file(self, rel_path: str) -> bool:
        """Check if path matches any non_safety_globs pattern."""
        norm_path = rel_path.replace("\\", "/")
        return any(fnmatch(norm_path, pattern) for pattern in self.non_safety_globs)

    @staticmethod
    def _extract_symbol_ranges(source: str) -> tuple[dict[str, tuple[int, int]], dict[str, int]]:
        """Parse source with AST to extract function line ranges and constant line numbers.

        Returns
        -------
        functions: dict[name, (start_line, end_line)] (1-based, inclusive)
        constants: dict[name, line_no] (1-based)
        """
        tree = ast.parse(source)
        functions: dict[str, tuple[int, int]] = {}
        constants: dict[str, int] = {}

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end_lineno = getattr(node, "end_lineno", node.lineno)
                functions[node.name] = (node.lineno, end_lineno)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        constants[target.id] = node.lineno
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                constants[node.target.id] = node.lineno

        return functions, constants

    @staticmethod
    def _ast_equivalent(src_a: str, src_b: str) -> bool:
        """Check if two source codes have identical AST (ignores comments and whitespace)."""
        try:
            tree_a = ast.parse(src_a)
            tree_b = ast.parse(src_b)
            return ast.dump(tree_a) == ast.dump(tree_b)
        except SyntaxError:
            return False

    def map_changes(
        self,
        changes: list[FileChange],
        old_sources: dict[str, str],
        new_sources: dict[str, str],
    ) -> BlockMappingResult:
        """Map a set of file changes to architectural blocks."""
        blocks: set[str] = set()
        changed_symbols: list[str] = []
        has_unmapped = False
        warning_msg: str | None = None
        has_safety_impact = False

        for change in changes:
            rel_path = change.path.replace("\\", "/")

            # Files outside firmware/ (src, tests, CI, web, docs, scripts, config) must
            # not alter firmware block mapping or risk score.
            if not rel_path.startswith("firmware/") and rel_path != "controller.py":
                continue

            # Check non-safety files inside firmware/ (e.g. firmware/hmi/**)
            if self.is_non_safety_file(rel_path):
                continue

            # Unknown files inside firmware/ outside non_safety_globs escalate to highest tier
            if rel_path not in ("firmware/aeb/controller.py", "controller.py"):
                has_unmapped = True
                has_safety_impact = True
                warning_msg = f"Change in unrecognised safety file: {rel_path}"
                continue

            has_safety_impact = True
            old_src = old_sources.get(change.path, "")
            new_src = new_sources.get(change.path, "")

            # Check if ASTs are identical (e.g. comment-only or whitespace edits)
            if old_src and new_src and self._ast_equivalent(old_src, new_src):
                # No semantic change
                continue

            # Parse old and new ASTs
            try:
                new_funcs, new_consts = (
                    self._extract_symbol_ranges(new_src) if new_src else ({}, {})
                )
            except SyntaxError as e:
                has_unmapped = True
                warning_msg = f"Syntax error in candidate {change.path}: {e}"
                continue

            try:
                old_funcs, old_consts = (
                    self._extract_symbol_ranges(old_src) if old_src else ({}, {})
                )
            except SyntaxError as e:
                has_unmapped = True
                warning_msg = f"Syntax error in baseline {change.path}: {e}"
                continue

            # Map new line ranges to blocks
            for start, count in change.new_line_ranges:
                if count == 0:
                    # pure deletion in new file, will be handled via old_ranges
                    continue
                end = start + count - 1
                matched = False

                # Check constants
                for c_name, c_line in new_consts.items():
                    if start <= c_line <= end:
                        matched = True
                        changed_symbols.append(c_name)
                        if c_name in self.const_to_block:
                            blocks.add(self.const_to_block[c_name])
                        else:
                            has_unmapped = True
                            warning_msg = f"Constant '{c_name}' not defined in blocks.yaml"

                # Check functions
                for fn_name, (fn_start, fn_end) in new_funcs.items():
                    # Intersect: max(start, fn_start) <= min(end, fn_end)
                    if max(start, fn_start) <= min(end, fn_end):
                        matched = True
                        changed_symbols.append(fn_name)
                        if fn_name in self.func_to_block:
                            blocks.add(self.func_to_block[fn_name])
                        else:
                            has_unmapped = True
                            warning_msg = f"Function '{fn_name}' not defined in blocks.yaml"

                if not matched:
                    # Line was modified in safety file but outside any known AST constant/function
                    has_unmapped = True
                    warning_msg = (
                        f"Line range {start}-{end} outside any mapped block in {change.path}"
                    )

            # Map old line ranges for deleted lines
            for start, count in change.old_line_ranges:
                if count == 0:
                    continue
                end = start + count - 1
                for c_name, c_line in old_consts.items():
                    if start <= c_line <= end:
                        if c_name in self.const_to_block:
                            blocks.add(self.const_to_block[c_name])
                        else:
                            has_unmapped = True
                for fn_name, (fn_start, fn_end) in old_funcs.items():
                    if max(start, fn_start) <= min(end, fn_end):
                        if fn_name in self.func_to_block:
                            blocks.add(self.func_to_block[fn_name])
                        else:
                            has_unmapped = True

        is_non_functional = (not has_safety_impact) or (len(blocks) == 0 and not has_unmapped)
        return BlockMappingResult(
            blocks=blocks,
            unmapped=has_unmapped,
            is_non_functional=is_non_functional,
            changed_symbols=sorted(set(changed_symbols)),
            warning=warning_msg,
        )
