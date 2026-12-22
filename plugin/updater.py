#!/usr/libexec/platform-python
"""Updates WeAreBoss from GitHub. Nothing is installed until root presses Update.
Commands: check [fresh] | update COMMIT | back"""
import sys, os, json, re, time, fcntl, shutil, subprocess, urllib.request, urllib.error
REPO = 'veerahulverma/weareboss'; BRANCH = 'main'
API = 'https://api.github.com/repos/' + REPO; RAW = 'https://raw.githubusercontent.com/' + REPO
HOME = '/usr/local/cpanel/whostmgr/docroot/cgi/weareboss'
DATA = '/var/cpanel/weareboss'; PREV = DATA + '/previous'; CACHE = DATA + '/update.json'; DONE = DATA + '/installed.json'
NEEDED = {'engine.py', 'index.cgi', 'updater.py', 'VERSION'}

class Problem(Exception): pass
def get(url, limit=1000000):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weareboss'}), timeout=8) as r: data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404: raise Problem('The GitHub repository %s was not found. It has to exist and be public.' % REPO)
        if e.code in (403, 429): raise Problem('GitHub is limiting requests right now. Try again in an hour.')
        raise Problem('GitHub answered with error %d.' % e.code)
    except OSError: raise Problem('GitHub could not be reached.')
    if len(data) > limit: raise Problem('A file on GitHub is too large.')
    return data
def api(path): return json.loads(get(API + path).decode())
def read(path):
    try:
        with open(path) as f: return json.load(f)
    except (FileNotFoundError, ValueError): return {}
def write(path, value):
    with open(path + '.new', 'w') as f: os.fchmod(f.fileno(), 0o600); json.dump(value, f)
    os.rename(path + '.new', path)
def local():
    out = {}
    for base, _, names in os.walk(HOME):
        for n in names:
            p = os.path.join(base, n)
            with open(p, 'rb') as f: out[os.path.relpath(p, HOME)] = f.read()
    return out
def version(files): return files.get('VERSION', b'?').decode('ascii', 'replace').strip()[:20]
def number(v): return [int(x) for x in re.findall(r'\d+', v)]
def blob(data):
    import hashlib
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()
def tree(commit):
    t = api('/git/trees/%s?recursive=1' % commit); out = {}
    for x in t['tree']:
        if not x['path'].startswith('plugin/') or x['type'] == 'tree': continue
        n = x['path'][7:]
        if x['type'] != 'blob' or x['mode'] == '120000' or not re.match(r'^[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*$', n): raise Problem('Unexpected file on GitHub: ' + n)
        out[n] = x['sha']
    if t.get('truncated') or len(out) > 200 or not NEEDED <= set(out): raise Problem('The plugin files on GitHub are not complete.')
    return out

def check(fresh):
    c = read(CACHE); mine = local(); state = sorted((n, blob(d)) for n, d in mine.items())
    if not fresh and c.get('at', 0) > time.time() - 300 and c.get('state') == [list(x) for x in state]: return c['result']
    commit = api('/commits/' + BRANCH)['sha']; theirs = tree(commit)
    r = {'commit': commit, 'available': False, 'changes': []}
    if dict(state) != theirs:
        r['files'] = sorted(n for n in set(theirs) | set(mine) if theirs.get(n) != dict(state).get(n))
        r['version'] = version({'VERSION': get('%s/%s/plugin/VERSION' % (RAW, commit))})
        # Only a higher number is an update, so older files on GitHub are never offered
        r['available'] = number(r['version']) > number(version(mine)); r['same_number'] = number(r['version']) == number(version(mine))
    if r['available']:
        have = read(DONE).get('commit'); log = []
        if have:
            try: log = api('/compare/%s...%s' % (have, commit))['commits'][::-1]
            except Problem: pass
        r['changes'] = [{'text': x['commit']['message'].split('\n')[0][:200], 'date': x['commit']['committer']['date'][:10]} for x in (log or api('/commits?sha=%s&path=plugin&per_page=5' % commit))[:20]]
    write(CACHE, {'at': time.time(), 'state': state, 'result': r}); return r

def test(folder):
    """The new files must at least compile and be able to read the current rules."""
    for base, _, names in os.walk(folder):
        for n in names:
            p = os.path.join(base, n)
            cmd = {'.cgi': ['/usr/local/cpanel/3rdparty/bin/perl', '-c', p], '.py': [sys.executable, '-c', 'import sys;compile(open(sys.argv[1]).read(),sys.argv[1],"exec")', p]}.get(os.path.splitext(n)[1])
            os.chmod(p, 0o700 if cmd else 0o600)
            if cmd and subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode: raise Problem('%s has an error, so nothing was changed.' % n)
    r = subprocess.run([folder + '/engine.py', 'status'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    try: ok = r.returncode == 0 and 'domains' in json.loads(r.stdout.decode())
    except (ValueError, TypeError): ok = False
    if not ok: raise Problem('The new version could not read your rules, so nothing was changed.')
def reapply():
    """Lets this version write the saved choices its own way. Versions before 1.7.0 cannot, and keep what is there."""
    with open(HOME + '/engine.py') as f:
        if "'apply'" not in f.read(): return True
    return subprocess.run([HOME + '/engine.py', 'apply'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60).returncode == 0
def swap(new):
    """Put folder `new` live and keep the running version in PREV."""
    old = HOME + '.old'; shutil.rmtree(old, ignore_errors=True)
    os.rename(HOME, old)
    try: os.rename(new, HOME)
    except OSError: os.rename(old, HOME); raise
    if not reapply():
        os.rename(HOME, new); os.rename(old, HOME); reapply()
        raise Problem('The new version could not apply your rules, so the earlier version is back.')
    shutil.rmtree(PREV, ignore_errors=True); shutil.copytree(old, PREV); shutil.rmtree(old)

def update(commit):
    if not re.fullmatch(r'[0-9a-f]{40}', commit): raise Problem('Unknown version.')
    # GitHub also answers for commits in other people's forks, so accept only the newest one on our branch
    if commit != api('/commits/' + BRANCH)['sha']: raise Problem('This is not the newest version. Check for updates again.')
    want = tree(commit); new = HOME + '.new'; shutil.rmtree(new, ignore_errors=True); os.mkdir(new, 0o755)
    try:
        for n, sha in want.items():
            data = get('%s/%s/plugin/%s' % (RAW, commit, n))
            if blob(data) != sha: raise Problem('%s did not download correctly, so nothing was changed.' % n)
            os.makedirs(os.path.dirname(os.path.join(new, n)), exist_ok=True)
            with open(os.path.join(new, n), 'wb') as f: f.write(data)
        test(new); before = read(DONE); swap(new)
    finally: shutil.rmtree(new, ignore_errors=True)
    write(DONE, {'commit': commit, 'previous': before.get('commit')})
def back():
    if not os.path.isdir(PREV): raise Problem('There is no earlier version to go back to.')
    new = HOME + '.new'; shutil.rmtree(new, ignore_errors=True); shutil.copytree(PREV, new)
    try: test(new); swap(new)
    finally: shutil.rmtree(new, ignore_errors=True)
    d = read(DONE); write(DONE, {'commit': d.get('previous'), 'previous': d.get('commit')})

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'; os.makedirs(DATA, 0o700, exist_ok=True)
    lock = open(DATA + '/update.lock', 'w'); fcntl.flock(lock, fcntl.LOCK_EX); r = {}
    try:
        if cmd == 'check': r = check('fresh' in sys.argv)
        elif cmd == 'update': update(sys.argv[2])
        elif cmd == 'back': back()
        else: raise Problem('Unknown command.')
    except Problem as e: r = {'error': str(e)}
    except Exception as e: r = {'error': 'The update did not finish (%s).' % type(e).__name__}
    r['installed'] = version(local()); r['can_go_back'] = os.path.isdir(PREV); print(json.dumps(r))
main()
