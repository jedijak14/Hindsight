import json, tempfile, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
import server

class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old_app,self.old_vault,self.old_db=server.APP_DIR,server.VAULT_DIR,server.DB_PATH
        server.APP_DIR=Path(self.temp.name)/"app"
        server.DB_PATH=server.APP_DIR/"memory.sqlite3"
        server.VAULT_DIR=Path(self.temp.name)/"vault"
        self.httpd=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        self.thread=threading.Thread(target=self.httpd.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.httpd.server_port}"
    def tearDown(self):
        self.httpd.shutdown();self.httpd.server_close();self.thread.join(timeout=2)
        server.APP_DIR,server.VAULT_DIR,server.DB_PATH=self.old_app,self.old_vault,self.old_db
        self.temp.cleanup()
    def request(self,path,body=None,method=None):
        data=json.dumps(body).encode() if body is not None else None
        req=Request(self.base+path,data=data,method=method or ("POST" if data else "GET"),headers={"Content-Type":"application/json"})
        with urlopen(req) as response:return response.status,json.loads(response.read())
    def test_create_search_delete_memory(self):
        status,result=self.request("/api/memories",{"title":"Writing preference","content":"Keep updates concise","category":"Preference","tags":"writing, work"})
        self.assertEqual(status,201); ident=result["memory"]["id"]
        _,found=self.request("/api/memories?q=concise")
        self.assertEqual(len(found["memories"]),1)
        _,status=self.request("/api/status")
        self.assertEqual(status["memory_count"],1)
        _,deleted=self.request(f"/api/memories/{ident}",method="DELETE")
        self.assertTrue(deleted["deleted"])
    def test_vault_writes_plain_markdown(self):
        status,result=self.request("/api/vault",{"title":"Project notes","content":"Keep the source of truth here."})
        self.assertEqual(status,201)
        note=(server.VAULT_DIR/result["path"]).read_text(encoding="utf-8")
        self.assertIn("# Project notes",note)
        self.assertIn("source of truth",note)
        _,listing=self.request("/api/vault")
        self.assertEqual(listing["files"][0]["title"],"Project notes")
        _,read=self.request("/api/vault/note?path="+quote(result["path"]))
        self.assertIn("source of truth",read["content"])
        _,search=self.request("/api/vault/search?q=truth")
        self.assertEqual(search["results"][0]["path"],result["path"])
    def test_vault_reader_rejects_path_traversal(self):
        try:self.request("/api/vault/note?path="+quote("../private.md"))
        except Exception as e:self.assertEqual(e.code,400)
        else:self.fail("Expected path traversal to be rejected")
    def test_encrypted_sync_import_merges_and_blocks_traversal(self):
        snapshot={"version":1,"memories":[{"title":"Sync fact","content":"Stored only after decrypting","category":"Note"}],"notes":[{"path":"folder/guide.md","content":"# Guide\\n\\nLocal note."},{"path":"../escape.md","content":"outside vault"}]}
        _,first=self.request("/api/sync/import",snapshot)
        self.assertEqual(first,{"memories_added":1,"notes_added":1})
        _,again=self.request("/api/sync/import",snapshot)
        self.assertEqual(again,{"memories_added":0,"notes_added":0})
        self.assertFalse((Path(self.temp.name)/"escape.md").exists())
        _,exported=self.request("/api/sync/export")
        self.assertEqual(len(exported["memories"]),1)
        self.assertEqual(exported["notes"][0]["path"],"folder/guide.md")
    def test_validation_rejects_blank_memory(self):
        req=Request(self.base+"/api/memories",data=b'{"title":"","content":"no"}',method="POST",headers={"Content-Type":"application/json"})
        try:urlopen(req)
        except Exception as e:self.assertEqual(e.code,400)
        else:self.fail("Expected request validation error")

if __name__=="__main__":unittest.main()
