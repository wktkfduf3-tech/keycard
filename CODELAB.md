# Codelab: give a QNX 8.0 driver exactly the privileges it needs — and keep it that way

**You will:** take a small sensor driver and the panel that reads it, find out which QNX abilities
each one really needs, write a least-privilege security policy with the reason for every line, catch
an over-generous hand-written policy, and add a check that stops privileges from creeping in through
pull requests. About 25 minutes.

**You need:** Python 3.9+. A QNX 8.0 SDP is only needed for the last step (compiling the policy).

## 1. Install

```sh
git clone <this repository> keycard && cd keycard
pip install .
keycard abilities | head        # the QNX 8.0 abilities Keycard knows, privileged ones marked
```

## 2. Meet the system

`lab/thermo/thermo.c` is a temperature-sensor driver. It maps the sensor's 64 bytes of registers,
waits for the "conversion done" interrupt, and answers requests on the name `lab/thermo`.
`lab/panel/panel.c` is the panel that asks it once a second.

On a QNX system without a security policy, both run with whatever root can do. With a policy, each
process gets a *type*, and each type gets only the abilities written for it. Abilities that can hurt
the system — `io`, `mem_phys`, `interrupt`, `priority`, `setuid`… — are *privileged*.

## 3. Ask what the code needs

```sh
keycard scan lab
```

```text
panel  (panel_t, 1 files)  no privileged abilities
  connect -> thermo_t             panel/panel.c:10  "lab/thermo"

thermo  (thermo_t, 1 files)  2 privileged
  interrupt                       thermo/thermo.c:20  InterruptAttachEvent(irq, &ev, _NTO_INTR_FLAGS_TRK_MSK)
  mem_phys:0x40010000-0x4001003f  thermo/thermo.c:14  mmap_device_memory(NULL, THERMO_SIZE, ...
  public_channel                  thermo/thermo.c:15  name_attach(NULL, "lab/thermo", 0)
```

Read it line by line:

- `mem_phys:0x40010000-0x4001003f` — Keycard resolved `THERMO_BASE` and `THERMO_SIZE` from the
  `#define`s, so the driver may map *its* 64 bytes, not all of physical memory.
- `interrupt` has no number. The driver takes the IRQ from the command line, so Keycard cannot know it.
- `public_channel` — `name_attach()` creates a channel other processes can find (not privileged).
- The panel needs nothing privileged. It only needs permission to connect to the driver's channel.

## 4. Generate the policy

```sh
keycard gen lab -o lab/thermo.secpol
```

```text
type panel_t;
type thermo_t;

allow thermo_t self:ability {
    # thermo/thermo.c:20  InterruptAttachEvent(irq, &ev, _NTO_INTR_FLAGS_TRK_MSK)
    interrupt
    # thermo/thermo.c:14  mmap_device_memory(NULL, THERMO_SIZE, PROT_READ | PROT_NOCACHE, 0, THERMO_BASE)
    mem_phys:0x40010000-0x4001003f
    # thermo/thermo.c:15  name_attach(NULL, "lab/thermo", 0)
    public_channel
};

allow panel_t thermo_t:channel connect;   # panel/panel.c:10 opens "lab/thermo"
allow_attach thermo_t /dev/name/local/lab/thermo;   # thermo/thermo.c:15 name_attach("lab/thermo")
```

Every rule has its reason right above it. A reviewer can check each one against the code.

## 5. Narrow what Keycard could not

`interrupt` without a subrange lets the driver attach *any* interrupt. You know the board: it is 33.
Either make the code say so —

```c
int irq = THERMO_IRQ;            /* instead of reading argv[1] */
```

— and run `keycard gen` again (it now writes `interrupt:33`), or edit the rule by hand to
`interrupt:33`. The comment stays, so the next reviewer sees why.

## 6. Check a hand-written policy

`lab/first_try.secpol` is what someone wrote on the first day, adding abilities until the EPERMs went
away:

```sh
keycard check lab lab/first_try.secpol
```

```text
  unused   panel_t        public_channel     granted, no code needs it
  unused   thermo_t       io                 granted, no code needs it (privileged)
  wide     thermo_t       mem_phys           granted without limits; code needs only 0x40010000-0x4001003f
0 missing, 1 privileged abilities granted but unused, 1 wider than needed
```

`io` is I/O privilege the driver never uses. `mem_phys` without a range is all of physical memory.
`missing` rows — none here — would be abilities the code uses but the policy forgot: an EPERM waiting
for you on the target.

## 7. Stop privilege creep in pull requests

Commit the generated policy. In CI, regenerate it and compare:

```yaml
- run: pip install .
- run: keycard gen lab -o new.secpol
- run: keycard diff lab/thermo.secpol new.secpol      # exit 1 if a privileged ability is added
```

If a later change adds `ThreadCtl(_NTO_TCTL_IO, 0)` to the panel, the job fails with (your line number will differ):

```text
  + panel_t        gains io (privileged)
      because panel/panel.c:12  ThreadCtl(_NTO_TCTL_IO, 0)
review required: this change grants new privileged abilities
```

## 8. On the target

With SDP 8.0 on the host, validate and compile:

```sh
secpolcompile lab/thermo.secpol                    # grammar check only
secpolcompile -o secpol.bin lab/thermo.secpol
```

Then follow the System Security Guide ("Implementing security policies") to put `secpol.bin` in the
image and start each process with its type. Run `secpolgenerate` once on the target: it records what
the processes actually used, and `keycard check` tells you where the two disagree.

## What you learned

- QNX 8.0 abilities are per type, can be limited to subranges (memory ranges, IRQs, priorities), and
  most of the dangerous ones are privileged.
- A policy is easiest to review when each rule carries the code that needs it.
- Least privilege is not a one-off: a diff in CI keeps it.
