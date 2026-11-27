import sys, tempfile, unittest, sqlite3, subprocess, time, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import launcher as L

class Tests(unittest.TestCase):
    def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_db_name(self):
        self.assertTrue(L.valid_db('VixLegenDB')); self.assertFalse(L.valid_db('db; DROP DATABASE db')); self.assertFalse(L.valid_db(''))
    def test_sql_merge(self):
        s=L.SQL.read_text(); self.assertEqual(s.count('CREATE TABLE IF NOT EXISTS'),4)
        self.assertEqual([s.index('CREATE TABLE IF NOT EXISTS '+t) for t in ('chat_ia_conversa','chat_ia_turno','chat_ia_anexo','chat_ia_processo')],sorted(s.index('CREATE TABLE IF NOT EXISTS '+t) for t in L.TABLES))
        self.assertNotIn('DROP TABLE',s.upper()); self.assertNotIn('DROP DATABASE',s.upper())
        self.assertEqual(s.count('ON DELETE CASCADE'),3)
    def test_static(self):
        (self.root/'index.html').write_text('ok'); (self.root/'assets').mkdir(); (self.root/'assets/a.css').write_text('body{}'); (self.root/'.env').write_text('secret'); (self.root/'secret.sql').write_text('secret'); (self.root/'backup-test').mkdir(); (self.root/'backup-test/a.js').write_text('secret')
        self.assertEqual(L.safe_static(self.root,'/'),self.root/'index.html'); self.assertEqual(L.safe_static(self.root,'/assets/a.css?v=1'),self.root/'assets/a.css')
        for x in ('/.env','/secret.sql','/assets/../index.html','/%2e%2e/index.html','/assets%5cindex.html','/backup-test/a.js','/assets/','/notfound.js'):
            self.assertIsNone(L.safe_static(self.root,x),x)
    def make_index(self):
        p=self.root/'source.sqlite3'; con=sqlite3.connect(p); con.execute('CREATE TABLE units (id integer)'); con.execute('INSERT INTO units VALUES (1)'); con.commit(); con.close(); return p
    def test_sqlite_backup(self):
        p=self.make_index(); dest=self.root/'backup/data/juridico_v43.sqlite3'; L.copy_sqlite(p,dest); self.assertTrue(L.sqlite_ready(dest)); self.assertTrue(L.sqlite_ready(p))
    def test_sqlite_missing(self): self.assertFalse(L.sqlite_ready(self.root/'missing.sqlite3')); self.assertFalse((self.root/'missing.sqlite3').exists())
    def test_restore_refuses_existing_index(self):
        e=L.Engine(lambda *a:None); e.assert_idle=MagicMock(); e.mysql_up=MagicMock(); e.query=MagicMock(); e.sqlite=self.make_index(); folder=self.root/'backup'; folder.mkdir(); (folder/'COMPLETO.txt').write_text('ok'); (folder/'VixLegenDB.sql').write_text('trusted'); L.copy_sqlite(e.sqlite,folder/'data/juridico_v43.sqlite3')
        with self.assertRaisesRegex(RuntimeError,'Ja existe'): e.restore(folder)
        e.query.assert_not_called()
    def test_restore_refuses_nonempty_database(self):
        e=L.Engine(lambda *a:None); e.assert_idle=MagicMock(); e.mysql_up=MagicMock(); e.query=MagicMock(); e.tables=MagicMock(return_value={'usuarios'}); e.c={'db':'Test'}; e.sqlite=self.root/'new/data/juridico_v43.sqlite3'; folder=self.root/'backup'; folder.mkdir(); (folder/'COMPLETO.txt').write_text('ok'); (folder/'VixLegenDB.sql').write_text('trusted'); L.copy_sqlite(self.make_index(),folder/'data/juridico_v43.sqlite3')
        with self.assertRaisesRegex(RuntimeError,'ja possui'): e.restore(folder)
        self.assertEqual(e.query.call_count,1); self.assertFalse(e.sqlite.exists())
    def test_busy_ports(self):
        e=L.Engine(lambda *a:None)
        with patch.object(L,'open_port',side_effect=lambda p:p==8080):
            with self.assertRaisesRegex(RuntimeError,'Feche'): e.assert_idle()
    def test_base_schema(self):
        e=L.Engine(lambda *a:None); e.tables=MagicMock(return_value={'usuarios'})
        with self.assertRaisesRegex(RuntimeError,'Banco original ausente'): e.base_check()
        e.tables.return_value=L.BASE_TABLES|L.TABLES; self.assertTrue(L.TABLES<=e.base_check())
    def test_static_server_real(self):
        if L.open_port(5500): self.skipTest('port used')
        (self.root/'index.html').write_text('VixLegen'); (self.root/'.env').write_text('secret'); (self.root/'file.sql').write_text('secret')
        p=subprocess.Popen([sys.executable,L.__file__,'--serve',str(self.root)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(40):
                if L.open_port(5500):break
                time.sleep(.1)
            self.assertEqual(L.request('http://127.0.0.1:5500/'),(200,b'VixLegen'))
            self.assertEqual(L.request('http://127.0.0.1:5500/.env')[0],404)
            self.assertEqual(L.request('http://127.0.0.1:5500/file.sql')[0],404)
        finally:p.terminate();p.wait(timeout=5)
if __name__=='__main__':unittest.main(verbosity=2)
