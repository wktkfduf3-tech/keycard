"""Read C/C++ sources of a QNX system and find what each process needs:
abilities (with subranges), channels it provides and channels it opens."""
import ast
import configparser
import fnmatch
import os
import re
from dataclasses import dataclass, field

SRC_EXT = (".c", ".cc", ".cpp", ".cxx", ".h", ".hpp")


@dataclass
class Site:
    file: str
    line: int
    text: str


@dataclass
class Need:
    ability: str
    sub: list            # list of (lo, hi) int tuples; empty = no subrange known
    site: Site


@dataclass
class Process:
    name: str
    type: str
    user: str = "root"
    files: list = field(default_factory=list)
    needs: list = field(default_factory=list)
    provides: list = field(default_factory=list)   # (kind, path, Site) kind = name | path | link
    opens: list = field(default_factory=list)      # (kind, path, Site)
    notes: list = field(default_factory=list)


# ---------------------------------------------------------------- lexing
def strip_comments(text):
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+(.+?)[ \t]*$", re.M)


def defines_of(text):
    return {m.group(1): m.group(2) for m in DEFINE.finditer(text)}


def split_args(s):
    args, depth, cur, i = [], 0, [], 0
    while i < len(s):
        c = s[i]
        if c in "\"'":
            j = i + 1
            while j < len(s) and s[j] != c:
                j += 2 if s[j] == "\\" else 1
            cur.append(s[i:j + 1])
            i = j + 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    if "".join(cur).strip():
        args.append("".join(cur).strip())
    return args


def mask_strings(text):
    """same length, string and char literal contents blanked (quotes kept)"""
    out, i, n = list(text), 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                if text[j] == "\\":
                    out[j] = " "
                    j += 1
                    if j < n:
                        out[j] = " "
                    j += 1
                    continue
                out[j] = " "
                j += 1
            i = j + 1
        else:
            i += 1
    return "".join(out)


def calls(text, names):
    """yield (name, args, line, snippet) for every call of one of names (not inside literals)"""
    masked = mask_strings(text)
    rx = re.compile(r"(?<![\w.>])(" + "|".join(map(re.escape, names)) + r")\s*\(")
    for m in rx.finditer(masked):
        i, depth = m.end(), 1
        while i < len(masked) and depth:
            c = masked[i]
            depth += c == "("
            depth -= c == ")"
            i += 1
        inner = text[m.end():i - 1]
        line = text.count("\n", 0, m.start()) + 1
        snippet = re.sub(r"\s+", " ", text[m.start():i])[:90]
        yield m.group(1), split_args(inner), line, snippet


def resolve(expr, defs, depth=0):
    expr = expr.strip()
    if depth < 8:
        expr = re.sub(r"\b[A-Za-z_]\w*\b",
                      lambda m: "(" + resolve(defs[m.group(0)], defs, depth + 1) + ")" if m.group(0) in defs else m.group(0),
                      expr)
    return expr


_INT_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.LShift,
              ast.RShift, ast.BitOr, ast.BitAnd, ast.Invert, ast.USub, ast.UAdd, ast.FloorDiv)


def eval_int(expr, defs):
    e = resolve(expr, defs)
    e = re.sub(r"\(\s*(?:const\s+)?(?:unsigned\s+|signed\s+)?(?:u?int\d+_t|uintptr_t|intptr_t|off_t|off64_t|size_t|"
               r"long\s+long|long|int|short|char|unsigned|paddr_t|uint64_t)\s*\)", "", e)
    e = re.sub(r"\b(0[xX][0-9a-fA-F]+|\d+)[uUlL]+\b", r"\1", e)
    e = re.sub(r"\bhtons\s*\(", "(", e)
    e = e.replace("/", "//")
    try:
        tree = ast.parse(e, mode="eval")
    except SyntaxError:
        return None
    if not all(isinstance(n, _INT_NODES) for n in ast.walk(tree)):
        return None
    try:
        v = eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}})
    except Exception:
        return None
    return v if isinstance(v, int) else None


def eval_str(expr, defs):
    e = resolve(expr, defs)
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', e)
    return "".join(parts) if parts else None


def has(expr, *tokens):
    return any(re.search(r"\b" + re.escape(t) + r"\b", expr) for t in tokens)


# ---------------------------------------------------------------- rules
PRIO_CALLS = ("pthread_setschedparam", "pthread_setschedprio", "sched_setparam", "sched_setscheduler",
              "SchedSet", "setprio", "pthread_mutexattr_setprioceiling", "pthread_mutex_setprioceiling")
SPAWN_CALLS = ("posix_spawn", "posix_spawnp", "spawn", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnp",
               "spawnv", "spawnve", "spawnvp", "spawnvpe", "execl", "execle", "execlp", "execv", "execve",
               "execvp", "execvpe", "system", "popen")
ALL_CALLS = PRIO_CALLS + SPAWN_CALLS + (
    "ThreadCtl", "ThreadCtl_r", "InterruptAttachEvent", "InterruptAttachThread", "mmap_device_memory",
    "mmap_device_io", "mmap", "mmap64", "mprotect", "shm_ctl", "shm_ctl_special", "mlock", "mlockall",
    "clock_settime", "settimeofday", "ClockAdjust", "setuid", "seteuid", "setreuid", "setgid", "setegid",
    "setregid", "setgroups", "fork", "kill", "sigqueue", "SignalKill", "sysmgr_reboot", "resmgr_attach",
    "pathmgr_symlink", "ChannelCreate", "ChannelCreate_r", "name_attach", "dispatch_create",
    "dispatch_create_channel", "name_open", "open", "fopen", "setrlimit", "chroot", "TraceEvent",
    "procmgr_event_trigger", "procmgr_ability_create", "socket", "setsockopt", "SchedCtl")


def scan_text(proc, path, raw):
    text = strip_comments(raw)
    defs = defines_of(text)
    rel = path

    def need(ability, site, sub=()):
        proc.needs.append(Need(ability, list(sub), site))

    prios = sorted({v for v in (eval_int(m.group(1), defs) for m in
                                re.finditer(r"sched_priority\s*=\s*([^;,}]+)", text)) if v is not None})
    for name, args, line, snip in calls(text, ALL_CALLS):
        s = Site(rel, line, snip)
        a = args + [""] * 6
        if name in ("ThreadCtl", "ThreadCtl_r") and has(a[0], "_NTO_TCTL_IO", "_NTO_TCTL_IO_PRIV", "_NTO_TCTL_IO_LEVEL"):
            need("io", s)
        elif name in ("InterruptAttachEvent", "InterruptAttachThread"):
            irq = eval_int(a[0], defs)
            need("interrupt", s, [(irq, irq)] if irq is not None else [])
        elif name == "mmap_device_memory":
            ln, phys = eval_int(a[1], defs), eval_int(a[4], defs)
            need("mem_phys", s, [(phys, phys + ln - 1)] if ln and phys is not None else [])
            if has(a[2], "PROT_EXEC"):
                need("prot_write_and_exec", s)
        elif name == "mmap_device_io":
            ln, base = eval_int(a[0], defs), eval_int(a[1], defs)
            need("mem_phys", s, [(base, base + ln - 1)] if ln and base is not None else [])
        elif name in ("mmap", "mmap64"):
            if has(a[3], "MAP_PHYS") and not has(a[3], "MAP_ANON", "MAP_ANONYMOUS"):
                ln, off = eval_int(a[1], defs), eval_int(a[5], defs)
                need("mem_phys", s, [(off, off + ln - 1)] if ln and off is not None else [])
            if has(a[3], "MAP_FIXED"):
                need("map_fixed", s)
            if has(a[2], "PROT_EXEC"):
                need("prot_write_and_exec" if has(a[2], "PROT_WRITE") else "prot_exec", s)
        elif name == "mprotect" and has(a[2], "PROT_EXEC"):
            need("prot_write_and_exec" if has(a[2], "PROT_WRITE") else "prot_exec", s)
        elif name in ("shm_ctl", "shm_ctl_special"):
            if name == "shm_ctl_special":
                need("mem_special", s)
            if has(a[1], "SHMCTL_PHYS"):
                base, ln = eval_int(a[2], defs), eval_int(a[3], defs)
                need("mem_phys", s, [(base, base + ln - 1)] if ln and base is not None else [])
        elif name in ("mlock", "mlockall"):
            need("mem_lock", s)
        elif name in PRIO_CALLS:
            vals = []
            if name in ("pthread_setschedprio", "setprio"):
                v = eval_int(a[1], defs)
                vals = [v] if v is not None else []
            vals = vals or prios
            need("priority", s, [(min(vals), max(vals))] if vals else [])
        elif name in ("clock_settime", "settimeofday", "ClockAdjust"):
            need("clockset", s)
        elif name in ("setuid", "seteuid", "setreuid"):
            v = eval_int(a[0], defs)
            need("setuid", s, [(v, v)] if v is not None else [])
        elif name in ("setgid", "setegid", "setregid", "setgroups"):
            v = eval_int(a[0], defs) if name != "setgroups" else None
            need("setgid", s, [(v, v)] if v is not None else [])
        elif name == "fork":
            need("fork", s)
        elif name in SPAWN_CALLS:
            need("spawn", s)
        elif name in ("kill", "sigqueue", "SignalKill"):
            sig = eval_int(a[1] if name != "SignalKill" else a[3], defs)
            if sig is None:
                sig = {"SIGTERM": 15, "SIGKILL": 9, "SIGINT": 2, "SIGHUP": 1, "SIGUSR1": 16, "SIGUSR2": 17}.get(
                    (a[1] if name != "SignalKill" else a[3]).strip())
            if sig != 0:
                need("signal", s, [(sig, sig)] if sig is not None else [])
        elif name == "sysmgr_reboot":
            need("reboot", s)
        elif name == "resmgr_attach":
            p = eval_str(a[2], defs)
            need("pathspace", s)
            if p:
                proc.provides.append(("path", p, s))
        elif name == "pathmgr_symlink":
            need("pathspace", s)
            p = eval_str(a[1], defs)
            if p:
                proc.provides.append(("link", p, s))
        elif name in ("ChannelCreate", "ChannelCreate_r"):
            if not has(a[0], "_NTO_CHF_PRIVATE"):
                need("public_channel", s)
        elif name in ("dispatch_create", "dispatch_create_channel"):
            need("public_channel", s)
        elif name == "name_attach":
            need("public_channel", s)
            p = eval_str(a[1], defs)
            if p:
                proc.provides.append(("name", p, s))
        elif name == "name_open":
            p = eval_str(a[0], defs)
            if p:
                proc.opens.append(("name", p, s))
        elif name in ("open", "fopen"):
            p = eval_str(a[0], defs)
            if p and p.startswith("/dev/"):
                proc.opens.append(("path", p, s))
        elif name == "setrlimit":
            need("rlimit", s)
        elif name == "chroot":
            need("chroot", s)
        elif name == "TraceEvent":
            need("trace", s)
        elif name == "procmgr_event_trigger":
            need("event", s)
        elif name == "procmgr_ability_create":
            need("able_create", s)
        elif name == "SchedCtl" and has(a[0], "SCHED_CONFIGURE"):
            need("schedule", s)
        elif name == "socket" and has(a[1], "SOCK_RAW"):
            need("network/rawsocket", s)
        elif name == "setsockopt" and has(a[2], "SO_REUSEPORT"):
            need("network/reuseport", s)
    # binding a port below 1024 needs network/privport
    if re.search(r"\bbind\s*\(", text):
        for m in re.finditer(r"sin6?_port\s*=\s*htons\s*\(([^)]+)\)", text):
            port = eval_int(m.group(1), defs)
            if port is not None and 0 < port < 1024:
                line = text.count("\n", 0, m.start()) + 1
                need("network/privport", Site(rel, line, re.sub(r"\s+", " ", m.group(0))))
    for m in re.finditer(r"\bSIGEV_THREAD_INIT\b|sigev_notify\s*=\s*SIGEV_THREAD\b", text):
        line = text.count("\n", 0, m.start()) + 1
        need("sigev_thread", Site(rel, line, m.group(0)))


# ---------------------------------------------------------------- processes
def type_name(name):
    return re.sub(r"\W", "_", name) + "_t"


def discover(root):
    """one process per directory that defines main(), unless keycard.ini says otherwise"""
    ini = os.path.join(root, "keycard.ini")
    procs = []
    if os.path.exists(ini):
        cp = configparser.ConfigParser()
        cp.read(ini, encoding="utf-8")
        for sec in cp.sections():
            if not sec.startswith("process "):
                continue
            name = sec.split(None, 1)[1]
            p = Process(name, cp[sec].get("type", type_name(name)), cp[sec].get("user", "root"))
            for pat in cp[sec].get("sources", "").split():
                for dp, _, fs in os.walk(root):
                    for f in fs:
                        rp = os.path.relpath(os.path.join(dp, f), root).replace("\\", "/")
                        if fnmatch.fnmatch(rp, pat) and rp not in p.files:
                            p.files.append(rp)
            procs.append(p)
        return procs
    for dp, dns, fs in sorted(os.walk(root)):
        dns.sort()
        src = sorted(f for f in fs if f.endswith(SRC_EXT))
        if any(re.search(r"\bint\s+main\s*\(", open(os.path.join(dp, f), encoding="utf-8", errors="replace").read())
               for f in src):
            name = os.path.basename(os.path.abspath(dp))
            p = Process(name, type_name(name))
            p.files = [os.path.relpath(os.path.join(dp, f), root).replace("\\", "/") for f in src]
            procs.append(p)
    return procs


def scan(root):
    procs = discover(root)
    for p in procs:
        for f in p.files:
            raw = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
            scan_text(p, f, raw)
    link(procs)
    return procs


def link(procs):
    """match name_open()/open() to the process that attached the name or path"""
    providers = {}
    for p in procs:
        for kind, path, site in p.provides:
            providers[(kind, path)] = p
    for p in procs:
        p.connects = []
        for kind, path, site in p.opens:
            q = providers.get((kind, path))
            if q is None and kind == "path":
                for (k2, pth), cand in providers.items():
                    if k2 == "path" and (path == pth or path.startswith(pth.rstrip("/") + "/")):
                        q = cand
            if q is None:
                p.notes.append(f"{site.file}:{site.line} opens {path!r}, which no scanned process attaches")
            elif q is not p:
                p.connects.append((q, path, site))
