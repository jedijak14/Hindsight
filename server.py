#!/usr/bin/env python3
"""Hindsight local-first memory server. Uses only the Python standard library."""
from __future__ import annotations
import json, os, secrets, sqlite3, sys, threading, webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

APP_DIR = Path(os.environ.get("HINDSIGHT_HOME", Path.home() / ".hindsight")).expanduser()
DB_PATH = APP_DIR / "memory.sqlite3"
VAULT_DIR = Path(os.environ.get("HINDSIGHT_VAULT", Path.home() / "Hindsight Vault")).expanduser()
WEB_DIR = Path(__file__).resolve().parent / "web"
HOST = os.environ.get("HINDSIGHT_HOST", "127.0.0.1")
PORT = int(os.environ.get("HINDSIGHT_PORT", "8765"))
CORS_ORIGINS = {o.strip() for o in os.environ.get("HINDSIGHT_CORS_ORIGINS", "").split(",") if o.strip()}
TOKEN_FILE = APP_DIR / "api-token"


def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def connect():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, content TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'Note', tags TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
        confidence REAL NOT NULL DEFAULT 1.0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS memories_updated ON memories(updated_at DESC)")
    return db


def all_memories(q="", category=""):
    db = connect()
    sql = "SELECT * FROM memories WHERE 1=1"; args=[]
    if q:
        like = f"%{q}%"; sql += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ? OR category LIKE ?)"; args += [like]*4
    if category and category != "All": sql += " AND category=?"; args.append(category)
    sql += " ORDER BY updated_at DESC LIMIT 250"
    rows = [dict(r) for r in db.execute(sql, args).fetchall()]
    db.close(); return rows


def create_memory(data):
    title = str(data.get("title", "")).strip()
    content = str(data.get("content", "")).strip()
    if not title or not content: raise ValueError("Title and content are required.")
    category = str(data.get("category", "Note"))[:40]
    tags = data.get("tags", "")
    tags = ", ".join(str(t).strip() for t in tags if str(t).strip()) if isinstance(tags, list) else str(tags)[:500]
    source = str(data.get("source", "")).strip()[:500]
    try: confidence = max(0, min(1, float(data.get("confidence", 1))))
    except (TypeError, ValueError): confidence = 1.0
    stamp=now(); db=connect()
    cur=db.execute("INSERT INTO memories(title,content,category,tags,source,confidence,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(title,content,category,tags,source,confidence,stamp,stamp))
    row=dict(db.execute("SELECT * FROM memories WHERE id=?",(cur.lastrowid,)).fetchone()); db.commit(); db.close(); return row


class Handler(BaseHTTPRequestHandler):
    server_version = "HindsightLocal/0.1"
    def log_message(self, fmt, *args): print("[%s] %s" % (self.log_date_time_string(), fmt % args))
    def cors(self):
        origin=self.headers.get("Origin", "")
        if origin and origin in CORS_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin); self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
    def respond(self, status, data, content_type="application/json; charset=utf-8"):
        body=data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type",content_type); self.send_header("Content-Length",str(len(body))); self.cors(); self.end_headers(); self.wfile.write(body)
    def read_json(self):
        n=int(self.headers.get("Content-Length", "0"))
        if n > 12_000_000: raise ValueError("Request too large.")
        return json.loads(self.rfile.read(n) or b"{}")
    def authorized(self):
        origin=self.headers.get("Origin", "")
        # Local app is frictionless on loopback. Network access is opt-in and bearer-token protected.
        if HOST in ("127.0.0.1", "localhost", "::1") and not CORS_ORIGINS: return True
        token=os.environ.get("HINDSIGHT_API_TOKEN", "")
        if not token:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            if not TOKEN_FILE.exists(): TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
            token=TOKEN_FILE.read_text(encoding="utf-8").strip()
        return (not origin or origin in CORS_ORIGINS) and secrets.compare_digest(self.headers.get("Authorization", "").removeprefix("Bearer "), token)
    def do_OPTIONS(self):
        if self.headers.get("Origin", "") not in CORS_ORIGINS: return self.respond(403,{"error":"Origin not allowed"})
        self.send_response(204); self.cors(); self.send_header("Content-Length","0"); self.end_headers()
    def do_GET(self):
        parsed=urlparse(self.path); path=parsed.path
        if path.startswith("/api/") and not self.authorized(): return self.respond(401,{"error":"Unauthorized. Configure the API token and allowed origin."})
        if path == "/api/status":
            db=connect(); count=db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]; db.close()
            VAULT_DIR.mkdir(parents=True,exist_ok=True)
            notes=sum(1 for _ in VAULT_DIR.rglob("*.md"))
            return self.respond(200,{"ok":True,"app":"Hindsight","version":"0.1.0","memory_count":count,"vault_count":notes,"vault_path":str(VAULT_DIR),"database_path":str(DB_PATH),"network_enabled":HOST not in ("127.0.0.1","localhost","::1") or bool(CORS_ORIGINS)})
        if path == "/api/memories":
            qs=parse_qs(parsed.query); return self.respond(200,{"memories":all_memories(qs.get("q",[""])[0],qs.get("category",[""])[0])})
        if path == "/api/vault/note":
            rel=parse_qs(parsed.query).get("path",[""])[0]
            try:
                target=(VAULT_DIR/rel).resolve(); target.relative_to(VAULT_DIR.resolve())
            except (ValueError,OSError): return self.respond(400,{"error":"Invalid vault path"})
            if not rel or target.suffix.lower() != ".md" or not target.is_file(): return self.respond(404,{"error":"Markdown note not found"})
            try: return self.respond(200,{"path":target.relative_to(VAULT_DIR.resolve()).as_posix(),"content":target.read_text(encoding="utf-8")[:200000]})
            except (OSError,UnicodeError): return self.respond(400,{"error":"Could not read Markdown note"})
        if path == "/api/vault/search":
            query=parse_qs(parsed.query).get("q",[""])[0].strip().lower(); results=[]
            if query:
                VAULT_DIR.mkdir(parents=True,exist_ok=True)
                for f in VAULT_DIR.rglob("*.md"):
                    try:
                        text=f.read_text(encoding="utf-8"); at=text.lower().find(query)
                        if at >= 0:
                            lo=max(0,at-180); hi=min(len(text),at+len(query)+240)
                            results.append({"path":f.relative_to(VAULT_DIR).as_posix(),"excerpt":text[lo:hi]})
                            if len(results)>=50: break
                    except (OSError,UnicodeError): pass
            return self.respond(200,{"results":results})
        if path == "/api/vault":
            VAULT_DIR.mkdir(parents=True,exist_ok=True); files=[]
            for f in sorted(VAULT_DIR.rglob("*.md"), key=lambda p:p.stat().st_mtime, reverse=True)[:200]:
                try:
                    text=f.read_text(encoding="utf-8")
                    first=text.splitlines()[0].strip() if text.splitlines() else ""
                    title=first[2:].strip() if first.startswith("# ") else f.stem.replace("-"," ")
                    files.append({"path":f.relative_to(VAULT_DIR).as_posix(),"title":title,"updated_at":datetime.fromtimestamp(f.stat().st_mtime,timezone.utc).isoformat(timespec="seconds"),"preview":text[:240]})
                except (OSError,UnicodeError): pass
            return self.respond(200,{"vault_path":str(VAULT_DIR),"files":files})
        if path == "/api/sync/export":
            db=connect(); memories=[dict(r) for r in db.execute("SELECT * FROM memories ORDER BY updated_at DESC LIMIT 5000").fetchall()]; db.close()
            notes=[]
            for f in sorted(VAULT_DIR.rglob("*.md"))[:500]:
                try: notes.append({"path":f.relative_to(VAULT_DIR).as_posix(),"content":f.read_text(encoding="utf-8")[:200000]})
                except (OSError,UnicodeError): pass
            return self.respond(200,{"version":1,"exported_at":now(),"memories":memories,"notes":notes})
        if path == "/api/export": return self.respond(200,{"exported_at":now(),"memories":all_memories()})
        if path == "/" or path.startswith("/assets/") or path == "/favicon.ico":
            target=WEB_DIR / ("index.html" if path == "/" else path.lstrip("/"))
            if not target.is_file() or WEB_DIR not in target.resolve().parents and target.resolve()!=WEB_DIR.resolve(): return self.respond(404,{"error":"Not found"})
            typ="text/html; charset=utf-8" if target.suffix==".html" else "text/css; charset=utf-8" if target.suffix==".css" else "application/javascript; charset=utf-8" if target.suffix==".js" else "application/octet-stream"
            return self.respond(200,target.read_bytes(),typ)
        return self.respond(404,{"error":"Not found"})
    def do_POST(self):
        if not self.authorized(): return self.respond(401,{"error":"Unauthorized"})
        try: data=self.read_json()
        except Exception as e: return self.respond(400,{"error":str(e)})
        if self.path == "/api/sync/import":
            memories=data.get("memories",[]); notes=data.get("notes",[])
            if not isinstance(memories,list) or not isinstance(notes,list) or len(memories)>5000 or len(notes)>500:
                return self.respond(400,{"error":"Invalid sync snapshot or item limit exceeded."})
            added_memories=added_notes=0
            for item in memories:
                if not isinstance(item,dict): continue
                title=str(item.get("title","" )).strip(); content=str(item.get("content","" )).strip(); category=str(item.get("category","Note"))[:40]
                if not title or not content or len(content)>200000: continue
                db=connect(); exists=db.execute("SELECT 1 FROM memories WHERE title=? AND content=? AND category=? LIMIT 1",(title,content,category)).fetchone(); db.close()
                if not exists:
                    try: create_memory(item); added_memories+=1
                    except ValueError: pass
            VAULT_DIR.mkdir(parents=True,exist_ok=True)
            for item in notes:
                if not isinstance(item,dict): continue
                rel=str(item.get("path","" )).replace("\\","/"); content=str(item.get("content",""))
                try:
                    if not rel or len(content)>200000: continue
                    target=(VAULT_DIR/rel).resolve(); target.relative_to(VAULT_DIR.resolve())
                except (ValueError,OSError): continue
                if target.suffix.lower()!=".md": continue
                target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists():
                    try:
                        if target.read_text(encoding="utf-8")==content: continue
                    except (OSError,UnicodeError): continue
                    base=target.stem; n=2
                    while target.exists(): target=target.with_name(f"{base}-sync-{n}.md"); n+=1
                target.write_text(content,encoding="utf-8"); added_notes+=1
            return self.respond(200,{"memories_added":added_memories,"notes_added":added_notes})
        if self.path == "/api/memories":
            try: return self.respond(201,{"memory":create_memory(data)})
            except ValueError as e: return self.respond(400,{"error":str(e)})
        if self.path == "/api/vault":
            title=str(data.get("title", "")).strip(); content=str(data.get("content", "")).strip()
            if not title or not content: return self.respond(400,{"error":"Title and content are required."})
            safe="".join(c for c in title if c.isalnum() or c in " -_").strip().replace(" ","-")[:100] or "note"
            VAULT_DIR.mkdir(parents=True,exist_ok=True); dest=VAULT_DIR/(safe+".md"); suffix=2
            while dest.exists(): dest=VAULT_DIR/(safe+f"-{suffix}.md"); suffix+=1
            dest.write_text(f"# {title}\n\n{content}\n",encoding="utf-8")
            return self.respond(201,{"path":dest.name,"title":title})
        return self.respond(404,{"error":"Not found"})
    def do_DELETE(self):
        if not self.authorized(): return self.respond(401,{"error":"Unauthorized"})
        if self.path.startswith("/api/memories/"):
            try: ident=int(self.path.rsplit("/",1)[1])
            except ValueError: return self.respond(400,{"error":"Invalid id"})
            db=connect(); cur=db.execute("DELETE FROM memories WHERE id=?",(ident,)); db.commit(); db.close()
            return self.respond(200,{"deleted":cur.rowcount>0})
        return self.respond(404,{"error":"Not found"})


def main():
    connect().close(); VAULT_DIR.mkdir(parents=True,exist_ok=True)
    httpd=ThreadingHTTPServer((HOST,PORT),Handler)
    print(f"\n  Hindsight is ready at http://127.0.0.1:{PORT}")
    print(f"  Memory database: {DB_PATH}\n  Markdown vault:  {VAULT_DIR}")
    if HOST not in ("127.0.0.1","localhost","::1") or CORS_ORIGINS:
        print(f"  Network mode enabled. Allowed web origins: {', '.join(sorted(CORS_ORIGINS)) or '(none)'}")
        print(f"  API token file: {TOKEN_FILE} (keep it private)")
    print("  Press Ctrl+C to stop.\n")
    if os.environ.get("HINDSIGHT_OPEN_BROWSER", "1") == "1": threading.Timer(.6,lambda:webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    try: httpd.serve_forever()
    except KeyboardInterrupt: print("\nStopping Hindsight...")
    finally: httpd.server_close()

if __name__ == "__main__": main()
