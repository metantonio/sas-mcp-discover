import os
import json
import logging
import requests
from mcp_client import call_tool, extract_text, run_async

logger = logging.getLogger("llm_client")

LLM_PRESETS = {
    "gemini": {
        "name": "Google Gemini",
        "label": "Google Gemini (Cloud)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        "requires_key": True,
        "env_key": "GEMINI_API_KEY",
        "doc": "Google Gemini API via OpenAI-compatible endpoint (aistudio.google.com).",
    },
    "openai": {
        "name": "OpenAI",
        "label": "OpenAI (Cloud)",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "o1-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
        "requires_key": True,
        "env_key": "OPENAI_API_KEY",
        "doc": "Requires an OpenAI API Key (platform.openai.com)",
    },
    "azure_copilot": {
        "name": "Azure OpenAI / Copilot",
        "label": "Azure OpenAI / M365 Copilot",
        "base_url": "https://<your-resource>.openai.azure.com/openai/deployments/<deployment>",
        "default_model": "gpt-4o",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1"],
        "requires_key": True,
        "env_key": "AZURE_OPENAI_API_KEY",
        "doc": "Enterprise Azure OpenAI / Microsoft Copilot backend. Set Base URL to your deployment URL.",
    },
    "claude": {
        "name": "Claude",
        "label": "Anthropic Claude (Cloud)",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-sonnet-20241022",
        "models": ["claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"],
        "requires_key": True,
        "env_key": "ANTHROPIC_API_KEY",
        "doc": "Requires an Anthropic API Key (console.anthropic.com)",
    },
    "ollama": {
        "name": "Ollama",
        "label": "Ollama (Local)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.1",
        "models": ["llama3.1", "llama3.2", "qwen2.5", "mistral", "phi3"],
        "requires_key": False,
        "env_key": "",
        "doc": "Runs models locally on your machine without cloud dependencies.",
    },
    "llamacpp": {
        "name": "llama.cpp",
        "label": "llama.cpp (Local GGUF)",
        "base_url": "http://localhost:8080/v1",
        "default_model": "default",
        "models": ["default"],
        "requires_key": False,
        "env_key": "",
        "doc": "Local llama.cpp server with OpenAI-compatible API.",
    },
}


def mcp_to_openai_tools(mcp_tools):
    """Convert MCP tools into OpenAI Function Calling format."""
    openai_tools = []
    for t in mcp_tools or []:
        name = getattr(t, "name", "")
        desc = getattr(t, "description", "") or ""
        schema = getattr(t, "inputSchema", {}) or {}
        if not isinstance(schema, dict) or not schema:
            schema = {"type": "object", "properties": {}}

        openai_tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": schema,
            }
        })
    return openai_tools


def mcp_to_anthropic_tools(mcp_tools):
    """Convert MCP tools into Anthropic Claude tool format."""
    anthropic_tools = []
    for t in mcp_tools or []:
        name = getattr(t, "name", "")
        desc = getattr(t, "description", "") or ""
        schema = getattr(t, "inputSchema", {}) or {}
        if not isinstance(schema, dict) or not schema:
            schema = {"type": "object", "properties": {}}

        anthropic_tools.append({
            "name": name,
            "description": desc,
            "input_schema": schema,
        })
    return anthropic_tools


def unmask_data_structures(obj, pii_vault):
    """Recursively restore real PII in dictionaries, lists, or strings before calling SAS Viya."""
    if not pii_vault:
        return obj
    if isinstance(obj, str):
        return pii_vault.unmask_text(obj)
    elif isinstance(obj, dict):
        return {k: unmask_data_structures(v, pii_vault) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [unmask_data_structures(item, pii_vault) for item in obj]
    return obj


class LLMAgent:
    def __init__(self, cfg):
        self.cfg = cfg
        self.llm_cfg = cfg.get("llm", {})
        self.provider = self.llm_cfg.get("provider", "openai").lower()
        if self.provider not in LLM_PRESETS:
            self.provider = "openai"

        preset = LLM_PRESETS.get(self.provider, LLM_PRESETS["openai"])

        self.base_url = self.llm_cfg.get("base_url") or preset["base_url"]
        self.base_url = self.base_url.rstrip("/")

        self.model = self.llm_cfg.get("model") or preset["default_model"]

        # Resolve API key with fallback to per-provider keys and env vars
        keys_dict = self.llm_cfg.get("api_keys", {})
        env_var = preset.get("env_key")
        env_val = os.environ.get(env_var, "") if env_var else ""

        self.api_key = (
            keys_dict.get(self.provider)
            or self.llm_cfg.get("api_key", "")
            or env_val
        ).strip()

        self.system_prompt = self.llm_cfg.get(
            "system_prompt",
            "You are an expert AI assistant connected to SAS Viya via Model Context Protocol (MCP). "
            "You have direct access to analytical tools and models. "
            "Whenever the user asks a question that requires running a model, calculating scores, or fetching data, "
            "use the available tools and clearly explain the results."
        )
        self.messages = []
        self._init_history()

    def _init_history(self):
        self.messages = []
        if self.provider != "claude":
            self.messages.append({"role": "system", "content": self.system_prompt})

    def set_system_prompt(self, prompt_text):
        """Dynamically update the system prompt (e.g. when market or skills change)."""
        self.system_prompt = prompt_text
        if self.provider != "claude":
            if self.messages and self.messages[0].get("role") == "system":
                self.messages[0]["content"] = prompt_text
            else:
                self.messages.insert(0, {"role": "system", "content": prompt_text})

    def reset_chat(self):
        self._init_history()

    def get_messages(self):
        """Return current conversation messages for session persistence."""
        return list(self.messages)

    def set_messages(self, messages):
        """Restore conversation messages from a saved session."""
        if messages:
            self.messages = list(messages)
        else:
            self._init_history()

    def chat_step(
        self,
        user_text,
        mcp_tools,
        sas_url,
        sas_token,
        log_callback=None,
        pii_vault=None,
        tool_executor=None,
    ):
        """
        Execute one conversational agent step with automatic tool execution loop.
        log_callback(msg: str) is invoked when tools are executed or status changes.
        pii_vault: Optional PIIVault instance to anonymize user text, unmask tool inputs for Viya,
                   mask tool outputs for LLM, and unmask final response for user.
        tool_executor: Optional callable(tool_name, args) -> str for local platform tools
                       (Meal Pricing, Market Rules, BigQuery, Excel). Falls back to SAS Viya MCP.
        Returns final text reply from the LLM.
        """
        preset = LLM_PRESETS.get(self.provider, {})
        if preset.get("requires_key") and not self.api_key:
            err = (
                f"API Key is not configured for {self.provider.upper()}.\n\n"
                f"Please open '⚙ Configure API Keys' from the top bar or menu to enter your API Key."
            )
            if log_callback:
                log_callback(err)
            return err

        # Mask user text if vault is provided
        prompt_text = user_text
        if pii_vault:
            prompt_text, _ = pii_vault.mask_text(user_text)

        if self.provider == "claude":
            reply = self._chat_step_claude(
                prompt_text, mcp_tools, sas_url, sas_token, log_callback, pii_vault, tool_executor
            )
        else:
            reply = self._chat_step_openai_compat(
                prompt_text, mcp_tools, sas_url, sas_token, log_callback, pii_vault, tool_executor
            )

        # Unmask final response for human display
        if pii_vault and reply:
            reply = pii_vault.unmask_text(reply)

        return reply

    def _execute_unified_tool(self, tool_name, unmasked_args, sas_url, sas_token, tool_executor):
        """Route tool execution to local platform tools or remote SAS Viya MCP."""
        if tool_executor is not None:
            handled, result_str = tool_executor(tool_name, unmasked_args)
            if handled:
                return result_str
        res = run_async(call_tool, sas_url, sas_token, tool_name, unmasked_args, self.cfg)
        return extract_text(res)

    # -------------------------------------------------------------
    # OpenAI & OpenAI-compatible (Gemini, Azure/Copilot, Ollama, llama.cpp)
    # -------------------------------------------------------------
    def _chat_step_openai_compat(
        self, user_text, mcp_tools, sas_url, sas_token, log_callback, pii_vault=None, tool_executor=None
    ):
        self.messages.append({"role": "user", "content": user_text})
        tools = mcp_to_openai_tools(mcp_tools)

        headers = {"Content-Type": "application/json"}
        if self.provider == "azure_copilot":
            api_ver = self.llm_cfg.get("azure_api_version", "2024-10-21")
            if "chat/completions" in self.base_url:
                endpoint = self.base_url
            else:
                endpoint = f"{self.base_url}/chat/completions?api-version={api_ver}"
            if self.api_key:
                headers["api-key"] = self.api_key
        else:
            endpoint = f"{self.base_url}/chat/completions"
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            elif self.provider == "ollama":
                headers["Authorization"] = "Bearer ollama"

        max_turns = 8
        for turn in range(max_turns):
            payload = {
                "model": self.model,
                "messages": self.messages,
            }
            if tools:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"

            try:
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=90)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                err_msg = f"Error communicating with {self.provider} ({endpoint}):\n{e}"
                if log_callback:
                    log_callback(err_msg)
                return err_msg

            choice = data.get("choices", [{}])[0]
            msg = choice.get("message", {})
            self.messages.append(msg)

            tool_calls = msg.get("tool_calls")
            if not tool_calls:
                return msg.get("content", "")

            # Execute each requested tool (Platform Skill/Source or SAS Viya MCP)
            for tc in tool_calls:
                func = tc.get("function", {})
                tool_name = func.get("name", "")
                raw_args = func.get("arguments", "{}")
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                except Exception:
                    args = {}

                # Unmask arguments for internal execution if PII protection is active
                real_args = unmask_data_structures(args, pii_vault)

                if log_callback:
                    log_callback(f"⚙️ Executing Tool: {tool_name}({json.dumps(args, ensure_ascii=False)})")

                try:
                    output_str = self._execute_unified_tool(tool_name, real_args, sas_url, sas_token, tool_executor)
                except Exception as ex:
                    output_str = f"Error executing tool '{tool_name}': {str(ex)}"

                if log_callback:
                    log_callback(f"✓ Tool '{tool_name}' responded ({len(output_str)} characters)")

                # Mask output before returning to cloud LLM to prevent data leaks
                llm_output_str = output_str
                if pii_vault:
                    llm_output_str, _ = pii_vault.mask_text(output_str)

                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{tool_name}"),
                    "name": tool_name,
                    "content": llm_output_str,
                })

        return "Exceeded maximum consecutive tool call limit."

    # -------------------------------------------------------------
    # Anthropic Claude Native API (/v1/messages)
    # -------------------------------------------------------------
    def _chat_step_claude(
        self, user_text, mcp_tools, sas_url, sas_token, log_callback, pii_vault=None, tool_executor=None
    ):
        self.messages.append({"role": "user", "content": user_text})
        tools = mcp_to_anthropic_tools(mcp_tools)

        endpoint = f"{self.base_url}/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        max_turns = 8
        for turn in range(max_turns):
            payload = {
                "model": self.model,
                "max_tokens": 4096,
                "system": self.system_prompt,
                "messages": self.messages,
            }
            if tools:
                payload["tools"] = tools

            try:
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=90)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                err_msg = f"Error communicating with Claude ({endpoint}):\n{e}"
                if log_callback:
                    log_callback(err_msg)
                return err_msg

            content_blocks = data.get("content", [])
            self.messages.append({"role": "assistant", "content": content_blocks})

            tool_uses = [b for b in content_blocks if b.get("type") == "tool_use"]
            if not tool_uses:
                text_parts = [b.get("text", "") for b in content_blocks if b.get("type") == "text"]
                return "\n".join(text_parts)

            for tu in tool_uses:
                tool_name = tu.get("name", "")
                args = tu.get("input", {})
                tool_id = tu.get("id", "")

                real_args = unmask_data_structures(args, pii_vault)

                if log_callback:
                    log_callback(f"⚙️ Executing Tool: {tool_name}({json.dumps(args, ensure_ascii=False)})")

                try:
                    output_str = self._execute_unified_tool(tool_name, real_args, sas_url, sas_token, tool_executor)
                except Exception as ex:
                    output_str = f"Error executing tool '{tool_name}': {str(ex)}"

                if log_callback:
                    log_callback(f"✓ Tool '{tool_name}' responded ({len(output_str)} characters)")

                llm_output_str = output_str
                if pii_vault:
                    llm_output_str, _ = pii_vault.mask_text(output_str)

                self.messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": llm_output_str,
                    }]
                })

        return "Exceeded maximum consecutive tool call limit."
