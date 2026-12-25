#!/usr/libexec/platform-python
"""WeAreBoss: port 80 redirect, Cloudflare address list and Cloudflare Tunnel watch.
Commands: status | https (JSON on stdin) | switch cfips|tunnel on|off | cfips | restart ID | apply | off
Cron runs: cron-cfips (daily) | cron-tunnel (every 10 minutes)"""
import sys, os, json, re, time, glob, pwd, fcntl, shlex, socket, ipaddress, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor
os.environ['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
DIR = '/var/cpanel/weareboss'; STATE = DIR + '/tasks.json'; SEEN = DIR + '/tunnels.json'; LAST = DIR + '/cfips.json'
LOG = '/var/log/weareboss.log'; CRON = '/etc/cron.d/weareboss'; CONF = '/etc/apache2/conf.d/weareboss-https.conf'
ME = '/usr/local/cpanel/whostmgr/docroot/cgi/weareboss/tasks.py'
EMPTY = {'https': {'on': False, 'off': []}, 'cfips': {'on': False}, 'tunnel': {'on': False}}
BASE = 'https://www.cloudflare.com/ips-v'
LIMITS = {4: (8, 10), 6: (4, 20)}                 # fewest ranges to accept, widest range to accept
CHECK = '/.well-known/weareboss-check'            # on port 80 this redirects to an address with MARK in it
MARK = 'weareboss-port-80'                        # a redirect, because a site can replace an error page with its own

class Problem(Exception): pass
def run(*cmd, limit=60):
    try: p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limit)
    except subprocess.TimeoutExpired: raise Problem('%s took too long.' % cmd[0])
    out = p.stdout.decode('utf-8', 'replace')
    if p.returncode: raise Problem('%s: %s' % (os.path.basename(cmd[0]), hide(out.strip()[-300:]) or 'failed'))
    return out
def hide(t): return re.sub(r'eyJ[A-Za-z0-9+/=_-]{20,}', '[hidden]', t)
def read(path, empty):
    try:
        with open(path) as f: return json.load(f)
    except (FileNotFoundError, ValueError): return empty
def put(path, text, mode):
    with open(path + '.new', 'w', newline='') as f: os.fchmod(f.fileno(), mode); f.write(text); f.flush(); os.fsync(f.fileno())
    os.rename(path + '.new', path)
def save(path, value): put(path, json.dumps(value, indent=1), 0o600)
def load():
    s = read(STATE, {}); return {k: dict(v, **s.get(k, {})) for k, v in EMPTY.items()}
def lock(name, wait=True):
    f = open('%s/%s.lock' % (DIR, name), 'w')
    try: fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except OSError: return None
    return f
def log(text):
    with open(LOG, 'a') as f: os.fchmod(f.fileno(), 0o600); f.write(time.strftime('%Y-%m-%d %H:%M ') + text + '\n')
def events():
    try:
        with open(LOG) as f: return [l.strip() for l in f.readlines()[-8:]][::-1]
    except FileNotFoundError: return []
def contact():
    with open('/etc/wwwacct.conf') as f: m = re.search(r'^CONTACTEMAIL[ \t]+(\S+)', f.read(), re.M)
    return m.group(1) if m else ''
def mail(subject, text):
    if not contact(): return
    subprocess.run(['/usr/sbin/sendmail', '-t'], input=('To: %s\nFrom: root@%s\nSubject: %s\nContent-Type: text/plain; charset=utf-8\n\n%s\n' % (contact(), socket.gethostname(), subject, text)).encode(), timeout=60)
def domains():
    with open('/etc/trueuserdomains') as f: d = {l.split(':')[0].strip().lower() for l in f if ':' in l}
    return sorted(x for x in d if re.match(r'^[a-z0-9.-]+$', x))
def reload_apache():
    run('httpd', '-t'); run('/usr/local/cpanel/scripts/restartsrv_httpd', '--graceful')

# ---- Port 80 redirect
def conf(off, all_off=False):
    skip = ''.join('    RewriteCond %%{HTTP_HOST} !(^|\\.)%s(:\\d+)?$ [NC]\n' % re.escape(d).replace('\\-', '-') for d in sorted(off))
    head = '''# Written by WeAreBoss (WHM > Plugins > WeAreBoss). Edits here are lost
<IfModule rewrite_module>
    RewriteEngine On
    # Tells the plugin whether Cloudflare reaches a domain on port 80
    RewriteCond %{SERVER_PORT} =80
    RewriteRule ^/\\.well-known/weareboss-check https://%{HTTP_HOST}/.well-known/weareboss-port-80 [R=302,L]
'''
    if all_off: return head + '</IfModule>\n'
    return head + '''    RewriteCond %{SERVER_PORT} =80
    # Not for Apache's own error pages
    RewriteCond %{ENV:REDIRECT_STATUS} ^$
    # Certificate checks need port 80
    RewriteCond %{REQUEST_URI} !^/\\.well-known/(acme-challenge|pki-validation|cpanel-dcv)(/|$)
    # WHM reads the Apache status page here, from inside the server only
    RewriteCond %{REMOTE_ADDR} !^(127\\.0\\.0\\.1|::1)$
''' + skip + '''    RewriteRule ^ - [E=TO_HTTPS:1]
    RewriteCond %{ENV:TO_HTTPS} =1
    RewriteCond %{REQUEST_METHOD} ^(GET|HEAD)$
    RewriteCond %{HTTP_HOST} ^([^:]+)
    RewriteRule ^ https://%1%{REQUEST_URI} [R=301,L]
    # Other methods: 308 keeps the method and the sent data
    RewriteCond %{ENV:TO_HTTPS} =1
    RewriteCond %{HTTP_HOST} ^([^:]+)
    RewriteRule ^ https://%1%{REQUEST_URI} [R=308,L]
    RewriteCond %{ENV:TO_HTTPS} =1
    RewriteRule ^ - [F]
</IfModule>
'''
def write_conf(text):
    """None removes the file. Apache keeps its earlier rules if the new ones are not valid."""
    try:
        with open(CONF) as f: old = f.read()
    except FileNotFoundError: old = None
    if text == old: return
    def place(t):
        if t is None:
            if os.path.exists(CONF): os.unlink(CONF)
        else: put(CONF, t, 0o644)
    place(text)
    try: reload_apache()
    except Exception:
        place(old); raise
def browse(d, path, *more):
    p = subprocess.run(['curl', '-s', '-m', '12', '-A', 'Mozilla/5.0 (WeAreBoss check)', '-o', '/dev/null', '-D', '-'] + list(more) + ['https://%s%s' % (d, path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return p.returncode, p.stdout.decode('latin-1').lower()
def arrives(d):
    """'80' = Cloudflare sends https visitors of this domain to port 80, so a redirect would loop."""
    code, out = browse(d, '%s-%d' % (CHECK, time.time()))
    if re.search(r'^location:.*' + MARK, out, re.M): return '80'
    return '?' if code or 'cf-mitigated' in out else '443'
def loops(d): return browse(d, '/?weareboss=%d' % time.time(), '-L', '--max-redirs', '8')[0] == 47
def https(want):
    s = load(); old = s['https']; known = domains(); off = sorted(set(want.get('off', [])))
    if not set(off) <= set(known): raise Problem('Unknown domain.')
    if not want.get('on'):
        write_conf(None); s['https'] = {'on': False, 'off': off}; save(STATE, s); log('Redirect: turned off'); return {}
    was = (lambda d: old['on'] and d not in old['off'])
    fresh = [d for d in known if d not in off and not was(d)]; found = {}
    if fresh:
        # The check rule has to be live before new domains are tested. Redirects stay as they were until then
        if not old['on']: write_conf(conf([], all_off=True))
        time.sleep(2)
        with ThreadPoolExecutor(12) as pool: found = dict(zip(fresh, pool.map(arrives, fresh)))
    left = [d for d in fresh if found[d] == '80']; off = sorted(set(off) | set(left))
    write_conf(conf(off)); new = [d for d in fresh if d not in left]
    if new:                                       # second look, now that the redirect is live
        time.sleep(2)
        with ThreadPoolExecutor(12) as pool: bad = [d for d, l in zip(new, pool.map(loops, new)) if l]
        if bad: left = sorted(left + bad); off = sorted(set(off) | set(bad)); write_conf(conf(off))
    s['https'] = {'on': True, 'off': off}; save(STATE, s)
    log('Redirect: on' + (', except ' + ', '.join(off) if off else ' for every domain'))
    return {'left': left, 'unsure': [d for d in fresh if found[d] == '?' and d not in left]}

# ---- Cloudflare address list
def entries(v, permanent): return set(run('firewall-cmd', *(['--permanent'] if permanent else []), '--ipset=cloudflare%d' % v, '--get-entries').split())
def ready():
    have = run('firewall-cmd', '--permanent', '--get-ipsets').split()
    return 'cloudflare4' in have and 'cloudflare6' in have
def guarded():
    r = run('firewall-cmd', '--list-rich-rules')
    return all(re.search(r'port port="%s" protocol="tcp" (drop|reject)' % p, r) for p in ('80', '443'))
def fetch(v):
    text = run('curl', '-fsSL', '--retry', '3', '--retry-delay', '5', '-m', '20', '%s%d%s' % (BASE, v, '/' if BASE.startswith('http') else ''), limit=100)
    few, wide = LIMITS[v]
    try: nets = {str(ipaddress.ip_network(l.strip())) for l in text.splitlines() if l.strip()}
    except ValueError: raise Problem('The IPv%d list from Cloudflare is not a list of addresses.' % v)
    if len(nets) < few: raise Problem('The IPv%d list from Cloudflare has only %d ranges.' % (v, len(nets)))
    for n in map(ipaddress.ip_network, nets):
        if n.version != v or n.prefixlen < wide: raise Problem('The IPv%d list from Cloudflare has an unexpected range: %s' % (v, n))
    old = entries(v, True)
    if len(old - nets) > len(old) / 2: raise Problem('The new IPv%d list drops more than half of the current ranges.' % v)
    return nets, old
def apache_list(new, old):
    """Only touches Cloudflare lines. Other trusted proxies in the same file stay."""
    before = {}
    for path in glob.glob('/etc/apache2/conf.d/*.conf') + glob.glob('/etc/apache2/conf.d/includes/*.conf'):
        with open(path, newline='') as f: text = f.read()
        eol = '\r\n' if '\r\n' in text else '\n'; out = []; seen = set(); spot = None
        for line in text.splitlines(True):
            m = re.match(r'(\s*)RemoteIPTrustedProxy\s+(\S+/\d+)\s*$', line)
            if m and m.group(2) in old | new:
                spot = (len(out), m.group(1))
                if m.group(2) not in new: continue
                seen.add(m.group(2)); spot = (len(out) + 1, m.group(1))
            out.append(line)
        if spot and new - seen:
            if spot[0] and not out[spot[0] - 1].endswith('\n'): out[spot[0] - 1] += eol
            out[spot[0]:spot[0]] = ['%sRemoteIPTrustedProxy %s%s' % (spot[1], n, eol) for n in sorted(new - seen)]
        if ''.join(out) != text: before[path] = text; put(path, ''.join(out), os.stat(path).st_mode & 0o777)
    if not before: return []
    try: reload_apache()
    except Exception:
        for path, text in before.items(): put(path, text, os.stat(path).st_mode & 0o777)
        raise
    return ['Apache list updated']
def cfips():
    try:
        if not ready(): raise Problem('The firewall sets cloudflare4 and cloudflare6 do not exist on this server.')
        got = {v: fetch(v) for v in (4, 6)}       # both must be good before anything changes
        done = apache_list(got[4][0] | got[6][0], got[4][1] | got[6][1])
        for v in (4, 6):
            for permanent in (False, True):
                have = entries(v, permanent); new = got[v][0]
                for flag, items in (('add', new - have), ('remove', have - new)):   # add first, so nobody is cut off
                    for n in sorted(items):
                        run('firewall-cmd', *(['--permanent'] if permanent else []), '--ipset=cloudflare%d' % v, '--%s-entry=%s' % (flag, n))
                        done.append(('added ' if flag == 'add' else 'removed ') + n)
        done = list(dict.fromkeys(done)); save(LAST, {'at': int(time.time()), 'ok': True, 'text': ', '.join(done) or 'No change'})
        if done: log('Cloudflare list: ' + ', '.join(done)); mail('Cloudflare address list updated', 'Ports 80 and 443 now accept the new Cloudflare list.\n\n' + '\n'.join(done))
    except Exception as e:
        save(LAST, {'at': int(time.time()), 'ok': False, 'text': str(e)}); log('Cloudflare list: not updated. %s' % e)
        raise

# ---- Cloudflare Tunnel
def tunnels():
    """Enabled cloudflared services, and cloudflared started by any account's saved PM2 list."""
    out = []
    for l in run('systemctl', 'list-unit-files', 'cloudflared*.service', '--no-legend', '--no-pager').splitlines():
        f = l.split()
        if len(f) > 1 and f[1] == 'enabled' and 'update' not in f[0]: out.append({'id': 'service:' + f[0], 'name': f[0][:-8], 'where': 'System service', 'unit': f[0]})
    for p in sorted(glob.glob('/home/*/.pm2/dump.pm2')):
        user = p.split('/')[2]
        try: uid = pwd.getpwnam(user).pw_uid; items = read(p, [])
        except (KeyError, OSError, UnicodeDecodeError): continue
        for a in items if isinstance(items, list) else []:
            if not isinstance(a, dict) or os.path.basename(str(a.get('pm_exec_path'))) != 'cloudflared': continue
            name = str(a.get('name')); args = a.get('args') or []
            if re.match(r'^[A-Za-z0-9_][A-Za-z0-9_. -]{0,60}$', name): out.append({'id': 'pm2:%s:%s' % (user, name), 'name': name, 'where': 'PM2, account ' + user, 'user': user, 'uid': uid, 'args': [str(x) for x in args] if isinstance(args, list) else str(args).split()})
    return out
def pid(t):
    if 'unit' in t: return int(run('systemctl', 'show', '-p', 'MainPID', t['unit']).strip().split('=')[1] or 0)
    for p in filter(str.isdigit, os.listdir('/proc')):
        try:
            if os.stat('/proc/' + p).st_uid != t['uid']: continue
            with open('/proc/%s/cmdline' % p) as f: c = f.read().split('\0')[:-1]
        except OSError: continue
        if c and os.path.basename(c[0]) == 'cloudflared' and c[1:] == t['args']: return int(p)
    return 0
def ask(port, path):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%s%s' % (port, path), timeout=4) as r: return json.loads(r.read(500000).decode())
    except Exception: return None
def look(t):
    """Healthy = running and holding at least one connection to Cloudflare. Returns (up, names)."""
    p = pid(t)
    if not p: return False, None
    for port in re.findall(r'127\.0\.0\.1:(\d+)\s.*pid=%d,' % p, run('ss', '-Hlntp')):
        r = ask(port, '/ready')
        if r and r.get('readyConnections', 0) > 0:
            c = ask(port, '/config') or {}
            return True, [str(i['hostname']) for i in (c.get('config') or {}).get('ingress') or [] if i.get('hostname')]
    return False, None
def start(t):
    if 'unit' in t: subprocess.run(['systemctl', 'reset-failed', t['unit']], stderr=subprocess.DEVNULL); run('systemctl', 'restart', t['unit'])
    else: run('runuser', '-l', t['user'], '-c', 'pm2 restart ' + shlex.quote(t['name']))
def wait_up(t, tries):
    for i in range(tries):
        up, names = look(t)
        if up: return True, names
        time.sleep(5)
    return False, None
def recent(t):
    try: return hide(run('journalctl', '-u', t['unit'], '--no-pager', '-o', 'cat', '-n', '15') if 'unit' in t else run('runuser', '-l', t['user'], '-c', 'pm2 logs %s --nostream --lines 15' % shlex.quote(t['name']), limit=20))
    except Problem as e: return str(e)
def watch():
    seen = read(SEEN, {}); seen = {t['id']: seen.get(t['id'], {}) for t in tunnels()}
    for t in tunnels():
        me = seen.setdefault(t['id'], {}); up, names = wait_up(t, 4)   # a short reconnect is not a fault
        if not up:
            log('Tunnel %s: down, starting it' % t['name']); said = ''
            try: start(t)
            except Problem as e: said = str(e)
            up, names = wait_up(t, 8)
            log('Tunnel %s: %s' % (t['name'], 'running again' if up else 'still down after a restart'))
        if up: me.update(names=names, mailed=0)
        elif time.time() - me.get('mailed', 0) >= 3600:
            mail('Cloudflare Tunnel is down: ' + t['name'], '''%s (%s) is down on %s and did not come back after an automatic restart.

Affected: %s

The server tries again every 10 minutes. While it stays down you get one email an hour.

Restart result: %s

Last log lines:
%s''' % (t['name'], t['where'], socket.gethostname(), ', '.join(me.get('names') or []) or 'not known', said or 'no message', '\n'.join(l[:300] for l in recent(t).splitlines())))
            me['mailed'] = int(time.time())
        save(SEEN, seen)

# ---- Switches and status
def cron(s):
    lines = ''
    if s['tunnel']['on']: lines += '*/10 * * * * root [ -x %s ] && %s cron-tunnel >/dev/null 2>&1\n' % (ME, ME)
    if s['cfips']['on']: lines += '20 4 * * * root [ -x %s ] && %s cron-cfips >/dev/null 2>&1\n' % (ME, ME)
    if lines: put(CRON, '# Written by WeAreBoss. Change it in WHM > Plugins > WeAreBoss\n' + lines, 0o644)
    elif os.path.exists(CRON): os.unlink(CRON)
def switch(what, to):
    if what not in ('cfips', 'tunnel') or to not in ('on', 'off'): raise Problem('Unknown choice.')
    s = load()
    if what == 'cfips' and to == 'on' and not ready(): raise Problem('The firewall sets cloudflare4 and cloudflare6 do not exist on this server.')
    s[what]['on'] = to == 'on'; cron(s); save(STATE, s)
    log('%s: turned %s' % ({'cfips': 'Daily list update', 'tunnel': 'Tunnel watch'}[what], to))
def status():
    s = load(); s['domains'] = domains(); s['contact'] = contact(); s['events'] = events()
    s['cfips']['ready'] = ready(); s['cfips']['last'] = read(LAST, None)
    if s['cfips']['ready']: s['cfips'].update(v4=len(entries(4, False)), v6=len(entries(6, False)), guarded=guarded())
    seen = read(SEEN, {}); s['tunnel']['items'] = []
    for t in tunnels():
        up, names = look(t)
        s['tunnel']['items'].append({'id': t['id'], 'name': t['name'], 'where': t['where'], 'up': up, 'names': names if up else seen.get(t['id'], {}).get('names') or []})
    return s

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'; os.makedirs(DIR, 0o700, exist_ok=True); extra = {}
    try:
        if cmd == 'cron-tunnel':
            held = lock('tunnel', wait=False)
            if held and load()['tunnel']['on']: watch()
            return
        if cmd == 'cron-cfips':
            held = lock('tasks')
            if load()['cfips']['on']:
                try: cfips()
                except Exception as e: mail('Cloudflare address list was not updated', 'The daily update failed. The earlier list is still in use.\n\n%s\n\nIt tries again tomorrow.' % e)
            return
        if cmd != 'status': held = lock('tasks')
        if cmd == 'https': extra = https(json.load(sys.stdin))
        elif cmd == 'switch': switch(sys.argv[2], sys.argv[3])
        elif cmd == 'cfips': cfips()
        elif cmd == 'restart':
            t = [x for x in tunnels() if x['id'] == sys.argv[2]]
            if not t: raise Problem('This tunnel was not found.')
            busy = lock('tunnel', wait=False)
            if not busy: raise Problem('The tunnels are being checked right now. Try again in a minute.')
            start(t[0]); time.sleep(2); up, _ = wait_up(t[0], 6); log('Tunnel %s: restarted by hand, %s' % (t[0]['name'], 'running' if up else 'still down'))
            if not up: raise Problem('%s did not come back. Its log on the server says why.' % t[0]['name'])
        elif cmd == 'apply':
            s = load(); cron(s)
            if s['https']['on']: write_conf(conf(s['https']['off']))
            return
        elif cmd == 'off': write_conf(None); cron(EMPTY); save(STATE, dict(load(), **EMPTY)); return
        elif cmd != 'status': raise Problem('Unknown command.')
    except Problem as e:
        if cmd in ('apply', 'off'): raise SystemExit(str(e))
        extra = {'error': str(e)}
    print(json.dumps(dict(status(), **extra)))
main()
