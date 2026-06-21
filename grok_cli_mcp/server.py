import sys
import json
import subprocess
import os
import re
import logging
from pathlib import Path

def setup_logging(log_file=None):
    if log_file:
        log_path = Path(log_file).expanduser()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s | %(levelname)s | %(message)s',
            handlers=[
                logging.FileHandler(log_path, encoding='utf-8'),
                logging.StreamHandler(sys.stderr)
            ]
        )
    else:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s | %(levelname)s | %(message)s',
            stream=sys.stderr
        )
    return logging.getLogger("grok-cli-mcp")

logger = setup_logging()

def build_grok_command(prompt, **kwargs):
    cmd = ["grok", "-p", prompt]

    mappings = {
        "model": "--model",
        "effort": "--effort",
        "reasoning_effort": "--reasoning-effort",
        "agent": "--agent",
        "permission_mode": "--permission-mode",
        "cwd": "--cwd",
        "max_turns": "--max-turns",
        "output_format": "--output-format",
        "best_of_n": "--best-of-n",
        "sandbox": "--sandbox",
        "rules": "--rules",
        "tools": "--tools",
        "disallowed_tools": "--disallowed-tools",
        "system_prompt_override": "--system-prompt-override",
    }
    for k, f in mappings.items():
        if kwargs.get(k) is not None:
            cmd.extend([f, str(kwargs[k])])

    # --allow / --deny take one rule each and may be repeated; accept a list or a single string
    for k, f in (("allow", "--allow"), ("deny", "--deny")):
        val = kwargs.get(k)
        if isinstance(val, str) and val:
            cmd.extend([f, val])
        elif isinstance(val, list):
            for rule in val:
                cmd.extend([f, str(rule)])

    for flag in ["no_plan", "no_subagents", "always_approve", "disable_web_search", "check"]:
        if kwargs.get(flag) is True:
            cmd.append(f"--{flag.replace('_', '-')}")

    if kwargs.get("continue_session") is True:
        cmd.append("--continue")

    # --resume takes an optional session ID; we always pass a concrete one
    resume = kwargs.get("resume")
    if isinstance(resume, str) and resume:
        cmd.append(f"--resume={resume}")

    # --worktree takes an optional name: a string -> named worktree, True -> unnamed
    worktree = kwargs.get("worktree")
    if isinstance(worktree, str) and worktree:
        cmd.append(f"--worktree={worktree}")
    elif worktree is True:
        cmd.append("--worktree")

    return cmd

def _strip_ansi(text):
    return re.sub(r'\x1b\[[0-9;]*m', '', text)

def run_grok(cmd, timeout):
    """Run a grok subprocess. Returns (text, is_error).

    is_error is True when the binary is missing, the call times out, or grok
    exits with a non-zero status — so callers can flag the MCP result.
    """
    logger.info(f"Run (timeout={timeout}s): {' '.join(cmd)}")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=os.environ.copy())
    except FileNotFoundError:
        return ("Error: `grok` CLI not found on PATH. Install it and run `grok login`.", True)
    except subprocess.TimeoutExpired:
        return (f"Error: grok timed out after {timeout}s.", True)
    except Exception as e:
        logger.error(e)
        return (f"Error: {e}", True)

    out = _strip_ansi(r.stdout.strip() or r.stderr.strip())
    if r.returncode != 0:
        detail = out or f"grok exited with code {r.returncode}"
        logger.error(f"grok exited {r.returncode}: {detail[:200]}")
        return (detail, True)
    return (out, False)

def grok_headless(prompt, **kwargs):
    timeout = kwargs.pop("timeout", None) or 600
    cmd = build_grok_command(prompt, **kwargs)
    return run_grok(cmd, timeout)

def tool_response(msg_id, text, is_error=False):
    """Build a tools/call JSON-RPC response, marking failures with isError."""
    result = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["isError"] = True
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}

def main():
    # Support --log-file
    log_file = None
    for i, arg in enumerate(sys.argv):
        if arg == "--log-file" and i + 1 < len(sys.argv):
            log_file = sys.argv[i + 1]
            break

    global logger
    logger = setup_logging(log_file)
    logger.info("🚀 Grok CLI MCP Server v1.0.0 started")

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        try:
            msg = json.loads(line.strip())

            if msg.get("method") == "initialize":
                print(json.dumps({
                    "jsonrpc": "2.0",
                    "id": msg.get("id"),
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "grok-cli-mcp", "version": "1.0.0"}
                    }
                }))

            elif msg.get("method") == "tools/list":
                tools = [
                    {
                        "name": "grok_query",
                        "description": "Run a single-turn Grok query via the official CLI (OAuth, no API key)",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "prompt": {"type": "string", "description": "The prompt to send to Grok"},
                                "model": {"type": "string", "description": "Model name, e.g. grok-composer-2.5-fast"},
                                "effort": {
                                    "type": "string",
                                    "enum": ["low", "medium", "high", "xhigh", "max"],
                                    "description": "Effort level"
                                },
                                "reasoning_effort": {"type": "string", "description": "Reasoning effort level"},
                                "agent": {"type": "string", "description": "Agent name or definition file path"},
                                "permission_mode": {"type": "string", "description": "Permission mode"},
                                "resume": {"type": "string", "description": "Resume a specific session by ID (see grok_sessions)"},
                                "max_turns": {"type": "integer", "description": "Maximum number of agent turns"},
                                "output_format": {
                                    "type": "string",
                                    "enum": ["plain", "json", "streaming-json"],
                                    "description": "Output format for headless mode (default plain)"
                                },
                                "best_of_n": {"type": "integer", "description": "Run the task N ways in parallel and pick the best (headless only)"},
                                "check": {"type": "boolean", "description": "Append a self-verification loop to the prompt (headless only)"},
                                "sandbox": {"type": "string", "description": "Sandbox profile for filesystem/network access (defined in ~/.grok/sandbox.toml)"},
                                "rules": {"type": "string", "description": "Extra rules to append to the system prompt"},
                                "allow": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Permission allow rule(s), e.g. \"Bash(git:*)\"; string or list"},
                                "deny": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Permission deny rule(s); string or list"},
                                "tools": {"type": "string", "description": "Built-in tools to allow (comma-separated)"},
                                "disallowed_tools": {"type": "string", "description": "Built-in tools to remove (comma-separated)"},
                                "system_prompt_override": {"type": "string", "description": "Override the agent's system prompt"},
                                "no_plan": {"type": "boolean", "description": "Disable planning step"},
                                "no_subagents": {"type": "boolean", "description": "Disable subagents"},
                                "always_approve": {"type": "boolean", "description": "Auto-approve all tool executions"},
                                "disable_web_search": {"type": "boolean", "description": "Disable web search and web fetch"},
                                "cwd": {"type": "string", "description": "Working directory for the session"},
                                "worktree": {
                                    "type": ["string", "boolean"],
                                    "description": "Run in a new git worktree; pass a name (string) or true for an unnamed one"
                                },
                                "timeout": {
                                    "type": "number",
                                    "description": "Max seconds to wait for Grok (default 600)"
                                }
                            },
                            "required": ["prompt"]
                        }
                    },
                    {
                        "name": "grok_continue",
                        "description": "Continue the most recent Grok session for the working directory with a new prompt. Same parameters as grok_query.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "prompt": {"type": "string", "description": "The follow-up prompt"},
                                "model": {"type": "string", "description": "Model name, e.g. grok-composer-2.5-fast"},
                                "effort": {
                                    "type": "string",
                                    "enum": ["low", "medium", "high", "xhigh", "max"],
                                    "description": "Effort level"
                                },
                                "reasoning_effort": {"type": "string", "description": "Reasoning effort level"},
                                "permission_mode": {"type": "string", "description": "Permission mode"},
                                "max_turns": {"type": "integer", "description": "Maximum number of agent turns"},
                                "output_format": {
                                    "type": "string",
                                    "enum": ["plain", "json", "streaming-json"],
                                    "description": "Output format for headless mode (default plain)"
                                },
                                "best_of_n": {"type": "integer", "description": "Run the task N ways in parallel and pick the best (headless only)"},
                                "check": {"type": "boolean", "description": "Append a self-verification loop to the prompt (headless only)"},
                                "sandbox": {"type": "string", "description": "Sandbox profile for filesystem/network access (defined in ~/.grok/sandbox.toml)"},
                                "rules": {"type": "string", "description": "Extra rules to append to the system prompt"},
                                "allow": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Permission allow rule(s), e.g. \"Bash(git:*)\"; string or list"},
                                "deny": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Permission deny rule(s); string or list"},
                                "tools": {"type": "string", "description": "Built-in tools to allow (comma-separated)"},
                                "disallowed_tools": {"type": "string", "description": "Built-in tools to remove (comma-separated)"},
                                "system_prompt_override": {"type": "string", "description": "Override the agent's system prompt"},
                                "no_plan": {"type": "boolean", "description": "Disable planning step"},
                                "no_subagents": {"type": "boolean", "description": "Disable subagents"},
                                "always_approve": {"type": "boolean", "description": "Auto-approve all tool executions"},
                                "disable_web_search": {"type": "boolean", "description": "Disable web search and web fetch"},
                                "cwd": {"type": "string", "description": "Working directory for the session"},
                                "timeout": {
                                    "type": "number",
                                    "description": "Max seconds to wait for Grok (default 600)"
                                }
                            },
                            "required": ["prompt"]
                        }
                    },
                    {
                        "name": "grok_models",
                        "description": "List available models",
                        "inputSchema": {"type": "object", "properties": {}}
                    },
                    {
                        "name": "grok_sessions",
                        "description": "List or search past Grok sessions. Returns session IDs (use with grok_query's resume parameter) and summaries.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "description": "Search keyword (matches summaries and first prompts); omit to list recent sessions"},
                                "limit": {"type": "integer", "description": "Maximum number of sessions to show (default 20)"}
                            }
                        }
                    }
                ]
                print(json.dumps({
                    "jsonrpc": "2.0",
                    "id": msg.get("id"),
                    "result": {"tools": tools}
                }))

            elif msg.get("method") == "tools/call":
                name = msg["params"]["name"]
                args = msg["params"].get("arguments", {})

                if name in ("grok_query", "grok_continue"):
                    prompt = args.pop("prompt", "")
                    if name == "grok_continue":
                        args["continue_session"] = True
                    text, is_error = grok_headless(prompt, **args)
                    print(json.dumps(tool_response(
                        msg.get("id"), text or "No response", is_error)))
                elif name == "grok_models":
                    text, is_error = run_grok(["grok", "models"], 30)
                    print(json.dumps(tool_response(
                        msg.get("id"), text or "No models", is_error)))
                elif name == "grok_sessions":
                    query = args.get("query")
                    cmd = ["grok", "sessions"]
                    cmd += ["search", str(query)] if query else ["list"]
                    if args.get("limit") is not None:
                        cmd += ["-n", str(args["limit"])]
                    text, is_error = run_grok(cmd, 30)
                    print(json.dumps(tool_response(
                        msg.get("id"), text or "No sessions", is_error)))
                else:
                    print(json.dumps({
                        "jsonrpc": "2.0",
                        "id": msg.get("id"),
                        "error": {"code": -32601, "message": f"Unknown tool: {name}"}
                    }))

            sys.stdout.flush()

        except Exception as e:
            logger.error(f"Error: {e}")
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32603, "message": str(e)}
            }), file=sys.stderr)
            sys.stdout.flush()

if __name__ == "__main__":
    main()
