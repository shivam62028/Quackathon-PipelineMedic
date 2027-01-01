"""Bounded text-file inspection and conservative, evidence-triggered repairs. No source execution."""
from __future__ import annotations
import ast
import configparser
import copy
import difflib
import json
from pathlib import PurePosixPath
import re
import shlex
import sys
import tomllib

TEXT_SUFFIXES = {'.py','.pyw','.js','.jsx','.mjs','.cjs','.ts','.tsx','.mts','.cts',
                 '.json','.jsonc','.toml','.yaml','.yml','.ini','.cfg','.conf','.xml',
                 '.html','.htm','.css','.scss','.sass','.md','.rst','.txt','.in','.lock',
                 '.sh','.bash','.ps1','.java','.kt','.go','.rs','.c','.cc','.cpp','.cxx','.h','.hpp','.cs','.rb','.php','.sql'}
CONFIG_DOTFILES = {'.gitlab-ci.yml','.eslintrc.json','.prettierrc.json','.eslintrc','.prettierrc',
                   '.editorconfig','.gitignore','.dockerignore','.gitattributes','.babelrc','.browserslistrc'}
BINARY_SUFFIXES = {'.zip','.gz','.tar','.7z','.rar','.exe','.dll','.so','.dylib','.bin','.class',
                   '.pyc','.whl','.jar','.png','.jpg','.jpeg','.gif','.webp','.ico','.pdf','.woff',
                   '.woff2','.ttf','.mp3','.wav','.mp4','.mov','.sqlite','.sqlite3','.db'}
SECRET_SUFFIXES = {'.pem','.key','.p12','.pfx','.keystore','.jks'}
GENERATED = {'package-lock.json','npm-shrinkwrap.json','poetry.lock','uv.lock','yarn.lock','pnpm-lock.yaml','cargo.lock','gemfile.lock'}
PRIVATE = {'.npmrc','.pypirc','.netrc','credentials','id_rsa','id_ed25519'}


def valid_path(value):
    if not isinstance(value,str) or not 1 <= len(value) <= 220 or '\\' in value:
        return False
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',value) or value.startswith('/') or '//' in value:
        return False
    parts=value.split('/')
    if any(part in ('','.','..') for part in parts):return False
    name=parts[-1].lower()
    if name in PRIVATE or name.startswith(('.env','secrets.','credentials.')):return False
    for index,part in enumerate(parts):
        if part.startswith('.') and not (index==0 and part=='.github' or index==len(parts)-1 and part in CONFIG_DOTFILES):
            return False
    path=PurePosixPath(value)
    return path.suffix.lower() not in BINARY_SUFFIXES | SECRET_SUFFIXES


def validate_text(text):
    if not isinstance(text,str) or len(text.encode('utf-8')) > 100_000:
        raise ValueError('Inspection requires a UTF-8 text file of at most 100 KB.')
    if any(ord(c)<32 and c not in '\t\n\r' for c in text):
        raise ValueError('Binary/control-byte content is not supported. Select a source or configuration text file.')
    return text


def is_requirements(path):
    p=PurePosixPath(path)
    return p.suffix.lower() in ('.txt','.in') and (p.name.lower().startswith('requirements') or any(part.lower()=='requirements' for part in p.parts[:-1]))


def is_test_or_generated(path):
    p=PurePosixPath(path);name=p.name.lower()
    return (name in GENERATED or any(part.lower() in ('tests','test','__tests__','node_modules','vendor','dist','build') for part in p.parts[:-1]) or
            name.startswith('test_') or bool(re.search(r'(?:_test\.|\.test\.|\.spec\.)',name)))


def kind(path):
    p=PurePosixPath(path);name=p.name.lower();suffix=p.suffix.lower()
    if is_requirements(path):return 'requirements'
    if name=='pyproject.toml':return 'pyproject'
    if name=='setup.cfg':return 'setupcfg'
    if suffix in ('.py','.pyw'):return 'python'
    if suffix=='.jsonc' or name in ('tsconfig.json','jsconfig.json','.eslintrc.json') or name.startswith('tsconfig.') and suffix=='.json':return 'jsonc'
    if suffix=='.json':return 'json'
    if suffix=='.toml':return 'toml'
    if suffix in ('.ini','.cfg'):return 'ini'
    if suffix in ('.yaml','.yml'):return 'yaml'
    if suffix in ('.sh','.bash'):return 'shell'
    if name=='dockerfile' or name.startswith('dockerfile.'):return 'dockerfile'
    if name in ('makefile','gnumakefile'):return 'makefile'
    if suffix in ('.js','.jsx','.mjs','.cjs','.ts','.tsx','.mts','.cts'):return 'javascript/typescript'
    return 'text/source'


def strict_json(text):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('Duplicate JSON keys need manual review.')
            result[key]=value
        return result
    def constant(value):raise ValueError('Non-standard JSON constant: '+value)
    return json.loads(text,object_pairs_hook=pairs,parse_constant=constant)


def ini(text):
    parser=configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    return parser


def inspect_file(path,text):
    validate_text(text)
    family=kind(path)
    result={'kind':family,'syntax':'not_checked','parser':None,'message':'CI-log inspection only; no language parser or runtime was executed.','protected':is_test_or_generated(path)}
    try:
        if family=='python':
            ast.parse(text,filename=path)
            result.update(syntax='valid',parser='Python AST '+str(sys.version_info.major)+'.'+str(sys.version_info.minor),message='Parsed as Python without importing or executing this file. This is not a test run.')
        elif family=='json':
            strict_json(text);result.update(syntax='valid',parser='strict JSON',message='JSON syntax parsed; application schema and behavior are not verified.')
        elif family in ('pyproject','toml'):
            tomllib.loads(text);result.update(syntax='valid',parser='TOML',message='TOML syntax parsed; packaging/tool semantics still require review.')
        elif family in ('setupcfg','ini'):
            ini(text);result.update(syntax='valid',parser='INI',message='INI syntax parsed without interpolation; commands and plugins were not executed.')
    except (SyntaxError,ValueError,configparser.Error,RecursionError) as exc:
        result.update(syntax='invalid',message=str(exc)[:500],line=getattr(exc,'lineno',None),column=getattr(exc,'offset',getattr(exc,'colno',None)))
    return result


def canonical(name):return re.sub(r'[-_.]+','-',name).lower()


def contains_dependency(values,package):
    for value in values:
        match=re.match(r'\s*([A-Za-z0-9_.-]+)',value)
        if match and canonical(match[1])==canonical(package):return True
    return False


def dependency_values(path,text):
    try:
        family=kind(path)
        if family=='requirements':return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
        if family=='pyproject':
            values=tomllib.loads(text).get('project',{}).get('dependencies',[])
            return values if isinstance(values,list) and all(isinstance(v,str) for v in values) else []
        if family=='setupcfg':return ini(text).get('options','install_requires',fallback='').splitlines()
    except (ValueError,configparser.Error,RecursionError):pass
    return []


def pinned_dependencies(path,text):
    result=[]
    for value in dependency_values(path,text):
        match=re.fullmatch(r'\s*([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)\s*',value)
        if match:result.append((match[1],match[2]))
    return result


def array_close(text,start):
    """Locate one TOML dependency array, skipping quoted strings and comments."""
    quote=None;depth=1;last=None;i=start+1
    while i<len(text):
        ch=text[i]
        if quote:
            if ch=='\\' and quote=='"':i+=2;continue
            if ch==quote:quote=None;last=i
        elif ch in ('"',"'"):
            if text[i:i+3]==ch*3:return None
            quote=ch
        elif ch=='#':
            end=text.find('\n',i)
            if end<0:return None
            i=end;continue
        elif ch=='[':depth+=1;last=i
        elif ch==']':
            depth-=1
            if not depth:return i,last
            last=i
        elif not ch.isspace():last=i
        i+=1
    return None


def add_pyproject(text,pin):
    try:data=tomllib.loads(text)
    except (ValueError,RecursionError):return text
    project=data.get('project')
    if not isinstance(project,dict):return text
    dynamic=project.get('dynamic',[])
    if not isinstance(dynamic,list) or 'dependencies' in dynamic:return text
    values=project.get('dependencies',[])
    if not isinstance(values,list) or not all(isinstance(v,str) for v in values):return text
    # Complex multiline TOML strings require a concrete-syntax editor; preserve them unchanged.
    if '"""' in text or "'"*3 in text:return text
    header=re.search(r'(?m)^[ \t]*\[project\][ \t]*(?:#[^\n]*)?(?:\n|$)',text)
    if not header:return text
    next_table=re.search(r'(?m)^[ \t]*\[',text[header.end():])
    stop=header.end()+next_table.start() if next_table else len(text)
    if 'dependencies' not in project:
        at=header.end();prefix='' if at and text[at-1]=='\n' else '\n'
        candidate=text[:at]+prefix+'dependencies = ['+json.dumps(pin)+']\n'+text[at:]
    else:
        assignment=re.search(r'(?m)^[ \t]*dependencies[ \t]*=[ \t]*\[',text[header.end():stop])
        if not assignment:return text
        opening=header.end()+assignment.end()-1
        located=array_close(text,opening)
        if not located or located[0]>stop:return text
        closing,last=located;inside=text[opening+1:closing]
        if values and last is not None and text[last]!=',':
            offset=last-opening
            inside=inside[:offset]+','+inside[offset:]
        if '\n' in inside:
            closing_indent=re.search(r'(?:^|\n)([ \t]*)$',inside)[1]
            inside=inside.rstrip()+'\n    '+json.dumps(pin)+',\n'+closing_indent
        else:inside=inside.rstrip()+(' ' if inside.strip() else '')+json.dumps(pin)
        candidate=text[:opening+1]+inside+text[closing:]
    expected=copy.deepcopy(data);expected['project']['dependencies']=values+[pin]
    try:return candidate if tomllib.loads(candidate)==expected else text
    except (ValueError,RecursionError):return text


def add_setupcfg(text,pin):
    try:parsed=ini(text)
    except configparser.Error:return text
    if not parsed.has_section('options') or 'install_requires' in parsed.defaults():return text
    header=re.search(r'(?m)^[ \t]*\[options\][ \t]*(?:\n|$)',text)
    if not header:return text
    table=re.search(r'(?m)^\[',text[header.end():]);stop=header.end()+table.start() if table else len(text)
    key=re.search(r'(?m)^install_requires[ \t]*=[^\n]*(?:\n|$)',text[header.end():stop])
    if not parsed.has_option('options','install_requires'):
        at=header.end();candidate=text[:at]+('' if text[:at].endswith('\n') else '\n')+'install_requires =\n    '+pin+'\n'+text[at:]
    elif key:
        at=header.end()+key.end()
        while at<stop:
            end=text.find('\n',at)
            if end<0:end=len(text)
            line=text[at:end]
            if not line.strip() or line.startswith((' ','\t')) or line.lstrip().startswith(('#',';')):at=min(end+1,len(text))
            else:break
        candidate=text[:at]+('' if text[:at].endswith('\n') else '\n')+'    '+pin+'\n'+text[at:]
    else:return text
    try:
        after=ini(candidate)
        before_values=parsed.get('options','install_requires',fallback='').strip().splitlines()
        after_values=after.get('options','install_requires',fallback='').strip().splitlines()
        if [v.strip() for v in after_values if v.strip()] != [v.strip() for v in before_values if v.strip()]+[pin]:return text
        return candidate
    except configparser.Error:return text


def remove_json_trailing_commas(text):
    out=[];quoted=False;escaped=False
    for index,ch in enumerate(text):
        if quoted:
            out.append(ch)
            if escaped:escaped=False
            elif ch=='\\':escaped=True
            elif ch=='"':quoted=False
        else:
            if ch=='"':quoted=True
            if ch==',':
                following=index+1
                while following<len(text) and text[following].isspace():following+=1
                previous=index-1
                while previous>=0 and text[previous].isspace():previous-=1
                if following<len(text) and text[following] in '}]' and previous>=0 and text[previous] not in '[{,:':continue
            out.append(ch)
    return ''.join(out)


def command_patch(path,text,build):
    family=kind(path)
    command='npm build' if build else 'pytest'
    fixed='npm run build' if build else 'python -m pytest'
    if family=='yaml' and path.startswith('.github/workflows/'):
        pattern=r'(?m)^(\s*(?:-\s*)?run:\s*)'+re.escape(command)+(r'([ \t]*)$' if build else r'([ \t]+[^\r\n]*)?$')
    elif family=='dockerfile':
        if '<<' in text or re.search(r'(?im)^\s*#\s*escape\s*=',text):return text
        pattern=r'(?im)^([ \t]*RUN[ \t]+)'+re.escape(command)+(r'([ \t]*)$' if build else r'([ \t]+[^\r\n]*)?$')
        for match in re.finditer(pattern,text):
            prefix=text[:match.start()].rstrip('\n')
            if prefix.rstrip().endswith('\\'):return text
    elif family=='makefile':
        if re.search(r'(?m)^\s*(?:define|endef)\b',text):return text
        pattern=r'(?m)^(\t)'+re.escape(command)+(r'([ \t]*)$' if build else r'([ \t]+[^\r\n]*)?$')
    elif family=='shell':
        if '<<' in text or re.search(r'\\\r?\n',text):return text
        try:
            for line in text.splitlines():shlex.split(line,comments=True)
        except ValueError:return text
        pattern=r'(?m)^([ \t]*)'+re.escape(command)+(r'([ \t]*)$' if build else r'([ \t]+[^\r\n]*)?$')
    else:return text
    matches=list(re.finditer(pattern,text))
    if len(matches)!=1:return text
    match=matches[0]
    if family in ('makefile','dockerfile') and text[:match.start()].rstrip('\r\n').rstrip().endswith('\\'):return text
    return text[:match.start()]+match[1]+fixed+(match[2] or '')+text[match.end():]


def diagnose(logs,path,original,packages):
    inspected=inspect_file(path,original)
    family=inspected['kind'];replacement=original;added=None;category='';reason=''
    match=re.search(r"ModuleNotFoundError: No module named ['\"]([a-zA-Z0-9_]+)['\"]",str(logs))
    protected=inspected['protected']
    if not protected and match and match[1] in packages and family in ('requirements','pyproject','setupcfg'):
        package,version=packages[match[1]];pin=f'{package}=={version}'
        if not contains_dependency(dependency_values(path,original),package):
            if family=='requirements':
                # pip includes and options can hide an existing dependency. Refuse ambiguous manifests.
                if not any(line.strip().startswith(('-', 'http:', 'https:', 'git+')) for line in original.splitlines()):
                    replacement=(original.rstrip()+'\n' if original.strip() else '')+pin+'\n'
            elif family=='pyproject':replacement=add_pyproject(original,pin)
            else:replacement=add_setupcfg(original,pin)
            if replacement!=original:
                added={'name':package,'version':version};category='Missing Python dependency'
                reason=f'The CI log reports missing {match[1]}; {package} is absent from the selected dependency list in {path}.'
    if replacement==original and not protected and re.search(r'unknown command.*build',str(logs),re.I):
        replacement=command_patch(path,original,True);category='Incorrect build command';reason='Replace the unsupported npm build command with npm run build.'
    if replacement==original and not protected and re.search(r'(pytest: command not found|pytest.*not recognized)',str(logs),re.I):
        replacement=command_patch(path,original,False);category='Incorrect test entrypoint';reason="Use Python's pytest module entrypoint in the selected command file."
    named=PurePosixPath(path).name in str(logs) or path in str(logs)
    if replacement==original and not protected and family=='json' and inspected['syntax']=='invalid' and named and re.search(r'JSONDecodeError|EJSONPARSE|JSON\.parse|JSON parse|Unexpected token|Expected property',str(logs),re.I):
        candidate=remove_json_trailing_commas(original)
        try:
            strict_json(candidate)
            if candidate!=original:replacement=candidate;category='JSON trailing comma';reason='The CI log names this JSON file. Removing trailing commas makes it valid strict JSON without changing string values.'
        except (ValueError,RecursionError):pass
    if replacement==original and not protected and family=='python' and inspected['syntax']=='invalid' and named and re.search(r'Missing parentheses in call to .print.',str(logs)):
        line_number=inspected.get('line');lines=original.splitlines(True)
        if line_number and line_number<=len(lines):
            line=lines[line_number-1];candidate_line=re.fullmatch(r'([ \t]*)print[ \t]+(.+?)(\r?\n)?',line)
            if candidate_line:
                expression=candidate_line[2]
                try:
                    node=ast.parse(expression,mode='eval').body
                    if isinstance(node,ast.Constant) and isinstance(node.value,str):
                        lines[line_number-1]=candidate_line[1]+'print('+expression+')'+(candidate_line[3] or '')
                        candidate=''.join(lines);ast.parse(candidate)
                        replacement=candidate;category='Python print syntax';reason='CI reports a Python 3 print syntax error in this file. Wrap the literal print argument in parentheses.'
                except (SyntaxError,ValueError,RecursionError):pass
    if replacement==original:
        summary='File read successfully. '+inspected['message']
        if protected:summary+=' Tests and generated/lock files are inspection-only; they are never automatically edited.'
        elif match:
            if family in ('requirements','pyproject','setupcfg'):
                summary+=' The dependency may already be declared, its package is not allowlisted, or the manifest layout cannot be updated safely. Review the CI installation step and dependency metadata.'
            else:summary+=' CI reports a missing import. Inspect the dependency manifest rather than rewriting source imports.'
        else:summary+=' No bounded repair rule matched this evidence; a developer must review the failure.'
        return {'category':'Needs investigation','reason':summary,'diff':'','patched':original,'eligible':False,'added':None,'inspection':inspected,
                'suggested_targets':['requirements.txt','pyproject.toml','setup.cfg'] if match and family not in ('requirements','pyproject','setupcfg') else []}
    diff=''.join(difflib.unified_diff(original.splitlines(True),replacement.splitlines(True),fromfile='a/'+path,tofile='b/'+path))
    return {'category':category,'reason':reason,'diff':diff,'patched':replacement,'eligible':True,'added':added,
            'inspection':inspected,'patched_inspection':inspect_file(path,replacement),'suggested_targets':[]}


DEMOS={
 'dependency':{'path':'requirements.txt','label':'Missing Python package (requirements.txt)','logs':"ModuleNotFoundError: No module named 'fastapi'",'source':'uvicorn==0.30.0\n','help':'Add an allowlisted missing Python package to a requirements file.'},
 'npm':{'path':'.github/workflows/ci.yml','label':'Incorrect npm command (workflow YAML)','logs':'npm error Unknown command: build','source':'steps:\n  - run: npm build\n','help':'Correct a known build-command mistake in a workflow.'},
 'pytest':{'path':'.github/workflows/ci.yml','label':'Missing pytest command (workflow YAML)','logs':'pytest: command not found','source':'steps:\n  - run: pytest -q\n','help':'Use the Python module entrypoint for pytest.'},
 'pyproject':{'path':'pyproject.toml','label':'Missing Python package (pyproject.toml)','logs':"ModuleNotFoundError: No module named 'httpx'",'source':'[project]\nname = "sample"\nversion = "0.1.0"\ndependencies = [\n    "idna==3.22",\n]\n','help':'Add a reviewed package to a standard [project].dependencies array.'},
 'setupcfg':{'path':'setup.cfg','label':'Missing Python package (setup.cfg)','logs':"ModuleNotFoundError: No module named 'httpx'",'source':'[options]\ninstall_requires =\n    idna==3.22\n','help':'Add a reviewed dependency to install_requires.'},
 'json':{'path':'package.json','label':'JSON syntax error (package.json)','logs':'npm ERR! EJSONPARSE package.json: Unexpected token }','source':'{\n  "name": "sample",\n  "private": true,\n}\n','help':'Remove a trailing comma only when the corrected file parses as strict JSON.'},
 'python':{'path':'src/app.py','label':'Python 3 print syntax (Python source)','logs':"src/app.py:1 SyntaxError: Missing parentheses in call to 'print'",'source':'print "Hello"\n','help':'Correct a literal Python print statement and verify that the resulting source parses.'},
 'dockerfile':{'path':'Dockerfile','label':'Incorrect build command (Dockerfile)','logs':'npm error Unknown command: build','source':'FROM node:22-slim\nRUN npm build\n','help':'Correct a single plain RUN build command. No Dockerfile is built in this demo.'},
 'makefile':{'path':'Makefile','label':'Incorrect build command (Makefile)','logs':'npm error Unknown command: build','source':'build:\n\tnpm build\n','help':'Correct a single literal command recipe without running make.'},
 'shell':{'path':'scripts/test.sh','label':'Missing test command (shell script)','logs':'pytest: command not found','source':'#!/bin/sh\npytest -q\n','help':'Correct a plain shell test command without executing the script.'},
 'typescript':{'path':'src/app.ts','label':'TypeScript runtime failure (inspection only)','logs':"src/app.ts:2 TypeError: Cannot read properties of null (reading 'length')",'source':'const items: string[] | null = null;\nconsole.log(items.length);\n','help':'Read a TypeScript source file and CI logs. This runtime error requires developer review; no automatic patch is invented.'},
}


def capabilities():
    return {'version':1,'one_file_per_repair':True,'inspection_suffixes':sorted(TEXT_SUFFIXES),
            'generic_text_inspection':True,'max_text_bytes':100_000,
            'named_files':['Dockerfile','Makefile','Jenkinsfile','pyproject.toml','setup.cfg'],
            'syntax_parsers':['Python AST (backend version)','strict JSON','TOML','INI'],
            'automatic_repairs':['Missing Python dependencies in requirements*.txt/.in, requirements/ files, PEP 621 pyproject.toml and setup.cfg',
                                 'Known npm/pytest command mistakes in GitHub workflow YAML, plain Dockerfile RUN, Makefile recipes and simple shell scripts',
                                 'Strict JSON trailing commas and literal Python print syntax, when the CI log names the file'],
            'limitations':'Other source types receive CI-log inspection only. Tests, generated files and lockfiles are inspection-only. No arbitrary code execution or general AI rewrite.',
            'demos':{key:{k:value for k,value in item.items() if k not in ('logs','source')} for key,item in DEMOS.items()}}
