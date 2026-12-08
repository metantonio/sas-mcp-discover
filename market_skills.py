"""
Market Rules & Agent Skills Manager.

Loads editable market rule profiles from `markets/*.json` and reusable agent
skills from `skills/*.json`. Dynamically builds market-aware system prompts for
LLM agents (OpenAI, Claude, Gemini, Azure/Copilot, Ollama) so the same core
analytical methods adapt automatically to each market's pricing, tax, and
data-source rules.
"""

import os
import json
from typing import Dict, List, Any, Optional
from auth import get_base_dir


def _resolve_dir(folder_name: str) -> str:
    """Resolve markets/ or skills/ directory next to app/exe or cwd."""
    candidates = [
        os.path.join(get_base_dir(), folder_name),
        os.path.join(os.getcwd(), folder_name),
    ]
    for p in candidates:
        if os.path.isdir(p):
            return p
    target = os.path.join(get_base_dir(), folder_name)
    os.makedirs(target, exist_ok=True)
    return target


class MarketRulesManager:
    """Manages market-specific pricing, tax, rounding, and data-source rules."""

    def __init__(self, markets_dir: Optional[str] = None):
        self.markets_dir = markets_dir or _resolve_dir("markets")
        self._markets: Dict[str, Dict[str, Any]] = {}
        self.reload()

    def reload(self) -> Dict[str, Dict[str, Any]]:
        self._markets = {}
        if not os.path.isdir(self.markets_dir):
            return self._markets
        for fname in sorted(os.listdir(self.markets_dir)):
            if not fname.lower().endswith(".json"):
                continue
            fpath = os.path.join(self.markets_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                code = str(data.get("market_code") or os.path.splitext(fname)[0]).upper()
                data["market_code"] = code
                data["_file_path"] = fpath
                self._markets[code] = data
            except Exception:
                continue
        return self._markets

    def list_market_codes(self) -> List[str]:
        return sorted(self._markets.keys())

    def list_markets(self) -> List[Dict[str, Any]]:
        return [self.get_market(code, include_internal=False) for code in self.list_market_codes()]

    def get_market(self, market_code: str, include_internal: bool = False) -> Dict[str, Any]:
        code = (market_code or "US").strip().upper()
        if code not in self._markets:
            # Fallback to US or first available market
            code = "US" if "US" in self._markets else (next(iter(self._markets), None))
        if not code:
            return {
                "market_code": "US",
                "market_name": "United States (Default)",
                "currency": "USD",
                "currency_symbol": "$",
                "tax_mode": "exclusive",
                "tax_rate": 0.0825,
                "default_allocation_method": "proportional",
                "rounding_increment": 0.01,
                "residual_target_role": "main",
                "size_upcharges": {"Regular": 0.0, "Medium": 0.0, "Large": 0.90},
                "fixed_bundle_prices": {"side": 2.49, "beverage": 1.49, "sauce": 0.0},
                "discount_caps": {"main": 0.35, "side": 0.30, "beverage": 0.25, "sauce": 1.0},
                "data_source_mappings": {},
                "business_notes": [],
            }
        data = dict(self._markets[code])
        if not include_internal:
            data.pop("_file_path", None)
        return data

    def save_market(self, market_code: str, payload: Dict[str, Any]) -> str:
        code = (market_code or payload.get("market_code") or "CUSTOM").strip().upper()
        clean_payload = {k: v for k, v in payload.items() if not k.startswith("_")}
        clean_payload["market_code"] = code
        os.makedirs(self.markets_dir, exist_ok=True)
        fpath = os.path.join(self.markets_dir, f"{code}.json")
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(clean_payload, f, indent=2, ensure_ascii=False)
        self.reload()
        return fpath


class SkillsManager:
    """Manages modular agent skills stored in `skills/*.json`."""

    def __init__(self, skills_dir: Optional[str] = None):
        self.skills_dir = skills_dir or _resolve_dir("skills")
        self._skills: Dict[str, Dict[str, Any]] = {}
        self.reload()

    def reload(self) -> Dict[str, Dict[str, Any]]:
        self._skills = {}
        if not os.path.isdir(self.skills_dir):
            return self._skills
        for fname in sorted(os.listdir(self.skills_dir)):
            if not fname.lower().endswith(".json"):
                continue
            fpath = os.path.join(self.skills_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                sid = str(data.get("skill_id") or os.path.splitext(fname)[0])
                data["skill_id"] = sid
                data.setdefault("enabled", True)
                data["_file_path"] = fpath
                self._skills[sid] = data
            except Exception:
                continue
        return self._skills

    def list_skills(self, include_internal: bool = False) -> List[Dict[str, Any]]:
        result = []
        for sid in sorted(self._skills.keys()):
            item = dict(self._skills[sid])
            if not include_internal:
                item.pop("_file_path", None)
            result.append(item)
        return result

    def get_skill(self, skill_id: str) -> Optional[Dict[str, Any]]:
        s = self._skills.get(skill_id)
        if not s:
            return None
        d = dict(s)
        d.pop("_file_path", None)
        return d

    def set_skill_enabled(self, skill_id: str, enabled: bool) -> bool:
        if skill_id not in self._skills:
            return False
        self._skills[skill_id]["enabled"] = bool(enabled)
        fpath = self._skills[skill_id].get("_file_path")
        if fpath:
            clean = {k: v for k, v in self._skills[skill_id].items() if not k.startswith("_")}
            with open(fpath, "w", encoding="utf-8") as f:
                json.dump(clean, f, indent=2, ensure_ascii=False)
        return True

    def save_skill(self, skill_id: str, payload: Dict[str, Any]) -> str:
        sid = (skill_id or payload.get("skill_id") or "custom_skill").strip()
        clean = {k: v for k, v in payload.items() if not k.startswith("_")}
        clean["skill_id"] = sid
        os.makedirs(self.skills_dir, exist_ok=True)
        fpath = os.path.join(self.skills_dir, f"{sid}.json")
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2, ensure_ascii=False)
        self.reload()
        return fpath

    def build_agent_system_prompt(
        self,
        base_prompt: str,
        market_profile: Dict[str, Any],
        enabled_only: bool = True,
    ) -> str:
        """Compose a market- and skill-aware system prompt for the LLM agent."""
        m_code = market_profile.get("market_code", "US")
        m_name = market_profile.get("market_name", m_code)
        currency = market_profile.get("currency", "USD")
        tax_mode = market_profile.get("tax_mode", "exclusive")
        tax_pct = round(float(market_profile.get("tax_rate", 0.0)) * 100, 2)
        method = market_profile.get("default_allocation_method", "proportional")
        notes = market_profile.get("business_notes", [])

        sections = [
            base_prompt.strip(),
            "",
            f"=== ACTIVE MARKET CONTEXT: {m_code} ({m_name}) ===",
            f"- Currency: {currency} ({market_profile.get('currency_symbol', '$')})",
            f"- Tax Policy: {tax_mode} ({tax_pct}%)",
            f"- Default Meal Price Derivation Method: {method}",
            f"- Rounding Increment: {market_profile.get('rounding_increment', 0.01)} | Residual Target: {market_profile.get('residual_target_role', 'main')}",
        ]
        if notes:
            sections.append("- Market Business Notes:")
            for n in notes:
                sections.append(f"  * {n}")

        active_skills = [
            s for s in self.list_skills()
            if (not enabled_only or s.get("enabled", True))
            and ("ALL" in s.get("applicable_markets", ["ALL"]) or m_code in s.get("applicable_markets", []))
        ]

        if active_skills:
            sections.append("")
            sections.append("=== LOADED AGENT SKILLS & METHODS ===")
            for sk in active_skills:
                sections.append(f"\n[Skill: {sk.get('name')} ({sk.get('skill_id')})]")
                sections.append(f"Purpose: {sk.get('description', '')}")
                for step in sk.get("instructions", []):
                    sections.append(f"  {step}")

        return "\n".join(sections)
