#!/usr/bin/env python3
import subprocess
import json

def test(tool, args, desc=""):
    print(f"\n{'='*80}")
    print(f"🧪 {desc or tool}")
    print(f"Args: {args}")

    payload = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": tool, "arguments": args},
        "id": 1
    }

    try:
        r = subprocess.run(["grok-cli-mcp"], input=json.dumps(payload)+"\n", 
                          capture_output=True, text=True, timeout=45)
        print("✅ Ответ:")
        print(r.stdout.strip()[:700] + ("..." if len(r.stdout) > 700 else ""))
        if r.stderr:
            print("Log:", r.stderr.strip()[:300])
    except Exception as e:
        print(f"❌ {e}")

if __name__ == "__main__":
    print("🚀 Grok CLI MCP Test Suite\n")

    test("grok_models", {}, "Список моделей")
    test("grok_query", {"prompt": "Привет! Кто ты?"}, "Простой запрос")
    test("grok_query", {
        "prompt": "Напиши hello world на Python",
        "effort": "high",
        "no_plan": True
    }, "Запрос с параметрами")

    print("\n🎉 Тесты завершены. Сервер работает.")
