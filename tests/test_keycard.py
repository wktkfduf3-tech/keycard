"""Each rule is checked against the QNX 8.0 Abilities Reference row it implements."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from keycard.abilities import ABILITIES  # noqa: E402
from keycard.policy import check, diff, generate, needed, parse  # noqa: E402
from keycard.scan import Process, link, scan, scan_text  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CABIN = os.path.join(HERE, "..", "examples", "cabin")


def needs_of(code):
    p = Process("t", "t_t")
    scan_text(p, "t.c", code)
    return {ab: subs for ab, (subs, _) in needed(p).items()}, p


class Rules(unittest.TestCase):
    def test_io_privilege(self):
        n, _ = needs_of("int main(){ ThreadCtl(_NTO_TCTL_IO, 0); }")
        self.assertIn("io", n)

    def test_interrupt_number_from_define(self):
        n, _ = needs_of("#define IRQ 7\nint main(){ InterruptAttachEvent(IRQ, &ev, 0); }")
        self.assertEqual(n["interrupt"], [(7, 7)])

    def test_mem_phys_range_of_device_memory(self):
        n, _ = needs_of("#define B 0x1000\n#define S 0x200\nmmap_device_memory(0, S, PROT_READ, 0, B);")
        self.assertEqual(n["mem_phys"], [(0x1000, 0x11ff)])

    def test_map_phys_with_anon_needs_nothing(self):
        n, _ = needs_of("mmap(0, 4096, PROT_READ, MAP_PHYS | MAP_ANON, NOFD, 0);")
        self.assertNotIn("mem_phys", n)

    def test_priority_from_designated_initializer(self):
        n, _ = needs_of("struct sched_param p = { .sched_priority = 40 };\n"
                        "pthread_setschedparam(pthread_self(), SCHED_FIFO, &p);")
        self.assertEqual(n["priority"], [(40, 40)])

    def test_setschedprio_value(self):
        n, _ = needs_of("pthread_setschedprio(t, 63);")
        self.assertEqual(n["priority"], [(63, 63)])

    def test_spawn_and_signal(self):
        n, _ = needs_of("posix_spawn(&p, \"/bin/x\", 0, 0, a, e); kill(p, SIGTERM);")
        self.assertIn("spawn", n)
        self.assertEqual(n["signal"], [(15, 15)])

    def test_kill_zero_is_only_a_probe(self):
        n, _ = needs_of("kill(p, 0);")
        self.assertNotIn("signal", n)

    def test_low_port_needs_privport(self):
        n, _ = needs_of("a.sin_port = htons(443); bind(s, &a, sizeof a);")
        self.assertIn("network/privport", n)
        n, _ = needs_of("a.sin_port = htons(8443); bind(s, &a, sizeof a);")
        self.assertNotIn("network/privport", n)

    def test_raw_socket(self):
        n, _ = needs_of("socket(AF_INET, SOCK_RAW, IPPROTO_ICMP);")
        self.assertIn("network/rawsocket", n)

    def test_private_channel_is_not_public(self):
        n, _ = needs_of("ChannelCreate(_NTO_CHF_PRIVATE);")
        self.assertNotIn("public_channel", n)
        n, _ = needs_of("ChannelCreate(0);")
        self.assertIn("public_channel", n)

    def test_calls_in_comments_and_strings_are_ignored(self):
        n, _ = needs_of('/* ThreadCtl(_NTO_TCTL_IO, 0); */ puts("mlockall(MCL_CURRENT)"); // setuid(0)\n')
        self.assertEqual(n, {})

    def test_resmgr_attach_path(self):
        n, p = needs_of('#define P "/dev/x"\nresmgr_attach(d, &a, P, _FTYPE_ANY, 0, &c, &i, &at);')
        self.assertIn("pathspace", n)
        self.assertEqual([(k, v) for k, v, _ in p.provides], [("path", "/dev/x")])

    def test_every_rule_names_a_documented_ability(self):
        code = open(os.path.join(HERE, "..", "keycard", "scan.py"), encoding="utf-8").read()
        import re
        for ab in set(re.findall(r'need\("([\w/]+)"', code)):
            self.assertIn(ab, ABILITIES, ab)


class Cabin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.procs = scan(CABIN)
        cls.by = {p.name: p for p in cls.procs}

    def test_ui_needs_no_privilege(self):
        self.assertEqual([ab for ab in needed(self.by["cabin_ui"]) if ABILITIES[ab][0]], [])

    def test_connections_resolved(self):
        got = sorted((p.name, q.name) for p in self.procs for q, _, _ in p.connects)
        self.assertIn(("cabin_ui", "door_ctrl"), got)
        self.assertIn(("diag_gw", "vlog"), got)
        self.assertNotIn(("diag_gw", "door_ctrl"), got)

    def test_generate_parse_roundtrip(self):
        text = generate(self.procs, "cabin", "test")
        pol = parse(text)
        for p in self.procs:
            self.assertEqual(set(pol["abilities"].get(p.type, {})), set(needed(p)))
        self.assertIn(("cabin_ui_t", "door_ctrl_t"), pol["connect"])

    def test_check_dev_policy(self):
        pol = parse(open(os.path.join(CABIN, "policy", "dev.secpol"), encoding="utf-8").read())
        rows = check(self.procs, pol)
        unused = {(t, ab) for k, t, ab, _ in rows if k == "unused"}
        missing = {(t, ab) for k, t, ab, _ in rows if k == "missing"}
        self.assertIn(("cabin_ui_t", "io"), unused)
        self.assertIn(("cabin_ui_t", "mem_phys"), unused)
        self.assertIn(("diag_gw_t", "setuid"), unused)
        self.assertIn(("vlog_t", "mem_lock"), missing)          # would fail with EPERM on the target
        self.assertIn(("diag_gw_t", "connect"), unused)

    def test_diff_flags_new_privilege(self):
        old = parse(generate(self.procs, "cabin", "t"))
        p = self.by["cabin_ui"]
        scan_text(p, "cabin_ui/backlight.c", "ThreadCtl(_NTO_TCTL_IO, 0);")
        new = parse(generate(self.procs, "cabin", "t"))
        p.needs.pop()
        rows = diff(old, new)
        self.assertIn(("+", "cabin_ui_t", "io", None, True), rows)


if __name__ == "__main__":
    unittest.main(verbosity=2)
