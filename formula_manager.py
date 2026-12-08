"""
Safe Calculation Formula Engine & Version History Manager.

Allows business analysts (e.g. Jack's team) to customize the mathematical
equations used for meal price derivation, tax splits, and supply-shock
simulations directly from the UI — with:
  1. Safe AST math evaluation (no arbitrary Python execution).
  2. Automatic dry-run validation before saving.
  3. Full version history (`formulas/versions.json`) with one-click rollback
     to any previous version or factory defaults.
"""

import os
import ast
import math
import json
import operator
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from auth import get_base_dir


def _round_inc(value: float, increment: float = 0.01) -> float:
    if not increment or increment <= 0:
        return round(float(value), 2)
    return round(round(float(value) / float(increment)) * float(increment), 2)


# Factory default equations & metadata
FACTORY_FORMULAS: Dict[str, Dict[str, Any]] = {
    "derived_proportional": {
        "label": "Proportional Item Price Derivation",
        "description": "Derives each item's price proportionally to its à la carte share of the meal bundle.",
        "expression": "round_inc((alacarte_price / total_alacarte) * bundle_price, rounding_increment) if total_alacarte > 0 else 0.0",
        "variables": ["alacarte_price", "total_alacarte", "bundle_price", "qty", "tax_rate", "rounding_increment", "item_count"],
        "sample_context": {
            "alacarte_price": 5.89,
            "total_alacarte": 11.37,
            "bundle_price": 9.89,
            "qty": 1,
            "tax_rate": 0.0825,
            "rounding_increment": 0.01,
            "item_count": 3,
        },
    },
    "tax_net_inclusive": {
        "label": "Net Price (Tax-Inclusive Markets: UK, ES, DE)",
        "description": "Extracts net revenue per item when menu prices already include VAT / IVA / MwSt.",
        "expression": "round(derived_price / (1 + tax_rate), 2) if tax_rate > 0 else round(derived_price, 2)",
        "variables": ["derived_price", "tax_rate", "rounding_increment"],
        "sample_context": {
            "derived_price": 5.10,
            "tax_rate": 0.10,
            "rounding_increment": 0.05,
        },
    },
    "tax_gross_exclusive": {
        "label": "Gross Price (Tax-Exclusive Markets: US)",
        "description": "Calculates gross customer price when menu prices exclude sales tax.",
        "expression": "round(derived_price * (1 + tax_rate), 2)",
        "variables": ["derived_price", "tax_rate", "rounding_increment"],
        "sample_context": {
            "derived_price": 5.12,
            "tax_rate": 0.0825,
            "rounding_increment": 0.01,
        },
    },
    "supply_cost_shock_price": {
        "label": "Recommended Bundle Price (Supplier Cost Shock)",
        "description": "Calculates the recommended new bundle price to offset an ingredient cost increase.",
        "expression": "round_inc(bundle_price + (cost_delta * (1 + tax_rate) if is_tax_inclusive else cost_delta), rounding_increment)",
        "variables": ["bundle_price", "cost_delta", "tax_rate", "is_tax_inclusive", "rounding_increment", "net_price"],
        "sample_context": {
            "bundle_price": 9.85,
            "cost_delta": 0.20,
            "tax_rate": 0.10,
            "is_tax_inclusive": 1,
            "rounding_increment": 0.05,
            "net_price": 8.95,
        },
    },
    "supply_outage_rev_risk": {
        "label": "Weekly Net Revenue at Risk (Supply Outage)",
        "description": "Estimates weekly net revenue exposed when an ingredient stocks out (100% if critical, 12% friction if removable).",
        "expression": "round(weekly_units * net_price * (1.0 if is_critical else 0.12), 2)",
        "variables": ["weekly_units", "net_price", "is_critical", "ingredient_cost", "bundle_price"],
        "sample_context": {
            "weekly_units": 12500,
            "net_price": 8.95,
            "is_critical": 0,
            "ingredient_cost": 0.44,
            "bundle_price": 9.85,
        },
    },
}


# Safe AST Evaluator (strictly math & conditionals only)
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}
_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_SAFE_FUNCS = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "round_inc": _round_inc,
    "floor": math.floor,
    "ceil": math.ceil,
}


def safe_eval_formula(expression: str, context: Dict[str, Any]) -> float:
    """Safely evaluate a math formula expression using Python AST."""
    if not expression or not expression.strip():
        raise ValueError("Formula expression cannot be empty.")

    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Formula syntax error: {e.msg}")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float, bool)):
                return node.value
            raise ValueError(f"Unsupported literal: {node.value!r}")
        if isinstance(node, ast.Name):
            if node.id in context:
                return context[node.id]
            raise ValueError(f"Unknown variable '{node.id}'. Allowed: {', '.join(sorted(context.keys()))}")
        if isinstance(node, ast.BinOp):
            op_fn = _BIN_OPS.get(type(node.op))
            if not op_fn:
                raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("Division by zero in formula.")
            return op_fn(left, right)
        if isinstance(node, ast.UnaryOp):
            op_fn = _UNARY_OPS.get(type(node.op))
            if not op_fn:
                raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
            return op_fn(_eval(node.operand))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res = True
                for v in node.values:
                    res = res and bool(_eval(v))
                return res
            if isinstance(node.op, ast.Or):
                res = False
                for v in node.values:
                    res = res or bool(_eval(v))
                return res
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op, comp in zip(node.ops, node.comparators):
                op_fn = _CMP_OPS.get(type(op))
                if not op_fn:
                    raise ValueError(f"Unsupported comparison: {type(op).__name__}")
                right = _eval(comp)
                if not op_fn(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return _eval(node.body) if _eval(node.test) else _eval(node.orelse)
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCS:
                fname = getattr(node.func, "id", type(node.func).__name__)
                raise ValueError(f"Function '{fname}' is not allowed. Allowed: {', '.join(sorted(_SAFE_FUNCS.keys()))}")
            fn = _SAFE_FUNCS[node.func.id]
            args = [_eval(a) for a in node.args]
            return fn(*args)
        raise ValueError(f"Unsupported expression element: {type(node).__name__}")

    result = _eval(tree)
    val = float(result)
    if math.isnan(val) or math.isinf(val):
        raise ValueError("Formula produced NaN or Infinity.")
    return val


def _resolve_formulas_dir() -> str:
    candidates = [
        os.path.join(get_base_dir(), "formulas"),
        os.path.join(os.getcwd(), "formulas"),
    ]
    for p in candidates:
        if os.path.isdir(p):
            return p
    target = os.path.join(get_base_dir(), "formulas")
    os.makedirs(target, exist_ok=True)
    return target


class FormulaManager:
    """Manages editable formulas and full version history with 1-click rollback."""

    def __init__(self, formulas_dir: Optional[str] = None):
        self.formulas_dir = formulas_dir or _resolve_formulas_dir()
        os.makedirs(self.formulas_dir, exist_ok=True)
        self.store_path = os.path.join(self.formulas_dir, "versions.json")
        self._state: Dict[str, Any] = {}
        self.reload()

    def _default_expressions(self) -> Dict[str, str]:
        return {k: v["expression"] for k, v in FACTORY_FORMULAS.items()}

    def reload(self):
        if os.path.exists(self.store_path):
            try:
                with open(self.store_path, "r", encoding="utf-8") as f:
                    self._state = json.load(f)
                if "versions" in self._state and "active_version" in self._state:
                    return
            except Exception:
                pass

        # Initialize with v1 Factory Defaults
        self._state = {
            "active_version": "v1",
            "versions": [
                {
                    "version_id": "v1",
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "note": "Factory Default Equations",
                    "equations": self._default_expressions(),
                }
            ],
        }
        self._persist()

    def _persist(self):
        os.makedirs(self.formulas_dir, exist_ok=True)
        with open(self.store_path, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2, ensure_ascii=False)

    def get_active_version_id(self) -> str:
        return self._state.get("active_version", "v1")

    def get_active_equations(self) -> Dict[str, str]:
        active_id = self.get_active_version_id()
        for v in self._state.get("versions", []):
            if v.get("version_id") == active_id:
                merged = self._default_expressions()
                merged.update(v.get("equations", {}))
                return merged
        return self._default_expressions()

    def get_expression(self, formula_key: str) -> str:
        eqs = self.get_active_equations()
        if formula_key in eqs:
            return eqs[formula_key]
        return FACTORY_FORMULAS[formula_key]["expression"]

    def get_formula_metadata(self, formula_key: str) -> Dict[str, Any]:
        meta = dict(FACTORY_FORMULAS[formula_key])
        meta["key"] = formula_key
        meta["current_expression"] = self.get_expression(formula_key)
        return meta

    def list_formula_keys(self) -> List[str]:
        return list(FACTORY_FORMULAS.keys())

    def list_versions(self) -> List[Dict[str, Any]]:
        active_id = self.get_active_version_id()
        out = []
        for v in reversed(self._state.get("versions", [])):
            item = dict(v)
            item["is_active"] = (v.get("version_id") == active_id)
            out.append(item)
        return out

    def test_expression(self, formula_key: str, expression: str) -> Tuple[bool, str, Optional[float]]:
        """Validate & dry-run a formula expression against realistic sample inputs."""
        if formula_key not in FACTORY_FORMULAS:
            return False, f"Unknown formula key '{formula_key}'.", None
        ctx = FACTORY_FORMULAS[formula_key]["sample_context"]
        inputs_str = ", ".join(f"{k}={v}" for k, v in ctx.items())
        try:
            val = safe_eval_formula(expression, ctx)
            return True, f"Valid! Result = {val:.4f}   |   Test inputs: {inputs_str}", val
        except Exception as e:
            return False, f"{e}   |   Test inputs: {inputs_str}", None

    def save_new_version(self, updated_equations: Dict[str, str], note: str = "") -> Dict[str, Any]:
        """Validate all updated equations, save as a new numbered version, and activate it."""
        merged = self.get_active_equations()
        for k, expr in updated_equations.items():
            if k not in FACTORY_FORMULAS:
                continue
            ok, msg, _ = self.test_expression(k, expr)
            if not ok:
                raise ValueError(f"Validation failed for '{k}': {msg}")
            merged[k] = expr.strip()

        versions = self._state.setdefault("versions", [])
        next_num = len(versions) + 1
        existing_ids = {v.get("version_id") for v in versions}
        while f"v{next_num}" in existing_ids:
            next_num += 1
        vid = f"v{next_num}"

        entry = {
            "version_id": vid,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "note": (note or "Updated calculation formula").strip(),
            "equations": merged,
        }
        versions.append(entry)
        self._state["active_version"] = vid
        self._persist()
        return entry

    def restore_version(self, version_id: str) -> Dict[str, Any]:
        """Switch active equations back to any previously saved version."""
        for v in self._state.get("versions", []):
            if v.get("version_id") == version_id:
                self._state["active_version"] = version_id
                self._persist()
                return v
        raise ValueError(f"Version '{version_id}' not found.")

    def reset_to_factory_defaults(self) -> Dict[str, Any]:
        """Restore factory defaults as a new version (preserving history)."""
        return self.save_new_version(self._default_expressions(), note="Reset to Factory Default Equations")

    def evaluate(self, formula_key: str, context: Dict[str, Any]) -> float:
        """Evaluate the active version of a formula, safely falling back to factory default on runtime edge cases."""
        expr = self.get_expression(formula_key)
        try:
            return safe_eval_formula(expr, context)
        except Exception:
            fallback_expr = FACTORY_FORMULAS[formula_key]["expression"]
            return safe_eval_formula(fallback_expr, context)
