"""One private stdio tool. The owning server, never the model, selects the page."""
import json
import socket
import sys


def rpc(request, endpoint):
    method = request.get("method")
    if method == "initialize":
        return {"protocolVersion": request["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "assigned-form", "version": "1"}}
    if method == "tools/list":
        return {"tools": [{
            "name": "form",
            "description": ("Operate only your assigned form. open first. inspect lists controls. "
                            "fill takes fields mapping control numbers to approved answer keys. "
                            "upload takes control and document. validate before submit. "
                            "prepare applies all mapped answers and uploads then validates without submission. submit takes control then verify or park."),
            "inputSchema": {"type": "object", "required": ["action"],
                            "additionalProperties": False, "properties": {
                "action": {"type": "string", "enum": ["open", "inspect", "fill", "upload",
                                                       "validate", "submit", "verify", "park", "next", "context", "prepare"]},
                "fields": {"type": "object", "additionalProperties": {"type": "string"}},
                "control": {"type": "integer"}, "document": {"type": "string"},
                "reason": {"type": "string"}}}}]}
    if method == "tools/call" and request["params"]["name"] == "form":
        with socket.socket(socket.AF_UNIX) as pipe:
            pipe.connect(endpoint)
            pipe.sendall(json.dumps(request["params"]["arguments"]).encode() + b"\n")
            response = pipe.makefile().readline()
        return {"content": [{"type": "text", "text": response or "Disconnected. Stop."}]}
    return {}


if __name__ == "__main__":
    for raw in sys.stdin:
        request = json.loads(raw)
        if "id" in request:
            try:
                result = rpc(request, sys.argv[1])
            except Exception:
                result = {"isError": True, "content": [{"type": "text", "text": "Disconnected. Stop."}]}
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
