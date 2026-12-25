#!/usr/libexec/platform-python
"""WeAreBoss: which main domains may open WHM (2087) and cPanel (2083).
Per domain and port: allow (default), host (main domain only, subdomains blocked) or block.
Once anything is blocked, a connection that names no domain of this server is refused too.
Commands: status | save (JSON on stdin) | apply (saved choices again) | off | print"""
import sys, os, json, fcntl, socket, subprocess
DIR = '/var/cpanel/weareboss'; STATE = DIR + '/rules.json'
CHAIN = 'WAB_PORTS'; SPARE = 'WAB_SPARE'; PORTS = {'whm': '2087', 'cpanel': '2083'}
EMPTY = {'rules': {}}
# Connection marks: NEW = no name checked yet, OK = may talk to cPanel
NEW, OK = '0x57410000/0xffff0000', '0x57420000/0xffff0000'

def host(): return os.environ.get('WAB_HOST') or socket.gethostname().lower()
def domains():
    with open('/etc/trueuserdomains') as f:
        return sorted({l.split(':')[0].strip().lower() for l in f if ':' in l})
def load():
    try:
        with open(STATE) as f: s = json.load(f)
        return s if 'rules' in s else dict(EMPTY)
    except FileNotFoundError: return dict(EMPTY)
def store(s):
    os.makedirs(DIR, 0o700, exist_ok=True)
    with open(STATE + '.new', 'w') as f:
        os.fchmod(f.fileno(), 0o600); json.dump(s, f, indent=1); f.flush(); os.fsync(f.fileno())
    os.rename(STATE + '.new', STATE)

def rules(s):
    """Rules inside our own chain, in order. Empty list = nothing is blocked."""
    if not s['rules']: return []
    text = lambda t: ['-m', 'string', '--algo', 'bm', '--icase', '--string', t]
    # In the TLS hello a name is sent as: 00, two length bytes, name. So this matches the exact name only
    exact = lambda d: ['-m', 'string', '--algo', 'bm', '--icase', '--hex-string', '|00%04x|%s' % (len(d), d)]
    # The server's own address always stays open, so WHM cannot lock itself out
    setmark = lambda m: ['-j', 'CONNMARK', '--set-xmark', m]
    ismark = lambda m: ['-m', 'connmark', '--mark', m]
    # The empty ACK that ends the TCP handshake is held back. The kernel then hands the connection to
    # cPanel only when the first data packet is let through, so a blocked one never starts a process.
    syn = ['-p', 'tcp', '-m', 'tcp', '--syn']
    first = [syn + setmark(NEW), syn + ['-j', 'RETURN']]
    last = [['-p', 'tcp', '-m', 'tcp', '--tcp-flags', 'SYN,FIN,RST,PSH,ACK', 'ACK', '-m', 'length', '--length', '0:100'] + ismark(NEW) + ['-j', 'DROP'],
            # No known name was sent (Cloudflare leaves it out for some domains), so nobody can tell where it is going
            ['-p', 'tcp'] + ismark(NEW) + ['-j', 'REJECT', '--reject-with', 'tcp-reset']]
    keep, stop = [text(host()) + setmark(OK), text(host()) + ['-j', 'RETURN']], []
    for d in sorted(set(domains()) | set(s['rules'])):
        for p in sorted(PORTS):
            mode = s['rules'].get(d, {}).get(p, 'allow')
            port = ['-p', 'tcp', '-m', 'tcp', '--dport', PORTS[p]]
            if mode == 'host': keep += [port + exact(d) + setmark(OK), port + exact(d) + ['-j', 'RETURN']]
            if mode == 'allow':
                for m in (exact(d), text('.' + d)): keep += [port + m + setmark(OK), port + m + ['-j', 'RETURN']]
                continue
            # The name itself and its subdomains, but not other names that only end the same way
            for m in (exact(d), text('.' + d)): stop.append(port + m + ['-j', 'REJECT', '--reject-with', 'tcp-reset'])
    return first + keep + stop + last
def jump(chain): return ['!', '-i', 'lo', '-p', 'tcp', '-m', 'multiport', '--dports', '2083,2087', '-j', chain]

def drop(t, v, chain):
    if t.queryRule(v, 'filter', 'INPUT', 0, jump(chain)): t.removeRule(v, 'filter', 'INPUT', 0, jump(chain))
    for prio, args in list(t.getRules(v, 'filter', chain)): t.removeRule(v, 'filter', chain, int(prio), list(args))
    if t.queryChain(v, 'filter', chain): t.removeChain(v, 'filter', chain)
def fill(t, v, chain, want):
    drop(t, v, chain); t.addChain(v, 'filter', chain)
    for i, a in enumerate(want): t.addRule(v, 'filter', chain, i, a)
    t.addRule(v, 'filter', 'INPUT', 0, jump(chain))
def apply(s):
    from firewall.client import FirewallClient
    fw = FirewallClient(); want = rules(s); saved = fw.config().direct()
    for t in (saved, fw):                       # saved copy first, then the running one
        for v in ('ipv4', 'ipv6'):
            # A second chain guards the ports while the main one is rebuilt, so they are never open in between
            if want and t is fw and t.queryRule(v, 'filter', 'INPUT', 0, jump(CHAIN)): fill(t, v, SPARE, want)
            if want: fill(t, v, CHAIN, want)
            else: drop(t, v, CHAIN)
            drop(t, v, SPARE)

def change(new, old):
    try: apply(new)
    except Exception:
        apply(old); raise
    store(new)

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'print':
        for a in rules(json.load(sys.stdin)): print(json.dumps(a))
        return
    os.makedirs(DIR, 0o700, exist_ok=True)
    lock = open(DIR + '/lock', 'w'); fcntl.flock(lock, fcntl.LOCK_EX)
    old = load()
    if cmd == 'save':
        req = json.load(sys.stdin); known = domains()
        new = {d: {p: m for p, m in v.items() if m != 'allow'} for d, v in req['rules'].items()}
        new = {d: v for d, v in new.items() if v}
        if any(d not in known or not set(v) <= set(PORTS) or not set(v.values()) <= {'host', 'block'} for d, v in new.items()):
            raise SystemExit('unknown domain, port or choice')
        change({'rules': new}, old)
    elif cmd == 'apply':
        change(old, old)
        more = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tasks.py')   # the other pages' choices
        if subprocess.run([more, 'apply'], stdout=subprocess.DEVNULL).returncode: raise SystemExit('the redirect or the scheduled checks could not be applied')
    elif cmd == 'off': change(dict(EMPTY), old)
    elif cmd != 'status': raise SystemExit('unknown command')
    s = load()
    s.update(host=host(), domains=domains()); print(json.dumps(s))
main()
