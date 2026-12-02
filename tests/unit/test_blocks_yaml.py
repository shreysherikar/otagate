"""Unit tests enforcing that all controller functions and constants belong to blocks.yaml."""

import ast
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONTROLLER_PATH = REPO_ROOT / "firmware" / "aeb" / "controller.py"
BLOCKS_CONFIG_PATH = REPO_ROOT / "config" / "blocks.yaml"


def test_blocks_config_exists():
    assert BLOCKS_CONFIG_PATH.exists(), f"Missing configuration file: {BLOCKS_CONFIG_PATH}"
    assert CONTROLLER_PATH.exists(), f"Missing controller file: {CONTROLLER_PATH}"


def test_all_controller_definitions_mapped_to_blocks():
    with open(BLOCKS_CONFIG_PATH, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    blocks = config.get("blocks", {})
    assert len(blocks) > 0, "No blocks defined in blocks.yaml"

    # Gather all constants and functions declared in blocks.yaml
    yaml_constants = set()
    yaml_functions = set()
    constant_to_block = {}
    function_to_block = {}

    for block_name, block_def in blocks.items():
        for const in block_def.get("constants", []):
            assert const not in constant_to_block, f"Constant {const} assigned to multiple blocks"
            constant_to_block[const] = block_name
            yaml_constants.add(const)
        for func in block_def.get("functions", []):
            assert func not in function_to_block, f"Function {func} assigned to multiple blocks"
            function_to_block[func] = block_name
            yaml_functions.add(func)

    # Parse controller.py AST
    with open(CONTROLLER_PATH, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=str(CONTROLLER_PATH))

    ast_constants = set()
    ast_functions = set()

    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    ast_constants.add(target.id)
        elif isinstance(node, ast.FunctionDef):
            ast_functions.add(node.name)

    # Assert exact 1:1 match (non-empty)
    assert len(ast_constants) > 0 and len(ast_functions) > 0
    missing_constants = ast_constants - yaml_constants
    extra_constants = yaml_constants - ast_constants
    assert not missing_constants, (
        f"Constants in controller.py not mapped in blocks.yaml: {missing_constants}"
    )
    assert not extra_constants, (
        f"Constants in blocks.yaml not found in controller.py: {extra_constants}"
    )

    missing_functions = ast_functions - yaml_functions
    extra_functions = yaml_functions - ast_functions
    assert not missing_functions, (
        f"Functions in controller.py not mapped in blocks.yaml: {missing_functions}"
    )
    assert not extra_functions, (
        f"Functions in blocks.yaml not found in controller.py: {extra_functions}"
    )
