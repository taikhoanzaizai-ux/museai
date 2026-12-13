"""Minimal JSON-RPC stdio MCP Server bridge for Muse Studio Pro.
Allows Antigravity, Claude Desktop, Cursor, and Windsurf to control Muse Studio Pro locally.
"""
import json
import sys
import httpx

API_BASE = "http://127.0.0.1:8765"

TOOLS = [
    {
        "name": "muse_list_skills",
        "description": "List all 22 Pro Video Skills available in Muse Studio Pro.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "muse_generate_image",
        "description": "Generate an AI Image (or Glass Motion Card) with optional @tag character reference.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "aspect": {"type": "string", "default": "16:9"},
                "quality": {"type": "string", "default": "2K"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "muse_generate_video",
        "description": "Generate a 5s-30s MP4 video clip from a prompt (T2V/I2V) with optional @tag.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "aspect": {"type": "string", "default": "16:9"},
                "duration": {"type": "number", "default": 5},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "muse_run_skill_video",
        "description": "Run the 1-Click 7-Step A->Z Video Pipeline for any of the 22 Skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "skill_id": {"type": "string"},
                "topic": {"type": "string"},
                "voice": {"type": "string", "default": "vi-VN-HoaiMyNeural"},
                "num_scenes": {"type": "integer", "default": 5},
            },
            "required": ["skill_id", "topic"],
        },
    },
    {
        "name": "muse_list_characters",
        "description": "List all @tag character/asset packs.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_local_api(name: str, args: dict) -> str:
    with httpx.Client(timeout=180.0) as client:
        if name == "muse_list_skills":
            r = client.get(f"{API_BASE}/api/skills")
            return r.text
        if name == "muse_list_characters":
            r = client.get(f"{API_BASE}/api/characters")
            return r.text
        if name == "muse_generate_image":
            r = client.post(f"{API_BASE}/api/jobs/image", json={
                "prompts": [args["prompt"]],
                "aspect": args.get("aspect", "16:9"),
                "quality": args.get("quality", "2K"),
            })
            return r.text
        if name == "muse_generate_video":
            r = client.post(f"{API_BASE}/api/jobs/video", json={
                "prompts": [args["prompt"]],
                "aspect": args.get("aspect", "16:9"),
                "duration": args.get("duration", 5),
            })
            return r.text
        if name == "muse_run_skill_video":
            r = client.post(f"{API_BASE}/api/skill/run", json={
                "skill_id": args["skill_id"],
                "topic": args["topic"],
                "voice": args.get("voice", "vi-VN-HoaiMyNeural"),
                "num_scenes": args.get("num_scenes", 5),
            })
            return r.text
    return json.dumps({"error": f"Unknown tool: {name}"})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get("id")
        method = req.get("method")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "muse-studio-pro", "version": "1.0.0"},
                },
            }
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = req.get("params", {})
            try:
                text = _call_local_api(params.get("name", ""), params.get("arguments", {}))
            except Exception as e:
                text = json.dumps({"error": str(e)})
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": text}]},
            }
        else:
            if req_id is None:
                continue
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
