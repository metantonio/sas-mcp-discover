"""
Meal Package Decomposition & Price Derivation Engine.

Solves Jack's core workflow:
  1. Take any meal package / combo (by ID, name, free-text description, or Excel row).
  2. Determine its constituent menu items (main entrée, side, beverage, sauces/extras)
     including size upgrades (Regular / Medium / Large).
  3. Derive exact, auditable item prices according to the active market's rules
     (proportional, fixed_side_drink, discount_cap), tax policy (inclusive vs exclusive),
     rounding increment, and exact bundle reconciliation (0.00 variance).
"""

import re
from typing import Dict, List, Any, Optional, Tuple
from market_skills import MarketRulesManager
from formula_manager import FormulaManager


# Market price multiplier for built-in demo catalog when no external market price is supplied
MARKET_CATALOG_SCALE = {
    "US": 1.00,
    "UK": 0.78,
    "ES": 0.92,
    "DE": 0.96,
}

# Level-2 Ingredient Unit Costs (USD baseline per standard serving unit; scaled per market)
INGREDIENT_COSTS_BASE: Dict[str, Dict[str, Any]] = {
    "tomato": {"name": "Fresh Roma Tomato Slices", "unit_cost": 0.24, "category": "Produce", "aliases": ["tomate", "tomates", "tomatoes"]},
    "lettuce": {"name": "Shredded / Leaf Lettuce", "unit_cost": 0.16, "category": "Produce", "aliases": ["lechuga"]},
    "beef_patty": {"name": "100% Beef Patty", "unit_cost": 0.92, "category": "Protein", "aliases": ["beef", "carne", "vacuno", "patty"]},
    "chicken_fillet": {"name": "Crispy Chicken Breast Fillet", "unit_cost": 1.15, "category": "Protein", "aliases": ["chicken", "pollo"]},
    "chicken_nuggets": {"name": "Chicken McNuggets Portion", "unit_cost": 0.14, "category": "Protein", "aliases": ["nuggets"]},
    "fish_fillet": {"name": "Wild-Caught Pollock Fillet", "unit_cost": 1.05, "category": "Protein", "aliases": ["fish", "pescado"]},
    "cheese": {"name": "Pasteurized American Cheese Slice", "unit_cost": 0.22, "category": "Dairy", "aliases": ["queso"]},
    "bacon": {"name": "Applewood Smoked Bacon", "unit_cost": 0.55, "category": "Protein", "aliases": ["beicon"]},
    "egg": {"name": "Fresh Grade A Egg", "unit_cost": 0.34, "category": "Dairy/Eggs", "aliases": ["eggs", "huevo", "huevos"]},
    "bun": {"name": "Sesame / Potato Bun or Biscuit", "unit_cost": 0.28, "category": "Bakery", "aliases": ["pan", "bread", "biscuit"]},
    "potatoes": {"name": "Russet Potatoes (Fries / Hash Browns)", "unit_cost": 0.38, "category": "Produce", "aliases": ["potato", "patata", "patatas", "fries"]},
    "soda_syrup": {"name": "Fountain Beverage Syrup & CO2", "unit_cost": 0.15, "category": "Beverage", "aliases": ["soda", "refresco", "cola"]},
    "coffee_beans": {"name": "Arabica Roast Coffee Beans", "unit_cost": 0.26, "category": "Beverage", "aliases": ["coffee", "cafe", "café"]},
    "sauce_base": {"name": "Signature Sauce / Dipping Cup", "unit_cost": 0.12, "category": "Condiments", "aliases": ["sauce", "salsa"]},
    "milk": {"name": "1% Low Fat Milk", "unit_cost": 0.45, "category": "Dairy", "aliases": ["leche"]},
    "apples": {"name": "Sliced Apples Pack", "unit_cost": 0.35, "category": "Produce", "aliases": ["manzana", "apple"]},
}

# Level-2 Bill of Materials (SKU -> constituent raw ingredients & criticality)
SKU_INGREDIENT_BOM: Dict[str, List[Dict[str, Any]]] = {
    "SKU-BMAC": [
        {"ingredient": "beef_patty", "units": 2, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 1, "critical": False, "removable": True},
        {"ingredient": "lettuce", "units": 1, "critical": False, "removable": True},
        {"ingredient": "sauce_base", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-DQPC": [
        {"ingredient": "beef_patty", "units": 2, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 2, "critical": False, "removable": True},
    ],
    "SKU-QPC": [
        {"ingredient": "beef_patty", "units": 1, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 2, "critical": False, "removable": True},
    ],
    "SKU-QPCD": [
        {"ingredient": "beef_patty", "units": 1, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 2, "critical": False, "removable": True},
        {"ingredient": "tomato", "units": 2, "critical": False, "removable": True, "mitigation": "Serve without tomato or downgrade to standard Quarter Pounder with Cheese (SKU-QPC)"},
        {"ingredient": "lettuce", "units": 1, "critical": False, "removable": True, "mitigation": "Serve without lettuce or downgrade to SKU-QPC"},
    ],
    "SKU-DCHB": [
        {"ingredient": "beef_patty", "units": 2, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 2, "critical": False, "removable": True},
    ],
    "SKU-NUG10": [
        {"ingredient": "chicken_nuggets", "units": 10, "critical": True, "removable": False},
    ],
    "SKU-NUG4": [
        {"ingredient": "chicken_nuggets", "units": 4, "critical": True, "removable": False},
    ],
    "SKU-MCRISP": [
        {"ingredient": "chicken_fillet", "units": 1, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "tomato", "units": 2, "critical": False, "removable": True, "mitigation": "Serve as Standard McCrispy (remove tomato & lettuce) with price adjustment"},
        {"ingredient": "lettuce", "units": 1, "critical": False, "removable": True, "mitigation": "Serve as Standard McCrispy without shredded lettuce"},
        {"ingredient": "sauce_base", "units": 1, "critical": False, "removable": True},
    ],
    "SKU-SPCH": [
        {"ingredient": "chicken_fillet", "units": 1, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "tomato", "units": 1, "critical": False, "removable": True, "mitigation": "Serve without tomato garnish"},
        {"ingredient": "sauce_base", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-FOF": [
        {"ingredient": "fish_fillet", "units": 1, "critical": True, "removable": False},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 0.5, "critical": False, "removable": True},
        {"ingredient": "sauce_base", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-BECB": [
        {"ingredient": "bacon", "units": 1, "critical": True, "removable": False},
        {"ingredient": "egg", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 1, "critical": False, "removable": True},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-SMCE": [
        {"ingredient": "beef_patty", "units": 1, "critical": True, "removable": False},
        {"ingredient": "egg", "units": 1, "critical": True, "removable": False},
        {"ingredient": "cheese", "units": 1, "critical": False, "removable": True},
        {"ingredient": "bun", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-HTCK": [
        {"ingredient": "bun", "units": 2, "critical": True, "removable": False},
        {"ingredient": "beef_patty", "units": 1, "critical": True, "removable": False},
    ],
    "SKU-FRY-S": [{"ingredient": "potatoes", "units": 1.0, "critical": True, "removable": False, "mitigation": "Substitute side with Apple Slices (SKU-APPL)"}],
    "SKU-FRY-M": [{"ingredient": "potatoes", "units": 1.5, "critical": True, "removable": False, "mitigation": "Substitute side with Apple Slices (SKU-APPL)"}],
    "SKU-FRY-L": [{"ingredient": "potatoes", "units": 2.0, "critical": True, "removable": False, "mitigation": "Substitute side with Apple Slices (SKU-APPL)"}],
    "SKU-HASH": [{"ingredient": "potatoes", "units": 1.0, "critical": True, "removable": False, "mitigation": "Offer breakfast without Hash Browns and credit side price"}],
    "SKU-APPL": [{"ingredient": "apples", "units": 1.0, "critical": True, "removable": False}],
    "SKU-DRK-S": [{"ingredient": "soda_syrup", "units": 1.0, "critical": True, "removable": False}],
    "SKU-DRK-M": [{"ingredient": "soda_syrup", "units": 1.3, "critical": True, "removable": False}],
    "SKU-DRK-L": [{"ingredient": "soda_syrup", "units": 1.6, "critical": True, "removable": False}],
    "SKU-COF-M": [{"ingredient": "coffee_beans", "units": 1.0, "critical": True, "removable": False}],
    "SKU-COF-L": [{"ingredient": "coffee_beans", "units": 1.4, "critical": True, "removable": False}],
    "SKU-MILK": [{"ingredient": "milk", "units": 1.0, "critical": True, "removable": False}],
    "SKU-SAUCE": [{"ingredient": "sauce_base", "units": 2.0, "critical": False, "removable": True}],
}

# Built-in à la carte item catalog (USD baseline; scaled per market unless overridden by Viya/BigQuery)
MENU_ITEMS_CATALOG: Dict[str, Dict[str, Any]] = {
    # Mains
    "SKU-BMAC": {"sku": "SKU-BMAC", "name": "Big Mac", "role": "main", "category": "Burgers", "base_price": 5.89},
    "SKU-DQPC": {"sku": "SKU-DQPC", "name": "Double Quarter Pounder with Cheese", "role": "main", "category": "Burgers", "base_price": 7.49},
    "SKU-QPC": {"sku": "SKU-QPC", "name": "Quarter Pounder with Cheese", "role": "main", "category": "Burgers", "base_price": 5.99},
    "SKU-QPCD": {"sku": "SKU-QPCD", "name": "Quarter Pounder with Cheese Deluxe", "role": "main", "category": "Burgers", "base_price": 6.69},
    "SKU-DCHB": {"sku": "SKU-DCHB", "name": "Double Cheeseburger", "role": "main", "category": "Burgers", "base_price": 3.49},
    "SKU-NUG10": {"sku": "SKU-NUG10", "name": "10 pc Chicken McNuggets", "role": "main", "category": "Chicken", "base_price": 5.99},
    "SKU-NUG4": {"sku": "SKU-NUG4", "name": "4 pc Chicken McNuggets", "role": "main", "category": "Chicken", "base_price": 2.99},
    "SKU-MCRISP": {"sku": "SKU-MCRISP", "name": "McCrispy Deluxe Sandwich", "role": "main", "category": "Chicken", "base_price": 6.19},
    "SKU-SPCH": {"sku": "SKU-SPCH", "name": "Spicy Crispy Chicken Sandwich", "role": "main", "category": "Chicken", "base_price": 5.89},
    "SKU-FOF": {"sku": "SKU-FOF", "name": "Filet-O-Fish", "role": "main", "category": "Fish", "base_price": 5.19},
    "SKU-BECB": {"sku": "SKU-BECB", "name": "Bacon, Egg & Cheese Biscuit", "role": "main", "category": "Breakfast", "base_price": 4.59},
    "SKU-SMCE": {"sku": "SKU-SMCE", "name": "Sausage McMuffin with Egg", "role": "main", "category": "Breakfast", "base_price": 4.49},
    "SKU-HTCK": {"sku": "SKU-HTCK", "name": "Hotcakes and Sausage", "role": "main", "category": "Breakfast", "base_price": 5.29},
    # Sides
    "SKU-FRY-S": {"sku": "SKU-FRY-S", "name": "Small French Fries", "role": "side", "category": "Sides", "base_price": 2.29},
    "SKU-FRY-M": {"sku": "SKU-FRY-M", "name": "Medium French Fries", "role": "side", "category": "Sides", "base_price": 3.29},
    "SKU-FRY-L": {"sku": "SKU-FRY-L", "name": "Large French Fries", "role": "side", "category": "Sides", "base_price": 3.89},
    "SKU-HASH": {"sku": "SKU-HASH", "name": "Hash Browns", "role": "side", "category": "Breakfast", "base_price": 2.19},
    "SKU-APPL": {"sku": "SKU-APPL", "name": "Apple Slices", "role": "side", "category": "Sides", "base_price": 1.29},
    # Beverages
    "SKU-DRK-S": {"sku": "SKU-DRK-S", "name": "Small Soft Drink", "role": "beverage", "category": "Beverages", "base_price": 1.69},
    "SKU-DRK-M": {"sku": "SKU-DRK-M", "name": "Medium Soft Drink", "role": "beverage", "category": "Beverages", "base_price": 2.19},
    "SKU-DRK-L": {"sku": "SKU-DRK-L", "name": "Large Soft Drink", "role": "beverage", "category": "Beverages", "base_price": 2.69},
    "SKU-COF-M": {"sku": "SKU-COF-M", "name": "Medium Premium Roast Coffee", "role": "beverage", "category": "Beverages", "base_price": 2.29},
    "SKU-COF-L": {"sku": "SKU-COF-L", "name": "Large Premium Roast Coffee", "role": "beverage", "category": "Beverages", "base_price": 2.79},
    "SKU-MILK": {"sku": "SKU-MILK", "name": "1% Low Fat Milk Jug", "role": "beverage", "category": "Beverages", "base_price": 1.59},
    # Sauces / Extras
    "SKU-SAUCE": {"sku": "SKU-SAUCE", "name": "Dipping Sauce (2x)", "role": "sauce", "category": "Condiments", "base_price": 0.50},
}

# Built-in Meal Package Recipes (Bill of Materials)
MEAL_PACKAGES_CATALOG: List[Dict[str, Any]] = [
    {
        "meal_id": "MEAL-001",
        "meal_name": "Big Mac Meal",
        "aliases": ["big mac combo", "big mac extra value meal", "big mac meal with large french fries"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 9.89,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-BMAC", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-002",
        "meal_name": "Double Quarter Pounder with Cheese Meal",
        "aliases": ["double quarter pounder meal", "dqpc meal", "double quarter pounder combo"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 11.49,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-DQPC", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-003",
        "meal_name": "Quarter Pounder with Cheese Deluxe Meal",
        "aliases": ["qpc deluxe meal", "quarter pounder deluxe combo"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 10.69,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-QPCD", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-004",
        "meal_name": "10 pc Chicken McNuggets Meal",
        "aliases": ["10 pc mcnuggets meal", "10pc nuggets combo", "chicken mcnuggets 10 pc meal"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 10.19,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-NUG10", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
            {"sku": "SKU-SAUCE", "qty": 1},
        ],
    },
    {
        "meal_id": "MEAL-005",
        "meal_name": "McCrispy Deluxe Sandwich Meal",
        "aliases": ["mccrispy deluxe meal", "crispy chicken sandwich meal", "spicy crispy chicken sandwich meal"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 10.29,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-MCRISP", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-006",
        "meal_name": "Filet-O-Fish Meal",
        "aliases": ["filet o fish combo", "fish meal"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 9.29,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-FOF", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-007",
        "meal_name": "Bacon, Egg & Cheese Biscuit Meal",
        "aliases": ["bec biscuit meal", "bacon egg cheese biscuit combo"],
        "daypart": "Breakfast",
        "base_bundle_price": 7.49,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-BECB", "qty": 1},
            {"sku": "SKU-HASH", "qty": 1},
            {"sku": "SKU-COF-M", "qty": 1, "size_map": {"Regular": "SKU-COF-M", "Medium": "SKU-COF-M", "Large": "SKU-COF-L"}},
        ],
    },
    {
        "meal_id": "MEAL-008",
        "meal_name": "Sausage McMuffin with Egg Meal",
        "aliases": ["sausage mcmuffin egg meal", "sausage mcmuffin combo"],
        "daypart": "Breakfast",
        "base_bundle_price": 7.29,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-SMCE", "qty": 1},
            {"sku": "SKU-HASH", "qty": 1},
            {"sku": "SKU-COF-M", "qty": 1, "size_map": {"Regular": "SKU-COF-M", "Medium": "SKU-COF-M", "Large": "SKU-COF-L"}},
        ],
    },
    {
        "meal_id": "MEAL-009",
        "meal_name": "Double Cheeseburger Meal",
        "aliases": ["2 cheeseburger meal", "double cheeseburger combo", "mcdouble combo"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 7.89,
        "default_size": "Medium",
        "components": [
            {"sku": "SKU-DCHB", "qty": 1},
            {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
            {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
        ],
    },
    {
        "meal_id": "MEAL-010",
        "meal_name": "4 pc Chicken McNuggets Happy Meal",
        "aliases": ["happy meal 4 pc", "happy meal mcnuggets"],
        "daypart": "Lunch/Dinner",
        "base_bundle_price": 5.49,
        "default_size": "Regular",
        "components": [
            {"sku": "SKU-NUG4", "qty": 1},
            {"sku": "SKU-FRY-S", "qty": 1},
            {"sku": "SKU-APPL", "qty": 1},
            {"sku": "SKU-MILK", "qty": 1},
        ],
    },
]


def _round_to_increment(value: float, increment: float) -> float:
    if not increment or increment <= 0:
        return round(value, 2)
    return round(round(value / increment) * increment, 2)


def _normalize_size(size: Optional[str], meal_text: str = "") -> str:
    s = (size or "").strip().lower()
    if s in ("large", "lg", "l", "grande"):
        return "Large"
    if s in ("regular", "reg", "small", "sm"):
        return "Regular"
    if s in ("medium", "med", "m", "mediano"):
        return "Medium"
    # Infer from meal name text if not explicitly specified
    low = (meal_text or "").lower()
    if "large" in low or "grande" in low:
        return "Large"
    if "small" in low or "happy meal" in low:
        return "Regular"
    return "Medium"


class MealPricingEngine:
    """Decomposes meal packages into items and derives market-compliant prices."""

    def __init__(self, market_mgr: Optional[MarketRulesManager] = None, formula_mgr: Optional[FormulaManager] = None):
        self.market_mgr = market_mgr or MarketRulesManager()
        self.formula_mgr = formula_mgr or FormulaManager()

    def list_meal_packages(self, market_code: str = "US") -> List[Dict[str, Any]]:
        """Return available meal packages with market-scaled reference bundle prices."""
        market = self.market_mgr.get_market(market_code)
        code = market["market_code"]
        scale = MARKET_CATALOG_SCALE.get(code, 1.0)
        inc = float(market.get("rounding_increment", 0.01))

        out = []
        for m in MEAL_PACKAGES_CATALOG:
            out.append({
                "meal_id": m["meal_id"],
                "meal_name": m["meal_name"],
                "daypart": m["daypart"],
                "default_size": m["default_size"],
                "market_code": code,
                "currency": market["currency"],
                "currency_symbol": market["currency_symbol"],
                "reference_bundle_price": _round_to_increment(m["base_bundle_price"] * scale, inc),
                "component_count": len(m["components"]),
            })
        return out

    def _resolve_meal_recipe(self, meal_identifier: str) -> Tuple[Dict[str, Any], str]:
        """Match meal_id, meal_name, alias, or fuzzy tokens; returns (recipe, match_confidence)."""
        query = (meal_identifier or "").strip()
        q_low = query.lower()

        # 1. Exact ID or name match
        for m in MEAL_PACKAGES_CATALOG:
            if m["meal_id"].lower() == q_low or m["meal_name"].lower() == q_low:
                return m, "EXACT"
            for alias in m.get("aliases", []):
                if alias.lower() == q_low:
                    return m, "EXACT_ALIAS"

        # 2. Substring / token overlap match
        q_tokens = set(re.findall(r"[a-z0-9]+", q_low)) - {"meal", "combo", "package", "with", "the", "and", "large", "medium", "regular", "small"}
        best_score = 0
        best_meal = None
        for m in MEAL_PACKAGES_CATALOG:
            m_tokens = set(re.findall(r"[a-z0-9]+", m["meal_name"].lower()))
            for a in m.get("aliases", []):
                m_tokens |= set(re.findall(r"[a-z0-9]+", a.lower()))
            overlap = len(q_tokens & m_tokens)
            if overlap > best_score:
                best_score = overlap
                best_meal = m

        if best_meal and best_score >= 2:
            return best_meal, "FUZZY_MATCH"

        # 3. Dynamic synthesis for unknown meal names (keeps analyst workflow unblocked)
        is_breakfast = any(w in q_low for w in ("egg", "biscuit", "mcmuffin", "hotcake", "breakfast", "sausage", "burrito"))
        clean_main = re.sub(r"\b(meal|combo|package|large|medium|regular|small)\b", "", query, flags=re.IGNORECASE).strip() or query or "Custom Entrée"
        if is_breakfast:
            synth = {
                "meal_id": "MEAL-CUSTOM",
                "meal_name": query or "Custom Breakfast Meal",
                "daypart": "Breakfast",
                "base_bundle_price": 7.99,
                "default_size": "Medium",
                "components": [
                    {"custom_item": {"sku": "SKU-CUSTOM-MAIN", "name": clean_main, "role": "main", "category": "Breakfast", "base_price": 4.99}, "qty": 1},
                    {"sku": "SKU-HASH", "qty": 1},
                    {"sku": "SKU-COF-M", "qty": 1, "size_map": {"Regular": "SKU-COF-M", "Medium": "SKU-COF-M", "Large": "SKU-COF-L"}},
                ],
            }
        else:
            synth = {
                "meal_id": "MEAL-CUSTOM",
                "meal_name": query or "Custom Value Meal",
                "daypart": "Lunch/Dinner",
                "base_bundle_price": 9.99,
                "default_size": "Medium",
                "components": [
                    {"custom_item": {"sku": "SKU-CUSTOM-MAIN", "name": clean_main, "role": "main", "category": "Entrée", "base_price": 5.99}, "qty": 1},
                    {"sku": "SKU-FRY-M", "qty": 1, "size_map": {"Regular": "SKU-FRY-M", "Medium": "SKU-FRY-M", "Large": "SKU-FRY-L"}},
                    {"sku": "SKU-DRK-M", "qty": 1, "size_map": {"Regular": "SKU-DRK-M", "Medium": "SKU-DRK-M", "Large": "SKU-DRK-L"}},
                ],
            }
        return synth, "INFERRED_TEMPLATE"

    def _compute_tax_split(self, price: float, tax_rate: float, tax_mode: str, rounding_increment: float = 0.01) -> Tuple[float, float, float]:
        """Return (gross_price, net_price, tax_amount) using active versioned formulas."""
        ctx = {
            "derived_price": float(price),
            "tax_rate": float(tax_rate),
            "rounding_increment": float(rounding_increment),
        }
        if tax_mode == "inclusive":
            gross = round(price, 2)
            net = round(self.formula_mgr.evaluate("tax_net_inclusive", ctx), 2)
            tax = round(gross - net, 2)
            return gross, net, tax
        else:
            net = round(price, 2)
            gross = round(self.formula_mgr.evaluate("tax_gross_exclusive", ctx), 2)
            tax = round(gross - net, 2)
            return gross, net, tax

    def decompose_meal(
        self,
        meal_name: str,
        market_code: str = "US",
        bundle_price: Optional[float] = None,
        size: Optional[str] = None,
        allocation_method: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Decompose a meal package into constituent items and derive their exact prices
        using the active market's rules.
        """
        market = self.market_mgr.get_market(market_code)
        code = market["market_code"]
        scale = MARKET_CATALOG_SCALE.get(code, 1.0)
        inc = float(market.get("rounding_increment", 0.01))
        tax_rate = float(market.get("tax_rate", 0.0))
        tax_mode = str(market.get("tax_mode", "exclusive")).lower()
        method = (allocation_method or market.get("default_allocation_method") or "proportional").strip().lower()
        residual_role = str(market.get("residual_target_role", "main")).lower()

        recipe, match_confidence = self._resolve_meal_recipe(meal_name)
        resolved_size = _normalize_size(size, meal_name)
        size_upcharge = float(market.get("size_upcharges", {}).get(resolved_size, 0.0))

        # Determine target bundle price (in market currency, matching tax_mode)
        if bundle_price is not None and float(bundle_price) > 0:
            target_bundle = round(float(bundle_price), 2)
            price_source = "user_override"
        else:
            base_scaled = recipe["base_bundle_price"] * scale + size_upcharge
            target_bundle = _round_to_increment(base_scaled, inc)
            price_source = f"market_catalog_{code}"

        # Resolve component items
        resolved_items: List[Dict[str, Any]] = []
        for comp in recipe["components"]:
            qty = int(comp.get("qty", 1))
            if "custom_item" in comp:
                item_meta = dict(comp["custom_item"])
            else:
                size_map = comp.get("size_map") or {}
                sku = size_map.get(resolved_size, comp["sku"])
                item_meta = dict(MENU_ITEMS_CATALOG[sku])

            alacarte_unit = _round_to_increment(item_meta["base_price"] * scale, 0.01)
            alacarte_ext = round(alacarte_unit * qty, 2)
            resolved_items.append({
                "sku": item_meta["sku"],
                "item_name": item_meta["name"],
                "role": item_meta["role"],
                "category": item_meta["category"],
                "qty": qty,
                "alacarte_unit_price": alacarte_unit,
                "alacarte_price": alacarte_ext,
            })

        total_alacarte = round(sum(i["alacarte_price"] for i in resolved_items), 2)
        raw_derived: List[float] = []

        # Apply Market Price Derivation Method
        if method == "fixed_side_drink":
            fixed_map = market.get("fixed_bundle_prices", {})
            non_main_sum = 0.0
            for item in resolved_items:
                role = item["role"]
                if role != residual_role and role in fixed_map:
                    fixed_val = min(float(fixed_map[role]) * item["qty"], item["alacarte_price"])
                    fixed_val = _round_to_increment(fixed_val, inc)
                    raw_derived.append(fixed_val)
                    non_main_sum += fixed_val
                elif role == residual_role:
                    raw_derived.append(0.0)  # placeholder for residual
                else:
                    # Other roles get proportional share if not in fixed_map
                    share = (item["alacarte_price"] / total_alacarte) * target_bundle if total_alacarte > 0 else 0.0
                    val = _round_to_increment(share, inc)
                    raw_derived.append(val)
                    non_main_sum += val

            # Assign residual to target role (main)
            residual_val = round(target_bundle - non_main_sum, 2)
            if residual_val < 0.01:
                # Safety fallback to proportional if bundle price is smaller than fixed sides
                method = "proportional (fallback_from_fixed)"
                raw_derived = [
                    _round_to_increment((i["alacarte_price"] / total_alacarte) * target_bundle, inc)
                    if total_alacarte > 0 else 0.0
                    for i in resolved_items
                ]
            else:
                target_idxs = [idx for idx, it in enumerate(resolved_items) if it["role"] == residual_role]
                if target_idxs:
                    raw_derived[target_idxs[0]] = residual_val
                else:
                    raw_derived[0] = round(raw_derived[0] + residual_val, 2)

        elif method == "discount_cap":
            caps = market.get("discount_caps", {})
            total_discount = max(0.0, round(total_alacarte - target_bundle, 2))
            if total_discount <= 0 or total_alacarte <= 0:
                raw_derived = [
                    _round_to_increment((i["alacarte_price"] / total_alacarte) * target_bundle, inc)
                    if total_alacarte > 0 else 0.0
                    for i in resolved_items
                ]
            else:
                # First pass: proportional discount, capped per role
                discounts = []
                overflow = 0.0
                for item in resolved_items:
                    prop_disc = total_discount * (item["alacarte_price"] / total_alacarte)
                    cap_pct = float(caps.get(item["role"], 0.35))
                    max_disc = item["alacarte_price"] * cap_pct
                    if prop_disc > max_disc:
                        discounts.append(max_disc)
                        overflow += (prop_disc - max_disc)
                    else:
                        discounts.append(prop_disc)

                # Redistribute overflow discount to residual_target_role (main)
                if overflow > 0:
                    target_idxs = [idx for idx, it in enumerate(resolved_items) if it["role"] == residual_role]
                    t_idx = target_idxs[0] if target_idxs else 0
                    discounts[t_idx] = min(resolved_items[t_idx]["alacarte_price"] - 0.01, discounts[t_idx] + overflow)

                raw_derived = [
                    _round_to_increment(max(0.0, resolved_items[idx]["alacarte_price"] - discounts[idx]), inc)
                    for idx in range(len(resolved_items))
                ]
        else:
            # Default: proportional allocation via active versioned formula
            raw_derived = [
                round(
                    self.formula_mgr.evaluate(
                        "derived_proportional",
                        {
                            "alacarte_price": i["alacarte_price"],
                            "total_alacarte": total_alacarte,
                            "bundle_price": target_bundle,
                            "qty": i["qty"],
                            "tax_rate": tax_rate,
                            "rounding_increment": inc,
                            "item_count": len(resolved_items),
                        },
                    ),
                    2,
                )
                for i in resolved_items
            ]

        # Exact Reconciliation Adjustment (eliminate rounding penny variance)
        current_sum = round(sum(raw_derived), 2)
        diff = round(target_bundle - current_sum, 2)
        if abs(diff) > 0:
            target_idxs = [idx for idx, it in enumerate(resolved_items) if it["role"] == residual_role]
            t_idx = target_idxs[0] if target_idxs else 0
            raw_derived[t_idx] = round(raw_derived[t_idx] + diff, 2)

        # Build detailed line items with tax split & audit metrics
        final_items = []
        total_gross = 0.0
        total_net = 0.0
        total_tax = 0.0

        for idx, item in enumerate(resolved_items):
            derived_quoted = round(raw_derived[idx], 2)
            gross, net, tax = self._compute_tax_split(derived_quoted, tax_rate, tax_mode, inc)
            total_gross = round(total_gross + gross, 2)
            total_net = round(total_net + net, 2)
            total_tax = round(total_tax + tax, 2)

            disc_amt = round(item["alacarte_price"] - derived_quoted, 2)
            disc_pct = round((disc_amt / item["alacarte_price"]) * 100.0, 2) if item["alacarte_price"] > 0 else 0.0
            weight_pct = round((derived_quoted / target_bundle) * 100.0, 2) if target_bundle > 0 else 0.0

            final_items.append({
                "sku": item["sku"],
                "item_name": item["item_name"],
                "role": item["role"],
                "category": item["category"],
                "qty": item["qty"],
                "alacarte_price": item["alacarte_price"],
                "derived_price": derived_quoted,
                "derived_price_gross": gross,
                "derived_price_net": net,
                "tax_amount": tax,
                "discount_amount": disc_amt,
                "discount_pct": disc_pct,
                "allocation_weight_pct": weight_pct,
            })

        reconciled_sum = round(sum(i["derived_price"] for i in final_items), 2)
        variance = round(target_bundle - reconciled_sum, 2)
        total_discount = round(total_alacarte - target_bundle, 2)
        total_discount_pct = round((total_discount / total_alacarte) * 100.0, 2) if total_alacarte > 0 else 0.0

        return {
            "meal_id": recipe["meal_id"],
            "meal_name": recipe["meal_name"],
            "input_query": meal_name,
            "match_confidence": match_confidence,
            "daypart": recipe.get("daypart", "All Day"),
            "size": resolved_size,
            "market": {
                "market_code": code,
                "market_name": market.get("market_name", code),
                "currency": market.get("currency", "USD"),
                "currency_symbol": market.get("currency_symbol", "$"),
                "tax_mode": tax_mode,
                "tax_rate": tax_rate,
                "allocation_method": method,
                "rounding_increment": inc,
                "residual_target_role": residual_role,
                "formula_version": self.formula_mgr.get_active_version_id(),
            },
            "pricing_summary": {
                "bundle_price": target_bundle,
                "price_source": price_source,
                "total_alacarte_price": total_alacarte,
                "total_discount_amount": total_discount,
                "total_discount_pct": total_discount_pct,
                "total_gross": total_gross,
                "total_net": total_net,
                "total_tax": total_tax,
            },
            "reconciliation": {
                "status": "PASS" if abs(variance) < 0.001 else "WARN",
                "derived_sum": reconciled_sum,
                "target_bundle_price": target_bundle,
                "variance": variance,
            },
            "items": final_items,
        }

    def decompose_batch(
        self,
        meals: List[Dict[str, Any]],
        default_market: str = "US",
        allocation_method: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Batch-process a list of meal package records (e.g., imported from Excel)."""
        results = []
        for row in meals:
            m_name = row.get("meal_name") or row.get("meal") or row.get("package") or ""
            if not str(m_name).strip():
                continue
            m_code = row.get("market_code") or row.get("market") or default_market
            b_price = row.get("bundle_price")
            if b_price in ("", None):
                b_price = None
            else:
                try:
                    b_price = float(str(b_price).replace("$", "").replace("€", "").replace("£", "").replace(",", "").strip())
                except ValueError:
                    b_price = None
            sz = row.get("size") or None
            meth = row.get("allocation_method") or allocation_method

            res = self.decompose_meal(
                meal_name=str(m_name),
                market_code=str(m_code),
                bundle_price=b_price,
                size=sz,
                allocation_method=meth,
            )
            results.append(res)

        total_bundles = round(sum(r["pricing_summary"]["bundle_price"] for r in results), 2)
        total_alacarte = round(sum(r["pricing_summary"]["total_alacarte_price"] for r in results), 2)
        total_discount = round(total_alacarte - total_bundles, 2)
        avg_disc_pct = round((total_discount / total_alacarte) * 100.0, 2) if total_alacarte > 0 else 0.0
        all_passed = all(r["reconciliation"]["status"] == "PASS" for r in results)

        return {
            "market_default": default_market,
            "meal_count": len(results),
            "total_item_lines": sum(len(r["items"]) for r in results),
            "summary": {
                "total_bundle_value": total_bundles,
                "total_alacarte_value": total_alacarte,
                "total_discount_value": total_discount,
                "average_discount_pct": avg_disc_pct,
                "reconciliation_status": "ALL_PASS" if all_passed else "CHECK_WARNINGS",
            },
            "meals": results,
        }

    def compare_markets(
        self,
        meal_name: str,
        markets: Optional[List[str]] = None,
        size: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compare decomposition and derived pricing for the same meal across markets."""
        target_markets = markets or self.market_mgr.list_market_codes() or ["US", "UK", "ES", "DE"]
        comparisons = []
        for m_code in target_markets:
            res = self.decompose_meal(meal_name=meal_name, market_code=m_code, size=size)
            comparisons.append({
                "market_code": res["market"]["market_code"],
                "currency": res["market"]["currency"],
                "tax_mode": res["market"]["tax_mode"],
                "tax_rate_pct": round(res["market"]["tax_rate"] * 100, 2),
                "allocation_method": res["market"]["allocation_method"],
                "bundle_price": res["pricing_summary"]["bundle_price"],
                "total_alacarte_price": res["pricing_summary"]["total_alacarte_price"],
                "total_discount_pct": res["pricing_summary"]["total_discount_pct"],
                "reconciliation": res["reconciliation"]["status"],
                "items": [
                    {
                        "item_name": i["item_name"],
                        "role": i["role"],
                        "alacarte_price": i["alacarte_price"],
                        "derived_price": i["derived_price"],
                        "derived_price_net": i["derived_price_net"],
                        "discount_pct": i["discount_pct"],
                    }
                    for i in res["items"]
                ],
            })
        return {
            "meal_name": meal_name,
            "size": size or "Medium",
            "markets_compared": target_markets,
            "comparisons": comparisons,
        }

    def _resolve_ingredient_key(self, query: str) -> str:
        q = (query or "").strip().lower().replace(" ", "_")
        if q in INGREDIENT_COSTS_BASE:
            return q
        for key, meta in INGREDIENT_COSTS_BASE.items():
            if q == meta["name"].lower() or q in [a.lower() for a in meta.get("aliases", [])]:
                return key
            if q and (q in key or q in meta["name"].lower()):
                return key
        return q

    def list_ingredients(self) -> List[str]:
        return sorted(INGREDIENT_COSTS_BASE.keys())

    def simulate_supply_disruption(
        self,
        ingredient: str,
        market_code: str = "US",
        scenario: str = "outage",
        cost_increase_pct: float = 0.0,
        compare_all_markets: bool = False,
    ) -> Dict[str, Any]:
        """
        Simulate how an ingredient supply outage or cost inflation shock affects
        SKUs, meal packages, derived net margins, and recommended bundle prices
        in one market or across all configured markets.
        """
        ing_key = self._resolve_ingredient_key(ingredient)
        if ing_key not in INGREDIENT_COSTS_BASE:
            return {
                "error": f"Unknown ingredient '{ingredient}'.",
                "available_ingredients": self.list_ingredients(),
            }

        scen = (scenario or "outage").strip().lower()
        if scen not in ("outage", "cost_shock"):
            scen = "cost_shock" if float(cost_increase_pct or 0.0) > 0 else "outage"
        pct = float(cost_increase_pct or 0.0)
        if scen == "cost_shock" and pct <= 0:
            pct = 35.0  # sensible default shock if omitted

        target_markets = (
            self.market_mgr.list_market_codes() or ["US", "UK", "ES", "DE"]
            if compare_all_markets
            else [self.market_mgr.get_market(market_code)["market_code"]]
        )

        ing_meta = INGREDIENT_COSTS_BASE[ing_key]
        market_reports = []

        for m_code in target_markets:
            market = self.market_mgr.get_market(m_code)
            code = market["market_code"]
            scale = MARKET_CATALOG_SCALE.get(code, 1.0)
            inc = float(market.get("rounding_increment", 0.01))
            tax_rate = float(market.get("tax_rate", 0.0))
            tax_mode = str(market.get("tax_mode", "exclusive")).lower()
            unit_cost_local = round(ing_meta["unit_cost"] * scale, 4)

            # 1. Identify impacted SKUs
            impacted_skus: Dict[str, Dict[str, Any]] = {}
            for sku, bom_lines in SKU_INGREDIENT_BOM.items():
                for line in bom_lines:
                    if line["ingredient"] == ing_key:
                        sku_meta = MENU_ITEMS_CATALOG.get(sku, {"name": sku, "role": "main"})
                        base_ing_cost = round(unit_cost_local * float(line["units"]), 3)
                        cost_delta = round(base_ing_cost * (pct / 100.0), 3) if scen == "cost_shock" else 0.0
                        impacted_skus[sku] = {
                            "sku": sku,
                            "item_name": sku_meta["name"],
                            "role": sku_meta["role"],
                            "ingredient_units": line["units"],
                            "critical": bool(line.get("critical", True)),
                            "removable": bool(line.get("removable", False)),
                            "base_ingredient_cost": round(base_ing_cost, 2),
                            "cost_delta_per_unit": round(cost_delta, 2),
                            "mitigation": line.get(
                                "mitigation",
                                "Temporarily pause SKU or source alternate supplier"
                                if line.get("critical", True)
                                else f"Serve without {ing_meta['name']} with optional price credit",
                            ),
                        }

            # 2. Identify impacted Meal Packages & compute market-specific financial impact
            affected_meals = []
            total_meals_in_menu = len(MEAL_PACKAGES_CATALOG)
            total_weekly_rev_at_risk = 0.0
            total_weekly_cost_hit = 0.0
            critical_meal_count = 0

            for meal in MEAL_PACKAGES_CATALOG:
                decomposed = self.decompose_meal(meal["meal_name"], market_code=code, size=meal.get("default_size", "Medium"))
                meal_hits = []
                meal_cost_delta = 0.0
                meal_ing_cost = 0.0
                is_critical_outage = False
                mitigations = []

                for it in decomposed["items"]:
                    if it["sku"] in impacted_skus:
                        hit = impacted_skus[it["sku"]]
                        meal_hits.append(it["item_name"])
                        meal_ing_cost += hit["base_ingredient_cost"] * it["qty"]
                        meal_cost_delta += hit["cost_delta_per_unit"] * it["qty"]
                        if hit["critical"]:
                            is_critical_outage = True
                        mitigations.append(hit["mitigation"])

                if not meal_hits:
                    continue

                ps = decomposed["pricing_summary"]
                net_price = ps["total_net"]
                bundle_price = ps["bundle_price"]
                # Simulated weekly volume for executive impact sizing
                weekly_units = 12500 if "Big Mac" in meal["meal_name"] or "Quarter Pounder" in meal["meal_name"] else 7800

                if scen == "outage":
                    rev_risk = round(
                        self.formula_mgr.evaluate(
                            "supply_outage_rev_risk",
                            {
                                "weekly_units": weekly_units,
                                "net_price": net_price,
                                "is_critical": 1 if is_critical_outage else 0,
                                "ingredient_cost": meal_ing_cost,
                                "bundle_price": bundle_price,
                            },
                        ),
                        2,
                    )
                    if is_critical_outage:
                        critical_meal_count += 1
                        severity = "HIGH (Unavailable without substitute)"
                        recommended_price = bundle_price
                    else:
                        severity = "MEDIUM (Removable / Downgrade available)"
                        credit = _round_to_increment(meal_ing_cost * (1.0 + tax_rate if tax_mode == "inclusive" else 1.0), inc)
                        recommended_price = round(max(0.0, bundle_price - credit), 2)
                    total_weekly_rev_at_risk = round(total_weekly_rev_at_risk + rev_risk, 2)
                    margin_erosion_pct = round((meal_ing_cost / net_price) * 100.0, 2) if net_price > 0 else 0.0
                else:
                    # cost_shock: calculate recommended price via active versioned formula
                    recommended_price = round(
                        self.formula_mgr.evaluate(
                            "supply_cost_shock_price",
                            {
                                "bundle_price": bundle_price,
                                "cost_delta": meal_cost_delta,
                                "tax_rate": tax_rate,
                                "is_tax_inclusive": 1 if tax_mode == "inclusive" else 0,
                                "rounding_increment": inc,
                                "net_price": net_price,
                            },
                        ),
                        2,
                    )
                    rev_risk = 0.0
                    weekly_hit = round(weekly_units * meal_cost_delta, 2)
                    total_weekly_cost_hit = round(total_weekly_cost_hit + weekly_hit, 2)
                    margin_erosion_pct = round((meal_cost_delta / net_price) * 100.0, 2) if net_price > 0 else 0.0
                    severity = "HIGH" if margin_erosion_pct >= 2.0 else ("MEDIUM" if margin_erosion_pct >= 0.8 else "LOW")

                affected_meals.append({
                    "meal_id": meal["meal_id"],
                    "meal_name": meal["meal_name"],
                    "affected_items": meal_hits,
                    "severity": severity,
                    "current_bundle_price": bundle_price,
                    "current_net_revenue": net_price,
                    "ingredient_cost_in_meal": round(meal_ing_cost, 2),
                    "cost_delta_per_meal": round(meal_cost_delta, 2),
                    "margin_erosion_pct": margin_erosion_pct,
                    "recommended_bundle_price": recommended_price,
                    "est_weekly_units": weekly_units,
                    "est_weekly_revenue_at_risk": rev_risk,
                    "mitigation_actions": list(dict.fromkeys(mitigations)),
                })

            menu_exposure_pct = round((len(affected_meals) / total_meals_in_menu) * 100.0, 1) if total_meals_in_menu else 0.0

            market_reports.append({
                "market_code": code,
                "market_name": market.get("market_name", code),
                "currency": market["currency"],
                "currency_symbol": market["currency_symbol"],
                "tax_mode": tax_mode,
                "tax_rate_pct": round(tax_rate * 100.0, 2),
                "allocation_method": market.get("default_allocation_method", "proportional"),
                "summary": {
                    "impacted_sku_count": len(impacted_skus),
                    "affected_meal_count": len(affected_meals),
                    "total_menu_meals": total_meals_in_menu,
                    "menu_exposure_pct": menu_exposure_pct,
                    "critical_unavailable_meals": critical_meal_count,
                    "est_weekly_revenue_at_risk": total_weekly_rev_at_risk,
                    "est_weekly_cost_increase": total_weekly_cost_hit,
                },
                "impacted_skus": list(impacted_skus.values()),
                "affected_meals": affected_meals,
            })

        return {
            "ingredient_key": ing_key,
            "ingredient_name": ing_meta["name"],
            "category": ing_meta["category"],
            "scenario": scen,
            "cost_increase_pct": pct if scen == "cost_shock" else 0.0,
            "formula_version": self.formula_mgr.get_active_version_id(),
            "markets_analyzed": target_markets,
            "market_reports": market_reports,
        }
