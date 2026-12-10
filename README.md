# Keycard — least-privilege QNX 8.0 security policies, written from your source code

A night-shift engineer is asked to approve a pull request. It adds "night mode" to the car's touch
screen: two lines that dim the backlight by writing to an I/O port. The change looks harmless, the
demo works, and it's late. Nobody notices that the screen process — the one that talks to a phone app
over the network — now holds I/O privilege and access to physical memory. If that process is ever taken
over, the attacker gets what the screen got.

QNX 8.0 can stop this. Its security policies give every process a type, and every type gets only the
abilities written down for it: `io`, `interrupt`, `mem_phys`, `priority`, `spawn`… A screen that only
sends messages to the door controller can run with no privileged ability at all. The hard part is
knowing, for each process, which abilities it really needs — and noticing when that changes.

**Keycard reads the C/C++ sources of a QNX system and gives each process a keycard that opens only the
doors its code uses.** Every line of the policy says which line of code needs it.

```text
$ keycard diff cabin.secpol pr17.secpol
keycard diff cabin.secpol -> pr17.secpol
  + cabin_ui_t     gains io (privileged)
      because cabin_ui/cabin_ui.c:23  ThreadCtl(_NTO_TCTL_IO, 0)
  + cabin_ui_t     gains mem_phys:0x3c8 (privileged)
      because cabin_ui/cabin_ui.c:24  mmap_device_io(1, 0x3c8)
review required: this change grants new privileged abilities
```

## What it does

| Command | What you get |
|---|---|
| `keycard scan SRC` | each process, the abilities its code needs (privileged ones in red), the channels it opens, and the source line behind each one |
| `keycard gen SRC -o policy.secpol` | a QNX 8.0 policy: `type` per process, `allow <type> self:ability { … }` with subranges, `allow a b:channel connect`, `allow_attach` — each rule preceded by the code that needs it |
| `keycard check SRC policy.secpol` | an existing policy compared with the code: **missing** (EPERM waiting to happen on the target), **unused** grants, **wider** than needed |
| `keycard diff OLD NEW` | a policy change for code review; exits 1 when a privileged ability is added, so CI can ask for a second reviewer |

How it reads code:

- One process per directory with a `main()`, or name them in `keycard.ini` (`[process door_ctrl]`,
  `sources = …`, `type = …`, `user = nonroot`).
- Comments and string literals are skipped; `#define` constants are resolved, so
  `mmap_device_memory(NULL, DOOR_GPIO_SIZE, …, DOOR_GPIO_BASE)` becomes `mem_phys:0xfe200000-0xfe2000ff`,
  `InterruptAttachEvent(DOOR_SWITCH_IRQ, …)` becomes `interrupt:49` and `{ .sched_priority = 40 }` becomes
  `priority:40`.
- `name_attach("cabin/door")` in one process and `name_open("cabin/door")` in another become
  `allow cabin_ui_t door_ctrl_t:channel connect;`. `resmgr_attach(…, "/dev/vlog", …)` and
  `open("/dev/vlog")` are matched the same way.

Every rule comes from one row of the QNX 8.0 *Abilities Reference* (System Security Guide):

| Code | Ability |
|---|---|
| `ThreadCtl(_NTO_TCTL_IO / _IO_PRIV / _IO_LEVEL)` | `io` |
| `InterruptAttachEvent()`, `InterruptAttachThread()` | `interrupt:<irq>` |
| `mmap_device_memory()`, `mmap_device_io()`, `mmap(MAP_PHYS)` without `MAP_ANON`, `shm_ctl(SHMCTL_PHYS)` | `mem_phys:<range>` |
| `pthread_setschedparam()`, `pthread_setschedprio()`, `sched_setparam()`, `sched_setscheduler()`, `SchedSet()` | `priority:<values>` |
| `mlock()`, `mlockall()` | `mem_lock` |
| `clock_settime()`, `settimeofday()`, `ClockAdjust()` | `clockset` |
| `setuid()`/`seteuid()`/`setreuid()`, `setgid()`/… | `setuid:<uid>`, `setgid:<gid>` |
| `posix_spawn()`, `spawn*()`, `exec*()`, `system()`, `popen()` / `fork()` | `spawn` / `fork` |
| `kill()`, `sigqueue()`, `SignalKill()` (not signal 0) | `signal:<signo>` |
| `resmgr_attach()`, `pathmgr_symlink()` | `pathspace` + `allow_attach` / `allow_link` |
| `ChannelCreate()` without `_NTO_CHF_PRIVATE`, `name_attach()`, `dispatch_create()` | `public_channel` |
| `mmap(MAP_FIXED)`; `PROT_EXEC` with/without `PROT_WRITE` | `map_fixed`; `prot_write_and_exec` / `prot_exec` |
| `sysmgr_reboot()`, `TraceEvent()`, `setrlimit()`, `chroot()`, `procmgr_event_trigger()`, `SchedCtl(SCHED_CONFIGURE)` | `reboot`, `trace`, `rlimit`, `chroot`, `event`, `schedule` |
| `socket(…, SOCK_RAW, …)`; `bind()` to a port below 1024; `SO_REUSEPORT` | `network/rawsocket`; `network/privport`; `network/reuseport` |
| `SIGEV_THREAD` events | `sigev_thread` |

`keycard abilities` prints the full table Keycard knows, with the privileged flag.

## The example: a car cabin in five processes

`examples/cabin` — `door_ctrl` (GPIO block, switch interrupt, priority 40), `cabin_ui` (touch screen and
phone app), `diag_gw` (workshop diagnostics: sets the clock, starts and stops the flash tool), `vlog`
(resource manager at `/dev/vlog`, locked in memory) and `media`.

```text
$ keycard check examples/cabin examples/cabin/policy/dev.secpol
  missing  vlog_t         mem_lock           needed at vlog/vlog.c:26, not granted -> EPERM on the target
  unused   cabin_ui_t     io                 granted, no code needs it (privileged)
  unused   cabin_ui_t     mem_phys           granted, no code needs it (privileged)
  unused   cabin_ui_t     priority           granted, no code needs it (privileged)
  ...
  wide     door_ctrl_t    mem_phys           granted without limits; code needs only 0xfe200000-0xfe2000ff
1 missing, 5 privileged abilities granted but unused, 4 wider than needed
```

`dev.secpol` is the kind of policy every project starts with: whatever made the EPERM go away on the
bench. The generated `policy/cabin.secpol` gives `cabin_ui` no privileged ability, and `door_ctrl` only
its own 256 bytes of GPIO and interrupt 49.

## Field test: the published QNX Neutrino sources

We ran `keycard scan` on eight programs from the QNX Neutrino source tree published as *openqnx*
(github.com/LongJohnCoder/openqnx, commit cc95df3). That code is from the QNX 6 era; the calls Keycard
reads are the same in QNX 8.0. The full output is in `docs/field_test_output.md`.

| Program | Keycard says it needs | What the program does |
|---|---|---|
| `random` | `io`, `interrupt`, `pathspace`, `public_channel`, `spawn` | entropy from interrupt timing, `/dev/random` |
| `rtc` | `io`, `mem_phys`, `clockset` | reads the RTC chip, sets the system clock |
| `tracelogger` | `trace`, `mem_phys`, `io`, `map_fixed`, `public_channel` | maps kernel trace buffers |
| `on` | `setuid`, `setgid`, `chroot`, `priority`, `signal`, `spawn` | runs a command as another user / priority |
| `pipe`, `mqueue`, `slogger`, `dumper` | `pathspace`, `public_channel` | resource managers |

Each line matches what the program is for. Where Keycard can't resolve a value (an interrupt number
read from the command line), it grants the ability without a subrange and the comment shows the call,
so a reviewer can narrow it by hand.

## Use it in CI

```yaml
- run: pip install .
- run: keycard gen src -o new.secpol
- run: keycard diff policy/system.secpol new.secpol   # fails on a new privileged ability
```

`.github/workflows/keycard.yml` runs the tests, regenerates the example policy and fails if it differs
from the committed one in a privileged way.

## Compile and push the policy on QNX 8.0

```sh
secpolcompile examples/cabin/policy/cabin.secpol                     # validate (SDP 8.0, host)
secpolcompile -o secpol.bin examples/cabin/policy/cabin.secpol      # binary for the image
```

Put `secpol.bin` in the image as `/proc/boot/secpol.bin` and start each process with its type, as the
System Security Guide describes. Run with `secpolgenerate` once on the target to catch anything Keycard
could not see (for example abilities used by libraries you link but do not build).

## Honest limits

- Keycard reads source text; it does not compile it. Calls through function pointers, values computed at
  run time and abilities used inside libraries you don't scan are not seen — `secpolgenerate` on the
  target is the complement, and `keycard check` compares its policy with ours.
- The policy grammar and ability names follow the QNX 8.0 documentation. We have not compiled the
  generated policies with `secpolcompile` ourselves (no SDP license on our build machine); please run the
  one-line validation above and open an issue if it complains.
- `allow_attach` for a `name_attach()` name is written for `/dev/name/local/<name>`.

## Install and test

```sh
pip install .            # Python 3.9+, no dependencies
python -m unittest discover -s tests -v      # 19 tests
```

## License

Apache-2.0 — see `LICENSE`.
