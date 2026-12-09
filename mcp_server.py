#!/usr/bin/env python3
"""Minimal stdio MCP bridge for Hindsight. Add this command to an MCP client config."""
import json, sys
from server import all_memories, create_memory, VAULT_DIR

TOOLS = [
 {"name":"search_memory","description":"Search short, high-signal facts in the local Hindsight memory map.","inputSchema":{"type":"object","properties":{"query":{"type":"string"},"category":{"type":"string"}},"required":["query"]}},
 {"name":"remember","description":"Save a concise fact to the local Hindsight memory map.","inputSchema":{"type":"object","properties":{"title":{"type":"string"},"content":{"type":"string"},"category":{"type":"string"},"tags":{"type":"string"},"source":{"type":"string"}},"required":["title","content"]}},
 {"name":"list_vault_notes","description":"List Markdown note paths in the local deep knowledge vault.","inputSchema":{"type":"object","properties":{}}},
 {"name":"search_vault","description":"Search the contents of local Markdown notes and return matching excerpts.","inputSchema":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}},
 {"name":"read_vault_note","description":"Read a Markdown note by its relative path within the local vault.","inputSchema":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}
]

def reply(msg): sys.stdout.write(json.dumps(msg,ensure_ascii=False)+"\n"); sys.stdout.flush()
def tool_result(text, error=False): return {"content":[{"type":"text","text":text}],"isError":error}
def handle(m):
    method=m.get("method"); ident=m.get("id")
    if method == "initialize":
        return {"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"hindsight-local","version":"0.1.0"}}
    if method == "ping": return {}
    if method == "tools/list": return {"tools":TOOLS}
    if method == "tools/call":
        p=m.get("params",{}); name=p.get("name"); a=p.get("arguments",{})
        if name == "search_memory":
            rows=all_memories(a.get("query",""),a.get("category",""))
            return tool_result(json.dumps(rows[:20],ensure_ascii=False,indent=2))
        if name == "remember":
            try: row=create_memory(a); return tool_result("Saved memory #{}: {}".format(row['id'],row['title']))
            except Exception as e: return tool_result(str(e),True)
        if name == "list_vault_notes":
            VAULT_DIR.mkdir(parents=True,exist_ok=True)
            paths=[str(p.relative_to(VAULT_DIR)) for p in sorted(VAULT_DIR.rglob("*.md"))[:300]]
            return tool_result("Vault: {}\n{}".format(VAULT_DIR,"\n".join(paths) or "(empty)"))
        if name == "search_vault":
            query=str(a.get("query","")).strip().lower(); matches=[]
            if query:
                VAULT_DIR.mkdir(parents=True,exist_ok=True)
                for path in VAULT_DIR.rglob("*.md"):
                    try:
                        text=path.read_text(encoding="utf-8"); pos=text.lower().find(query)
                        if pos >= 0: matches.append({"path":path.relative_to(VAULT_DIR).as_posix(),"excerpt":text[max(0,pos-180):pos+len(query)+240]})
                        if len(matches)>=50: break
                    except (OSError,UnicodeError): pass
            return tool_result(json.dumps(matches,ensure_ascii=False,indent=2))
        if name == "read_vault_note":
            rel=str(a.get("path","")); root=VAULT_DIR.resolve()
            try: path=(VAULT_DIR/rel).resolve(); path.relative_to(root)
            except (ValueError,OSError): return tool_result("Invalid vault path",True)
            if not rel or path.suffix.lower() != ".md" or not path.is_file(): return tool_result("Markdown note not found",True)
            return tool_result(path.read_text(encoding="utf-8")[:200000])
        return tool_result("Unknown tool: "+str(name),True)
    return None

def main():
    for line in sys.stdin:
        try:
            msg=json.loads(line); result=handle(msg)
            if msg.get("id") is not None:
                response={"jsonrpc":"2.0","id":msg["id"]}
                if result is None: response["error"]={"code":-32601,"message":"Method not found"}
                else: response["result"]=result
                reply(response)
        except Exception as e:
            sys.stderr.write("MCP bridge error: {}\n".format(e))
            try: reply({"jsonrpc":"2.0","id":msg.get("id"),"error":{"code":-32603,"message":str(e)}})
            except Exception: pass
if __name__ == "__main__": main()
