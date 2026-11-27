"""VixLegen local launcher. Python 3.11+, Windows; no third-party UI deps."""
from __future__ import annotations
import datetime, http.server, json, os, pathlib, queue, re, secrets, shutil, socket, sqlite3, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser
from pathlib import Path
from contextlib import closing
ROOT = Path(__file__).resolve().parent
CFG = ROOT / 'config-local.json'
SQL = ROOT / 'SQL' / 'IA-completo.sql'
FULL_SQL = ROOT / 'SQL' / 'VixLegenDB.sql'
FULL_MARKER = '-- INICIO ESTRUTURA V8\n'
MODELS = ('qwen2.5:7b', 'nomic-embed-text-v2-moe:latest')
TABLES = {'chat_ia_conversa','chat_ia_turno','chat_ia_anexo','chat_ia_processo'}
BASE_TABLES = {'categoria', 'empresas', 'processos_juridicos', 'tarefas', 'movimentacao_processual', 'ia', 'usuarios', 'clientes', 'notificacao', 'partes_envolvidas', 'classificacoes_processo', 'categorias_documento', 'colaboradores', 'documentos_juridicos'}
CHAT_COLUMNS = {
    'chat_ia_conversa': {'id','usuario_id','empresa_id','titulo','criada_em','atualizada_em'},
    'chat_ia_turno': {'id','conversa_id','pergunta','resposta_json','em_memoria','criada_em'},
    'chat_ia_anexo': {'conversa_id','id','arquivo','documento_json','caracteres','trechos','criado_em'},
    'chat_ia_processo': {'conversa_id','processo_id'},
}
PORTS = {'MySQL':3306,'Ollama':11434,'IA':8000,'Backend':8080,'Frontend':5500}
STATIC = {'.html','.htm','.css','.js','.mjs','.json','.png','.jpg','.jpeg','.svg','.ico','.webp','.gif','.woff','.woff2','.ttf','.otf','.avif','.mp4','.webm','.pdf','.txt','.map'}
NO_WINDOW = getattr(subprocess,'CREATE_NO_WINDOW',0)

def open_port(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=.3): return True
    except OSError: return False

def request(url, headers=None):
    # Never use an HTTP proxy for local services.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(url, headers=headers or {}),timeout=3) as r: return r.status, r.read(1024*1024)
    except urllib.error.HTTPError as e: return e.code,b''
    except (OSError,urllib.error.URLError): return 0,b''

def valid_db(name): return bool(re.fullmatch(r'[A-Za-z0-9_]{1,64}',name))

def safe_static(root, url):
    # Limit the static server to actual public assets; no listings or hidden files.
    parts=urllib.parse.unquote(urllib.parse.urlsplit(url).path).split('/')
    if any(p in ('.','..') or p.startswith('.') or '\\' in p or ':' in p or p.lower().startswith(('backup','config-local','instalar-','logs','data','uploads')) for p in parts if p): return None
    rel='/'.join(p for p in parts if p) or 'index.html'
    root=Path(root).resolve(); target=(root/rel).resolve()
    if not target.is_relative_to(root) or target.suffix.lower() not in STATIC or not target.is_file(): return None
    return target

def serve(folder):
    root=Path(folder).resolve()
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self,*a,**kw): super().__init__(*a,directory=str(root),**kw)
        def send_head(self):
            p=safe_static(root,self.path)
            if p is None: self.send_error(404); return None
            return super().send_head()
        def list_directory(self,path): self.send_error(404); return None
        def end_headers(self):
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); super().end_headers()
        def log_message(self,*a): pass
    with http.server.ThreadingHTTPServer(('127.0.0.1',5500),Handler) as srv: srv.serve_forever()

def load_config():
    try: return json.loads(CFG.read_text(encoding='utf-8'))
    except (OSError,ValueError): return {}

def default_config():
    c=load_config(); home=Path.home(); base=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))
    mysql=next(iter(sorted(base.glob('MySQL/MySQL Server */bin/mysql.exe'),reverse=True)),None)
    java_home=os.environ.get('JAVA_HOME',''); java=shutil.which('java') or ''
    if java_home and (Path(java_home)/'bin/java.exe').exists(): java=str(Path(java_home)/'bin/java.exe')
    ollama=shutil.which('ollama') or str(Path(os.environ.get('LOCALAPPDATA',''))/'Programs/Ollama/ollama.exe')
    ia=ROOT/'IA' if (ROOT/'IA/app/api_v5.py').exists() else home/'Documents/Ollama/rag-juridico-ollama'
    defaults={'frontend':str(ROOT/'Frontend'),'backend':str(ROOT/'Backend'),'ia':str(ia),'python':'','java':java,'maven':'','mysql':str(mysql or shutil.which('mysql') or ''),'ollama':ollama,'db':'VixLegenDB','user':'root','service':'MySQL80'}
    return {**defaults,**{k:v for k,v in c.items() if k in defaults}}

def detect_maven():
    # Installed Maven or Maven bundled with IntelliJ (including Toolbox layouts).
    for key in ('MAVEN_HOME','M2_HOME'):
        home=os.environ.get(key)
        if home:
            candidate=Path(home)/'bin/mvn.cmd'
            if candidate.is_file(): return str(candidate)
    path=shutil.which('mvn.cmd')
    if path and Path(path).is_file(): return path
    roots=[Path(os.environ.get(k, r'C:\Program Files'))/'JetBrains' for k in ('ProgramFiles','ProgramFiles(x86)')]
    local=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData/Local')))
    roots.extend([local/'Programs',local/'JetBrains/Toolbox/apps'])
    patterns=('*/plugins/maven/lib/maven3/bin/mvn.cmd','*/*/plugins/maven/lib/maven3/bin/mvn.cmd','*/*/*/plugins/maven/lib/maven3/bin/mvn.cmd','*/*/*/*/plugins/maven/lib/maven3/bin/mvn.cmd')
    for root in roots:
        if not root.is_dir(): continue
        for pattern in patterns:
            for candidate in sorted(root.glob(pattern),reverse=True):
                if candidate.is_file(): return str(candidate)
    return ''

def resolve_maven(backend, selected=''):
    if selected:
        p=Path(selected)
        if p.name.lower()!='mvn.cmd' or not p.is_file():
            raise RuntimeError('Selecione um mvn.cmd valido no campo Maven.')
        return p.resolve()
    wrapper=Path(backend)/'mvnw.cmd'
    properties=Path(backend)/'.mvn/wrapper/maven-wrapper.properties'
    if wrapper.is_file() and properties.is_file():
        try:
            if re.search(r'^\s*distributionUrl\s*=\s*\S',properties.read_text(encoding='utf-8-sig'),re.M): return wrapper.resolve()
        except (OSError,UnicodeError): pass
    installed=detect_maven()
    if installed: return Path(installed).resolve()
    raise RuntimeError('Maven Wrapper incompleto ou ausente. Selecione o mvn.cmd do IntelliJ no campo Maven (plugins/maven/lib/maven3/bin).')

def maven_command(path):
    # cmd.exe parses its own quoting; pass one command line to preserve spaces.
    executable=str(path)
    if any(c in executable for c in ('%','"','\r','\n')):
        raise RuntimeError('Caminho do Maven contem caracteres nao suportados; selecione outra instalacao.')
    return f'cmd.exe /d /v:off /s /c ""{executable}" -DskipTests package"'

def validate_jwt_secret(value):
    if not isinstance(value,str) or len(value.encode('utf-8'))<32 or not value.strip() or '\x00' in value:
        raise RuntimeError('JWT_SECRET existente invalido: configure uma chave segura com pelo menos 32 bytes. Nenhuma chave foi sobrescrita.')
    return value

def registry_jwt_secret():
    # Read the saved user/system environment too, in case Explorer has an older snapshot.
    # New secrets live in the current user's VixLegen registry key, never in project files.
    if os.name!='nt':
        raise RuntimeError('Configure JWT_SECRET no ambiente para executar fora do Windows.')
    import winreg
    local_path=r'Software\VixLegen\Launcher'
    for hive,path in ((winreg.HKEY_CURRENT_USER,'Environment'),
                      (winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
                      (winreg.HKEY_CURRENT_USER,local_path)):
        try:
            with winreg.OpenKey(hive,path,0,winreg.KEY_READ) as key:
                value,kind=winreg.QueryValueEx(key,'JWT_SECRET')
                if kind==winreg.REG_EXPAND_SZ: value=winreg.ExpandEnvironmentStrings(value)
                return validate_jwt_secret(value)
        except FileNotFoundError:
            continue
    value=secrets.token_hex(32)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,local_path,0,winreg.KEY_QUERY_VALUE|winreg.KEY_SET_VALUE) as key:
        # Reuse a key already created by another launcher instance if present.
        try: existing,_=winreg.QueryValueEx(key,'JWT_SECRET')
        except FileNotFoundError:
            winreg.SetValueEx(key,'JWT_SECRET',0,winreg.REG_SZ,value)
            return value
        return validate_jwt_secret(existing)

def resolve_jwt_secret():
    if 'JWT_SECRET' in os.environ:
        return validate_jwt_secret(os.environ['JWT_SECRET'])
    return registry_jwt_secret()

def console_python():
    p=Path(sys.executable)
    return p.with_name('python.exe') if p.name.lower()=='pythonw.exe' and p.with_name('python.exe').is_file() else p

def choose_python(ia, specified=''):
    if specified: return Path(specified)
    for p in (ia/'.venv/Scripts/python.exe',ia.parent/'.venv/Scripts/python.exe'):
        if p.is_file(): return p
    return ia/'.venv/Scripts/python.exe'

def copy_sqlite(source, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as a, closing(sqlite3.connect(dest)) as b:
        a.backup(b)
        if b.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise RuntimeError('Backup SQLite inconsistente.')

def sqlite_ready(path):
    if not path.is_file(): return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as con:
            return con.execute('PRAGMA quick_check').fetchone()[0]=='ok' and con.execute('SELECT COUNT(*) FROM units').fetchone()[0]>0
    except sqlite3.Error: return False

class Engine:
    def __init__(self,emit):
        self.emit=emit; self.children={}; self.c={}; self.password=''; self.key=os.environ.get('RAG_API_KEY') or secrets.token_urlsafe(48)
        self.logs=ROOT/'Logs'; self.logs.mkdir(exist_ok=True)
    def log(self,msg): self.emit('log',msg)
    def configure(self,c,password):
        self.c=c; self.password=password
        if not valid_db(c['db']): raise RuntimeError('Nome do banco invalido (letras, numeros e _).')
        for field, marker in [('frontend','index.html'),('backend','pom.xml'),('ia','app/api_v5.py')]:
            if not (Path(c[field])/marker).is_file(): raise RuntimeError(f'Confira a pasta {field}: {marker} nao encontrado.')
        for k in ('java','mysql','ollama'):
            if not Path(c[k]).is_file(): raise RuntimeError(f'Selecione o executavel {k}.')
        front=Path(c['frontend']); ia=Path(c['ia']); back=Path(c['backend'])
        if not (front/'chat-v7.js').is_file() or not (ia/'app/processos_v73.py').is_file() or not list(back.glob('src/main/java/**/RagSseReader.java')):
            raise RuntimeError('Selecione os projetos ja atualizados para a V7.4.')
        if 'options.v74Stream === true' not in (front/'integration.js').read_text(encoding='utf-8-sig'):
            raise RuntimeError('Frontend V7.4 ainda nao preparado: use o instalador V7.4 antes do launcher.')
        self.ia=ia; self.front=front; self.back=back; self.py=choose_python(ia,c['python']); self.sqlite=ia/'data/juridico_v43.sqlite3'
        self.env={**os.environ,'JWT_SECRET':resolve_jwt_secret(),'RAG_API_KEY':self.key,'DB_NAME':c['db'],'SPRING_DATASOURCE_USERNAME':c['user'],'SPRING_DATASOURCE_PASSWORD':password,'SPRING_DATASOURCE_URL':f"jdbc:mysql://127.0.0.1:3306/{c['db']}?useSSL=false&serverTimezone=UTC",'SERVER_ADDRESS':'127.0.0.1','SERVER_PORT':'8080','FRONTEND_ORIGINS':'http://localhost:5500,http://127.0.0.1:5500','RAG_URL':'http://127.0.0.1:8000','OLLAMA_HOST':'127.0.0.1:11434','JAVA_HOME':str(Path(c['java']).parent.parent),'PYTHONUTF8':'1','PYTHONUNBUFFERED':'1'}
        # DB secrets are needed only by Java and mysql tools, not by the other children.
        self.public_env={k:v for k,v in self.env.items() if k.upper() not in ('SPRING_DATASOURCE_PASSWORD','MYSQL_PWD','JWT_SECRET','RAG_API_KEY')}
        self.ia_env={**self.public_env,'RAG_API_KEY':self.key}
    def execute(self,args,*,cwd=None,env=None,label='comando',timeout=1800,input_data=None,stdout_path=None):
        self.log(label+'...'); log=self.logs/(label.replace(' ','_')+'.log')
        with log.open('ab') as err:
            out=stdout_path.open('wb') if stdout_path else err
            try:
                p=subprocess.run(args if isinstance(args,str) else [str(x) for x in args],cwd=cwd,env=env or self.public_env,input=input_data,stdout=out,stderr=err,timeout=timeout,creationflags=NO_WINDOW)
            finally:
                if stdout_path: out.close()
        if p.returncode: raise RuntimeError(f'{label} falhou (codigo {p.returncode}). Consulte Logs.')
    def mysql_args(self, exe=None):
        return [exe or self.c['mysql'],'--protocol=TCP','--host=127.0.0.1','--port=3306','--user='+self.c['user'],'--default-character-set=utf8mb4']
    def mysql_env(self): return {**self.public_env,'MYSQL_PWD':self.password}
    def query(self,sql,db=True):
        args=self.mysql_args()+['--batch','--skip-column-names']+(['--database='+self.c['db']] if db else [])
        p=subprocess.run(args,input=sql.encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=self.mysql_env(),timeout=30,creationflags=NO_WINDOW)
        if p.returncode: raise RuntimeError('MySQL recusou a conexao ou a consulta. Confira usuario, senha, schema e permissoes.')
        return p.stdout.decode('utf-8',errors='replace').strip()
    def wait(self,label,check,timeout=90):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            if label in self.children and self.children[label].poll() is not None: raise RuntimeError(f'{label} encerrou. Consulte Logs.')
            if check(): self.emit('status',(label,'Pronto')); return
            time.sleep(.5)
        raise RuntimeError(f'{label} nao respondeu. Consulte Logs/configuracao.')
    def mysql_up(self):
        if not open_port(3306):
            if not self.c['service']: raise RuntimeError('Inicie o servico MySQL no Windows.')
            self.execute(['sc.exe','start',self.c['service']],label='iniciar_mysql',timeout=30)
            self.wait('MySQL',lambda:open_port(3306))
        self.query('SELECT 1;',False); self.emit('status',('MySQL','Pronto'))
    def tables(self): return set(self.query('SHOW TABLES;').lower().splitlines())
    def base_check(self):
        tables=self.tables()
        if not BASE_TABLES<=tables: raise RuntimeError('Banco original ausente/incompativel. Restaure o VixLegenDB original antes de preparar. Faltam: '+', '.join(sorted(BASE_TABLES-tables)))
        return tables
    def verify_chat_schema(self):
        for table,columns in CHAT_COLUMNS.items():
            actual={line.split('\t',1)[0].lower() for line in self.query('SHOW COLUMNS FROM `'+table+'`;').splitlines()}
            if not columns<=actual: raise RuntimeError('Tabela '+table+' incompativel. Nenhum reparo destrutivo sera executado.')
    def assert_idle(self):
        if any(open_port(p) for p in (8000,8080,5500)): raise RuntimeError('Feche Python, Java e Live Server antigos antes desta operacao.')
    def launch(self,label,args,cwd=None,env=None):
        self.log('Iniciando '+label+'...'); f=(self.logs/(label+'.log')).open('ab')
        try: p=subprocess.Popen([str(a) for a in args],cwd=cwd,env=env or self.public_env,stdout=f,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
        finally: f.close()
        self.children[label]=p; self.emit('status',(label,'Iniciando'))
    def ollama_up(self,pull=False):
        if not open_port(11434): self.launch('Ollama',[self.c['ollama'],'serve'])
        self.wait('Ollama',lambda:request('http://127.0.0.1:11434/api/tags')[0]==200)
        def names():
            _,b=request('http://127.0.0.1:11434/api/tags'); return {m['name'] for m in json.loads(b)['models']}
        for m in MODELS:
            if not ({m,m.removesuffix(':latest')} & names()):
                if not pull: raise RuntimeError('Modelo ausente: '+m+'. Clique Preparar.')
                self.execute([self.c['ollama'],'pull',m],label='modelo_'+m.replace(':','_'),timeout=7200)
            if not ({m,m.removesuffix(':latest')} & names()): raise RuntimeError('Modelo nao confirmado: '+m)
    def dump(self,folder,structure=False):
        dump=Path(self.c['mysql']).with_name('mysqldump.exe')
        if not dump.is_file(): raise RuntimeError('mysqldump.exe ausente ao lado do mysql.exe.')
        folder.mkdir(parents=True,exist_ok=False); path=folder/('estrutura.sql' if structure else 'VixLegenDB.sql'); tmp=path.with_suffix('.partial')
        args=self.mysql_args(str(dump))+['--single-transaction','--no-tablespaces','--set-gtid-purged=OFF','--skip-add-drop-table','--routines','--events','--triggers']+(['--no-data'] if structure else [])+[self.c['db']]
        self.execute(args,env=self.mysql_env(),label='backup_mysql',timeout=1800,stdout_path=tmp)
        if not tmp.stat().st_size: raise RuntimeError('Dump vazio.')
        tmp.replace(path); return path
    def backup(self):
        self.assert_idle(); self.mysql_up(); tables=self.base_check()
        if not TABLES<=tables: raise RuntimeError('Prepare o banco da IA antes de gerar um backup completo.')
        self.verify_chat_schema()
        folder=ROOT/'Backups'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.dump(folder)
        if not sqlite_ready(self.sqlite): raise RuntimeError('MySQL salvo, mas SQLite ausente/invalido; backup incompleto.')
        copy_sqlite(self.sqlite,folder/'data/juridico_v43.sqlite3')
        if (self.ia/'docs').is_dir(): shutil.copytree(self.ia/'docs',folder/'docs')
        (folder/'COMPLETO.txt').write_text('MySQL + SQLite + docs existentes. Codigo-fonte e modelos nao incluidos.\n',encoding='utf-8')
        self.log('Backup de dados salvo em '+str(folder))
    def restore(self,folder):
        self.assert_idle(); self.mysql_up()
        source=folder/'VixLegenDB.sql'; index=folder/'data/juridico_v43.sqlite3'
        if not (folder/'COMPLETO.txt').is_file() or not source.is_file() or not sqlite_ready(index):
            raise RuntimeError('Selecione um backup completo gerado pelo launcher.')
        if self.sqlite.exists() or any(self.sqlite.parent.glob(self.sqlite.name+'-*')):
            raise RuntimeError('Ja existe um SQLite na IA. Nao sera sobrescrito; escolha uma instalacao sem indice ou preserve o existente fora da pasta data.')
        # Only a trusted local dump created by this launcher, not the legacy SQL.
        self.query('CREATE DATABASE IF NOT EXISTS `'+self.c['db']+'` CHARACTER SET utf8mb4;',False)
        if self.tables() or self.query('SHOW PROCEDURE STATUS WHERE Db = '+"'"+self.c['db']+"';") or self.query('SHOW FUNCTION STATUS WHERE Db = '+"'"+self.c['db']+"';") or self.query('SHOW EVENTS;'):
            raise RuntimeError('O banco de destino ja possui objetos. Nao sera sobrescrito.')
        temp=self.sqlite.with_name(self.sqlite.name+'.restore-partial')
        if temp.exists(): raise RuntimeError('Arquivo de restauracao parcial existente. Revise antes de continuar.')
        copy_sqlite(index,temp)
        try:
            log=self.logs/'restaurar_mysql.log'
            with source.open('rb') as inp,log.open('ab') as out:
                p=subprocess.run(self.mysql_args()+['--database='+self.c['db']],stdin=inp,stdout=out,stderr=out,env=self.mysql_env(),timeout=1800,creationflags=NO_WINDOW)
            if p.returncode: raise RuntimeError('Importacao falhou. O banco pode estar parcialmente preenchido; nenhum objeto sera apagado automaticamente.')
            self.base_check()
            if not TABLES<=self.tables(): raise RuntimeError('Backup sem todas as tabelas da IA.')
            self.verify_chat_schema()
            temp.replace(self.sqlite)
            if (folder/'docs').is_dir():
                target=self.ia/'docs'; target.mkdir(exist_ok=True)
                # Preserve any already-present files, rather than overwriting.
                for f in (folder/'docs').rglob('*'):
                    if f.is_file() and not f.is_symlink():
                        d=target/f.relative_to(folder/'docs'); d.parent.mkdir(parents=True,exist_ok=True)
                        if not d.exists(): shutil.copy2(f,d)
            self.log('Backup restaurado. Clique Preparar sistema.')
        except Exception:
            if temp.exists(): temp.unlink()
            raise
    def prepare_database(self):
        # Create a schema only if absent. Never import the full installer over objects.
        if not valid_db(self.c['db']): raise RuntimeError('Nome do banco invalido.')
        self.query('CREATE DATABASE IF NOT EXISTS `'+self.c['db']+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;',False)
        tables=self.tables()
        if not tables:
            db=self.c['db']
            if (self.query("SHOW PROCEDURE STATUS WHERE Db = '"+db+"';") or
                self.query("SHOW FUNCTION STATUS WHERE Db = '"+db+"';") or self.query('SHOW EVENTS;')):
                raise RuntimeError('Banco contem objetos existentes; instalacao limpa recusada.')
            script=FULL_SQL.read_text(encoding='utf-8')
            if script.count(FULL_MARKER)!=1: raise RuntimeError('SQL completo invalido.')
            self.log('Criando banco vazio com as 18 tabelas e categorias iniciais...')
            self.query(script.split(FULL_MARKER,1)[1])
            tables=self.base_check()
            if not TABLES<=tables: raise RuntimeError('Instalacao SQL incompleta. Nenhum objeto sera apagado.')
        else:
            tables=self.base_check()
        return tables
    def prepare(self):
        self.assert_idle(); maven=resolve_maven(self.back,self.c.get('maven','')); self.log('Maven: '+str(maven)); self.mysql_up(); tables=self.prepare_database()
        # Save the database before applying the only schema additions.
        if not TABLES<=tables:
            self.dump(ROOT/'Backups'/('antes-migracao-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')))
            self.query(SQL.read_text(encoding='utf-8'))
        if not TABLES<=self.tables(): raise RuntimeError('Migracao IA incompleta.')
        self.verify_chat_schema()
        if not sqlite_ready(self.sqlite): raise RuntimeError('Restaure data/juridico_v43.sqlite3 da IA (nao reindexamos automaticamente).')
        if not self.py.is_file():
            if self.c['python']: raise RuntimeError('Python selecionado nao existe.')
            self.execute([console_python(),'-m','venv',self.py.parent.parent],label='criar_venv')
        requirements=self.ia/'requirements-v5.txt'
        if not requirements.is_file(): raise RuntimeError('requirements-v5.txt ausente na IA.')
        args=[self.py,'-m','pip','install','-r',requirements,'ollama','pypdf','python-dotenv','pydantic-settings','requests']
        if (self.ia/'requirements.txt').is_file(): args+=['-r',self.ia/'requirements.txt']
        try:
            self.execute([self.py,'-c','import app.api_v5'],cwd=self.ia,label='verificar_imports')
        except RuntimeError:
            self.execute(args,cwd=self.ia,label='dependencias_python')
            self.execute([self.py,'-c','import app.api_v5'],cwd=self.ia,label='verificar_imports')
        self.ollama_up(pull=True)
        ver=subprocess.run([self.c['java'],'-version'],capture_output=True,env=self.public_env,timeout=20,creationflags=NO_WINDOW)
        if not re.search(rb'version\s+"26(?:[.\-+" ])',ver.stdout+ver.stderr): raise RuntimeError('Selecione o java.exe do JDK 26.')
        self.execute(maven_command(maven),cwd=self.back,env=self.public_env,label='compilar_backend',timeout=3600)
        self.jar(); self.log('Preparacao concluida. Clique Iniciar sistema.')
    def jar(self):
        jar=self.back/'target/ProjetoVixLegen1.0-0.0.1-SNAPSHOT.jar'
        if not jar.is_file(): raise RuntimeError('JAR nao encontrado. Clique Preparar sistema.')
        return jar
    def start(self):
        self.assert_idle(); self.mysql_up()
        if not TABLES<=self.base_check(): raise RuntimeError('Clique Preparar sistema para aplicar o SQL da IA.')
        self.verify_chat_schema()
        if not self.py.is_file() or not sqlite_ready(self.sqlite): raise RuntimeError('Ambiente Python ou SQLite ausente. Clique Preparar.')
        jar=self.jar(); self.ollama_up()
        try:
            self.launch('IA',[self.py,'-m','uvicorn','app.api_v5:app','--host','127.0.0.1','--port','8000','--workers','1','--no-proxy-headers'],self.ia,self.ia_env)
            def ia_ready():
                s,b=request('http://127.0.0.1:8000/health',{'X-API-Key':self.key})
                return s==200 and json.loads(b).get('base_juridica_pronta') is True
            self.wait('IA',ia_ready,120)
            self.launch('Backend',[self.c['java'],'-jar',jar],self.back,self.env)
            self.wait('Backend',lambda: request('http://127.0.0.1:8080/chat/ia/health')[0] in (200,401,403),180)
            self.launch('Frontend',[console_python(),str(Path(__file__).resolve()),'--serve',self.front])
            self.wait('Frontend',lambda: request('http://127.0.0.1:5500/index.html')[0]==200,30)
            webbrowser.open('http://127.0.0.1:5500/'); self.log('Site aberto. Faca login e confira a conexao IA.')
        except Exception:
            self.stop(); raise
    def stop(self):
        for label in ('Frontend','Backend','IA'):
            p=self.children.get(label)
            if p and p.poll() is None:
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW,timeout=15)
                if p.poll() is None: p.terminate(); p.wait(timeout=10)
            self.children.pop(label,None)
            self.emit('status',(label,'Parado'))
        self.log('Frontend, Java e IA encerrados. MySQL e Ollama permanecem ativos.')

def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    if sys.version_info<(3,11): raise SystemExit('Python 3.11 ou superior necessario.')
    root=tk.Tk(); root.title('VixLegen Launcher | V8'); root.geometry('850x780'); root.minsize(770,700); root.configure(bg='#201a1d')
    style=ttk.Style(root); style.theme_use('clam'); style.configure('TFrame',background='#201a1d'); style.configure('TLabel',background='#201a1d',foreground='#f4ecee'); style.configure('TButton',background='#49353b',foreground='#fff',padding=7); style.map('TButton',background=[('active','#853944'),('disabled','#393135')],foreground=[('disabled','#a59a9f')]); style.configure('Accent.TButton',background='#853944',foreground='white',font=('Segoe UI',11,'bold')); style.configure('TEntry',fieldbackground='#382d32',foreground='#fff',insertcolor='#fff'); style.configure('Title.TLabel',font=('Segoe UI',23,'bold')); style.configure('Muted.TLabel',foreground='#c3afb6'); style.configure('TLabelframe',background='#201a1d',foreground='#df9ba5'); style.configure('TLabelframe.Label',background='#201a1d',foreground='#df9ba5',font=('Segoe UI',10,'bold'))
    panel=ttk.Frame(root,padding=18); panel.pack(fill='both',expand=True); panel.columnconfigure(0,weight=1); panel.rowconfigure(7,weight=1)
    ttk.Label(panel,text='VIXLEGEN  ·  SISTEMA JURÍDICO',foreground='#df9ba5',font=('Segoe UI',9,'bold')).grid(row=0,column=0,sticky='w')
    ttk.Label(panel,text='VixLegen Launcher',style='Title.TLabel').grid(row=1,column=0,sticky='w',pady=(0,4))
    ttk.Label(panel,text='V8  |  Qwen 2.5 7B  ·  Processamento local',style='Muted.TLabel').grid(row=2,column=0,sticky='w',pady=(0,12))
    config=ttk.LabelFrame(panel,text='Configuração local (uma vez por computador)',padding=10); config.grid(row=3,column=0,sticky='ew'); config.columnconfigure(1,weight=1)
    c=default_config(); vars={k:tk.StringVar(value=v) for k,v in c.items()}; password=tk.StringVar(); engine_events=queue.Queue(); engine=Engine(lambda k,v:engine_events.put((k,v))); busy=False; owned=False
    fields=[('frontend','Frontend (index.html)','dir'),('backend','Backend (pom.xml)','dir'),('ia','IA (app/ e data/)','dir'),('python','Python do venv (opcional)','file'),('java','Java 26 (java.exe)','file'),('maven','Maven (mvn.cmd, opcional)','cmd'),('mysql','MySQL (mysql.exe)','file'),('ollama','Ollama (ollama.exe)','file')]
    entries=[]
    def browse(k,kind):
        p=filedialog.askdirectory(title='Selecione a pasta') if kind=='dir' else filedialog.askopenfilename(title='Selecione o executável',filetypes=[('Maven','mvn.cmd'),('Todos','*.*')] if kind=='cmd' else [('Executável Windows','*.exe'),('Todos','*.*')]);
        if p: vars[k].set(p)
    for i,(k,label,kind) in enumerate(fields):
        ttk.Label(config,text=label).grid(row=i,column=0,sticky='w',padx=(0,8),pady=2); e=ttk.Entry(config,textvariable=vars[k]); e.grid(row=i,column=1,sticky='ew',pady=2); entries.append(e); b=ttk.Button(config,text='Selecionar',command=lambda k=k,kind=kind:browse(k,kind)); b.grid(row=i,column=2,padx=(5,0)); entries.append(b)
    dbframe=ttk.Frame(config); dbframe.grid(row=len(fields),column=0,columnspan=3,sticky='ew',pady=(6,0)); dbframe.columnconfigure(1,weight=1); dbframe.columnconfigure(3,weight=1)
    for row,items in enumerate([[('db','Banco',vars['db'],False),('user','Usuário',vars['user'],False)],[('service','Serviço MySQL',vars['service'],False),('password','Senha MySQL',password,True)]]):
        for j,(_,label,var,masked) in enumerate(items):
            ttk.Label(dbframe,text=label).grid(row=row,column=j*2,sticky='w',padx=(0,6),pady=3); e=ttk.Entry(dbframe,textvariable=var,show='•' if masked else ''); e.grid(row=row,column=j*2+1,sticky='ew',padx=(0,8),pady=3); entries.append(e)
    ttk.Label(config,text='A senha fica somente nesta sessão; os caminhos são salvos localmente.',style='Muted.TLabel').grid(row=len(fields)+1,column=0,columnspan=3,sticky='w',pady=(4,0))
    statuses=ttk.Frame(panel); statuses.grid(row=4,column=0,sticky='ew',pady=(12,5)); status_vars={}
    for i,(label,port) in enumerate(PORTS.items()):
        statuses.columnconfigure(i,weight=1); f=ttk.Frame(statuses); f.grid(row=0,column=i,sticky='w'); ttk.Label(f,text=f'{label}  :{port}',font=('Segoe UI',9,'bold')).pack(anchor='w'); v=tk.StringVar(value='Não verificado'); status_vars[label]=v; ttk.Label(f,textvariable=v,style='Muted.TLabel').pack(anchor='w')
    actions=ttk.Frame(panel); actions.grid(row=5,column=0,sticky='ew',pady=(6,6)); actions.columnconfigure(0,weight=1); actions.columnconfigure(1,weight=1); actions.columnconfigure(2,weight=1)
    buttons={}
    def sync_config():
        conf={k:v.get().strip() for k,v in vars.items()}; engine.configure(conf,password.get()); CFG.write_text(json.dumps(conf,indent=2,ensure_ascii=False),encoding='utf-8')
    def set_buttons():
        for k,b in buttons.items():
            enabled=not busy and ((k=='stop' and owned) or (k=='open' and owned) or (k in ('prepare','start','backup','schema','restore') and not owned) or k=='logs')
            b.configure(state='normal' if enabled else 'disabled')
        for e in entries: e.configure(state='disabled' if busy or owned else 'normal')
    def run(kind):
        nonlocal busy
        if busy:return
        if kind=='stop' and not messagebox.askyesno('Encerrar','Finalize perguntas e alterações pendentes antes de encerrar. Deseja parar os serviços iniciados pelo launcher?'):return
        if kind=='prepare' and not messagebox.askyesno('Preparar','O launcher criará as 18 tabelas se o banco estiver vazio; se existir, verificará o banco e fará backup antes de aplicar migrações necessárias, instalará dependências ausentes, baixará modelos ausentes e compilará o backend. Continuar?'):return
        if kind=='backup' and not messagebox.askyesno('Backup','O backup contém dados privados. Guarde em local protegido e não publique no GitHub. Continuar?'):return
        folder=None
        if kind=='restore':
            if not messagebox.askyesno('Restaurar','Use somente um backup confiável criado por este launcher. O banco e o SQLite de destino devem estar vazios. Deseja selecionar o backup?'):return
            p=filedialog.askdirectory(title='Selecione a pasta do backup completo')
            if not p:return
            folder=Path(p)
        try:
            if kind!='stop': sync_config()
        except Exception as e: messagebox.showerror('Configuração',str(e)); return
        busy=True; set_buttons()
        def worker():
            try:
                if kind=='schema':
                    engine.assert_idle(); engine.mysql_up(); engine.base_check(); path=engine.dump(ROOT/'Backups'/('estrutura-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')),structure=True); engine.log('Estrutura sem dados exportada: '+str(path))
                elif kind=='restore': engine.restore(folder)
                else: getattr(engine,kind)()
                engine_events.put(('done',(kind,None)))
            except Exception as e: engine_events.put(('done',(kind,str(e))))
        threading.Thread(target=worker,daemon=True).start()
    for i,(key,title) in enumerate([('prepare','Preparar sistema'),('start','▶  Iniciar sistema'),('stop','Encerrar sistema'),('backup','Backup de dados'),('schema','Exportar estrutura SQL'),('restore','Restaurar backup'),('open','Abrir site'),('logs','Abrir logs')]):
        command=(lambda:os.startfile(engine.logs)) if key=='logs' else (lambda:webbrowser.open('http://127.0.0.1:5500/')) if key=='open' else (lambda k=key:run(k))
        b=ttk.Button(actions,text=title,command=command,style='Accent.TButton' if key=='start' else 'TButton'); b.grid(row=i//3,column=i%3,sticky='ew',padx=3,pady=3); buttons[key]=b
    ttk.Label(panel,text='Registro de inicialização',style='Muted.TLabel').grid(row=6,column=0,sticky='w')
    console=tk.Text(panel,height=6,bg='#130f12',fg='#e8dce1',insertbackground='#fff',font=('Consolas',9),wrap='word',relief='flat',state='disabled'); console.grid(row=7,column=0,sticky='nsew',pady=(3,0))
    def append(msg): console.configure(state='normal'); console.insert('end',time.strftime('%H:%M:%S')+'  '+msg+'\n'); console.see('end'); console.configure(state='disabled')
    def poll():
        nonlocal busy,owned
        try:
            while True:
                k,v=engine_events.get_nowait()
                if k=='log':append(v)
                elif k=='status':status_vars[v[0]].set(v[1])
                elif k=='done':
                    kind,error=v; busy=False; owned=any(p.poll() is None for label,p in engine.children.items() if label in ('IA','Backend','Frontend')); set_buttons()
                    if error:append('ERRO: '+error); messagebox.showerror('VixLegen',error)
                    else:append('Operação concluída.')
        except queue.Empty:pass
        if not busy and owned:
            for label in ('IA','Backend','Frontend'):
                p=engine.children.get(label)
                if p and p.poll() is not None:status_vars[label].set('Encerrou')
        root.after(200,poll)
    def close():
        if busy: messagebox.showinfo('Operação em andamento','Aguarde a operação terminar antes de fechar.'); return
        if owned: messagebox.showinfo('Serviços ativos','Clique Encerrar sistema antes de fechar.'); return
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close); set_buttons(); poll(); append('Selecione as pastas da V7.4. Prepare uma vez, depois inicie pelo botão.'); root.mainloop()

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--serve': serve(sys.argv[2])
    else: main()
