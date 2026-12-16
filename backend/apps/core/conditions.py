"""
Safe evaluator for rule applicability conditions (BUILD_SPEC Section 8.1).

Rule conditions such as ``handles_children`` or
``role in ['processor', 'both']`` are data loaded from the rulebook YAML.
They are parsed with :mod:`ast` and walked node by node against an
allow-list. Nothing is ever passed to ``eval()``, ``exec()`` or ``compile()``
for execution.

Allowed:
  * names from ``ALLOWED_NAMES`` (tenant scoping flags)
  * literals: strings, numbers, True / False / None, lists and tuples of literals
  * ``and``, ``or``, ``not``
  * comparisons ``==``, ``!=``, ``in``, ``not in`` (chained comparisons too)

Anything else raises :class:`ConditionError` when the condition is
validated, so a bad rule is rejected when it is saved or loaded.
"""
from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import Any

ALLOWED_NAMES: frozenset[str] = frozenset({
    'role',
    'significant_flag',
    'handles_children',
    'handles_sensitive',
    'handles_critical',
    'sends_data_abroad',
    'uses_automated_decisions',
    'processes_biometric_data',
    'hosting_region',
    'in_scope',
})

MAX_LENGTH = 500


class ConditionError(ValueError):
    """The condition is not valid in the safe expression language."""


def _parse(expr: str) -> ast.Expression:
    if not isinstance(expr, str):
        raise ConditionError('Condition must be a string.')
    if len(expr) > MAX_LENGTH:
        raise ConditionError(f'Condition is longer than {MAX_LENGTH} characters.')
    try:
        tree = ast.parse(expr.strip(), mode='eval')
    except SyntaxError as exc:
        raise ConditionError(f'Condition is not valid syntax: {exc.msg}') from exc
    _check(tree.body)
    return tree


def _check(node: ast.AST) -> None:
    """Reject any node outside the allow-list."""
    if isinstance(node, ast.BoolOp):
        if not isinstance(node.op, (ast.And, ast.Or)):
            raise ConditionError('Only "and" / "or" are allowed.')
        for value in node.values:
            _check(value)
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, ast.Not):
            raise ConditionError('Only the "not" operator is allowed.')
        _check(node.operand)
    elif isinstance(node, ast.Compare):
        for op in node.ops:
            if not isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                raise ConditionError('Only ==, !=, "in" and "not in" comparisons are allowed.')
        _check(node.left)
        for comparator in node.comparators:
            _check(comparator)
    elif isinstance(node, ast.Name):
        if node.id not in ALLOWED_NAMES:
            raise ConditionError(f'Unknown name "{node.id}".')
    elif isinstance(node, ast.Constant):
        if not isinstance(node.value, (str, int, float, bool, type(None))):
            raise ConditionError('Only string, number, boolean and None literals are allowed.')
    elif isinstance(node, (ast.List, ast.Tuple)):
        for element in node.elts:
            if not isinstance(element, ast.Constant):
                raise ConditionError('Lists may only contain literals.')
            _check(element)
    else:
        raise ConditionError(f'"{type(node).__name__}" is not allowed in a condition.')


def _evaluate(node: ast.AST, context: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(_evaluate(value, context) for value in node.values)
        return any(_evaluate(value, context) for value in node.values)
    if isinstance(node, ast.UnaryOp):
        return not _evaluate(node.operand, context)
    if isinstance(node, ast.Compare):
        left = _evaluate(node.left, context)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _evaluate(comparator, context)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.In):
                ok = left in right
            else:
                ok = left not in right
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, ast.Name):
        if node.id not in context:
            raise ConditionError(f'No value for "{node.id}".')
        return context[node.id]
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_evaluate(element, context) for element in node.elts]
    raise ConditionError(f'"{type(node).__name__}" is not allowed in a condition.')  # pragma: no cover


def validate_condition(expr: str) -> None:
    """Raise ConditionError if ``expr`` is not a valid condition. Blank is valid."""
    if expr is None or not str(expr).strip():
        return
    _parse(expr)


def evaluate_condition(expr: str, context: Mapping[str, Any]) -> bool:
    """Evaluate ``expr`` against ``context``. A blank condition is always true."""
    if expr is None or not str(expr).strip():
        return True
    tree = _parse(expr)
    return bool(_evaluate(tree.body, context))


def scoping_context(tenant) -> dict[str, Any]:
    """The variables a condition may use, read from a Tenant."""
    return {name: getattr(tenant, name, None) for name in ALLOWED_NAMES}
