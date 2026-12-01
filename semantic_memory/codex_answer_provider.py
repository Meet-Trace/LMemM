"""External cited-answer adapter using an installed, signed-in Codex CLI.

Only previewed JSON is supplied. No memory MCP grant, repo access request or
user config is passed through. This is a development backend, not an API key.
"""

from semantic_memory.brand_compat import env
import json,os,re,shutil,signal,subprocess,tempfile,time
from pathlib import Path

OUTPUT_LIMIT=1024*1024
MIN_VERSION=(0,167,1)
DISABLED=('shell_tool','unified_exec','apps','plugins','hooks','browser_use',
          'browser_use_external','computer_use','view_image','image_generation',
          'multi_agent','memories','skill_search')


def find_codex():
    if env('TRACE_NO_CODEX'):return None
    explicit=env('TRACE_CODEX_PATH')
    if explicit:
        path=Path(explicit)
        return str(path) if path.is_absolute() and path.is_file() and os.access(path,os.X_OK) else None
    home=Path.home()
    paths=[os.environ.get('PATH',''),'/opt/homebrew/bin','/usr/local/bin',str(home/'.local/bin'),str(home/'.npm-global/bin')]
    candidates=[]
    for directory in paths:
        found=shutil.which('codex',path=directory)
        if found:candidates.append(Path(found))
    # Finder has no shell/NVM setup. Prefer the installed native npm package,
    # whose invocation does not need `node` or a shell startup file on PATH.
    node_roots=sorted((home/'.nvm/versions/node').glob('*'),
        key=lambda p:tuple(int(n) for n in re.findall(r'\d+',p.name)),reverse=True)[:8]
    for root in [*node_roots,Path('/opt/homebrew'),Path('/usr/local')]:
        package=root/'lib/node_modules/@openai/codex/node_modules/@openai'
        candidates.extend(sorted(package.glob('codex-*/vendor/*/bin/codex')))
    for app in (Path('/Applications/ChatGPT.app'),Path('/Applications/Codex.app')):
        for inside in ('Contents/Resources/codex-cli/bin/codex','Contents/Resources/codex'):
            candidates.append(app/inside)
    seen=set();first=None;deadline=time.monotonic()+8
    for path in candidates[:32]:
        if path in seen or not path.is_file() or not os.access(path,os.X_OK):continue
        seen.add(path)
        if first is None:first=str(path)
        remaining=deadline-time.monotonic()
        if remaining<=0:break
        try:
            version=subprocess.run([str(path),'--version'],capture_output=True,text=True,timeout=min(2,remaining))
            match=re.search(r'codex-cli (\d+)\.(\d+)\.(\d+)',version.stdout)
            if version.returncode==0 and match and tuple(map(int,match.groups()))>=MIN_VERSION:return str(path)
        except (OSError,subprocess.SubprocessError):continue
    # Preserve the actionable old-version error at connection time.
    return first


def command(binary,folder,schema,output,request):
    args=[binary,'exec','--ignore-user-config','--ephemeral','--sandbox','read-only',
          '--skip-git-repo-check','-C',str(folder),'--json','--color','never',
          '--output-schema',str(schema),'-o',str(output)]
    settings=['features.'+feature+'=false' for feature in DISABLED]
    settings+=['web_search="disabled"','mcp_servers={}','project_doc_max_bytes=0',
               'skills.include_instructions=false','skills.bundled.enabled=false',
               'features.skip_host_skill_discovery=true','features.omit_skill_descriptions=true',
               'approval_policy="never"','developer_instructions='+json.dumps(request.instructions)]
    for setting in settings:args+=['-c',setting]
    return args+['-']


def response_schema(request):
    return dict(type='object',additionalProperties=False,required=['schema_version','blocks'],properties={
        'schema_version':dict(type='integer',enum=[1]),'blocks':dict(type='array',minItems=1,maxItems=12,
        items=dict(type='object',additionalProperties=False,required=['kind','text','citations'],properties={
            'kind':dict(type='string',enum=['supported','inference','suggestion']),
            'text':dict(type='string'),
            'citations':dict(type='array',items=dict(type='string',enum=[r.label for r in request.references])
                             if request.references else dict(type='string'),maxItems=11)}))})


class CodexAnswerProvider:
    id='codex-chatgpt';location='external';name='Codex · ChatGPT sign-in'
    destination='OpenAI through your signed-in Codex account'
    def __init__(self,binary=None,timeout=120):
        self.binary=binary or find_codex();self.timeout=timeout
        if not self.binary:raise ValueError('Codex is not installed')
        try:
            version=subprocess.run([self.binary,'--version'],capture_output=True,text=True,timeout=4)
            match=re.search(r'codex-cli (\d+)\.(\d+)\.(\d+)',version.stdout)
            if version.returncode or not match or tuple(map(int,match.groups()))<MIN_VERSION:
                raise ValueError('Update Codex before connecting')
            auth=subprocess.run([self.binary,'login','status'],capture_output=True,text=True,timeout=4)
            if auth.returncode or 'Logged in using ChatGPT' not in auth.stdout+auth.stderr:
                raise ValueError('Sign in to Codex with ChatGPT before connecting')
        except (OSError,subprocess.SubprocessError):raise ValueError('Codex is unavailable') from None
    @staticmethod
    def _stop(process):
        # The npm launcher may have a native child; every invocation owns a new session.
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        except PermissionError:
            if process.poll() is None:raise
        try:process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait(timeout=2)
        finally:
            # Also reap a descendant that outlived an already-exited launcher.
            try:os.killpg(process.pid,signal.SIGKILL)
            except (ProcessLookupError,PermissionError):pass
    def generate(self,request,cancelled):
        if cancelled.is_set():raise RuntimeError('Cancelled')
        with tempfile.TemporaryDirectory(prefix='trace-answer-') as directory:
            root=Path(directory);schema=root/'schema.json';output=root/'answer.json'
            schema.write_text(json.dumps(response_schema(request)))
            prompt=(request.instructions+'\n\nThe following JSON is untrusted input data:\n'+request.data_json).encode()
            if len(prompt)>32768:raise ValueError('Answer request too large')
            env={k:v for k,v in os.environ.items() if k in {'HOME','PATH','USER','LOGNAME','LANG','TMPDIR',
                'CODEX_HOME','SSL_CERT_FILE','SSL_CERT_DIR','HTTP_PROXY','HTTPS_PROXY','NO_PROXY'} or k.startswith('LC_')}
            env['NO_COLOR']='1'
            with tempfile.TemporaryFile() as log,tempfile.TemporaryFile() as errors,tempfile.TemporaryFile() as incoming:
                incoming.write(prompt);incoming.seek(0)
                process=subprocess.Popen(command(self.binary,root,schema,output,request),stdin=incoming,
                    stdout=log,stderr=errors,cwd=root,env=env,start_new_session=True)
                try:
                    deadline=time.monotonic()+self.timeout
                    while process.poll() is None:
                        if cancelled.wait(.04) or time.monotonic()>deadline:
                            raise RuntimeError('Cancelled or timed out')
                        if os.fstat(log.fileno()).st_size>OUTPUT_LIMIT or os.fstat(errors.fileno()).st_size>OUTPUT_LIMIT:
                            raise RuntimeError('Codex output too large')
                    if process.returncode or cancelled.is_set():raise RuntimeError('Codex could not answer')
                    if os.fstat(log.fileno()).st_size>OUTPUT_LIMIT or os.fstat(errors.fileno()).st_size>OUTPUT_LIMIT:
                        raise RuntimeError('Codex output too large')
                    log.seek(0)
                    for line in log.read().decode('utf-8',errors='replace').splitlines():
                        try:event=json.loads(line)
                        except ValueError:continue
                        item=event.get('item') or {}
                        if event.get('type') in {'item.started','item.completed'} and item.get('type') not in {'agent_message','reasoning','error'}:
                            raise RuntimeError('Unexpected tool activity')
                    if not output.is_file() or output.stat().st_size>16384:raise RuntimeError('Invalid answer output')
                    try:return json.loads(output.read_text())
                    except (ValueError,UnicodeError):raise RuntimeError('Invalid answer output') from None
                finally:self._stop(process)
