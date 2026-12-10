/* Codelab: a temperature-sensor driver.  SPDX-License-Identifier: Apache-2.0 */
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

#define THERMO_BASE  0x40010000      /* sensor registers */
#define THERMO_SIZE  0x40
#define THERMO_IRQ   33              /* conversion done */

int main(int argc, char **argv)
{
    volatile uint32_t *regs = mmap_device_memory(NULL, THERMO_SIZE, PROT_READ | PROT_NOCACHE, 0, THERMO_BASE);
    name_attach_t *att = name_attach(NULL, "lab/thermo", 0);
    int self = ConnectAttach(0, 0, att->chid, _NTO_SIDE_CHANNEL, 0);
    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, self, 30, 1, 0);
    int irq = argc > 1 ? atoi(argv[1]) : THERMO_IRQ;      /* step 5 */
    InterruptAttachEvent(irq, &ev, _NTO_INTR_FLAGS_TRK_MSK);
    for (;;) {
        union { uint16_t type; struct _pulse p; } m;
        rcvid_t id = MsgReceive(att->chid, &m, sizeof m, NULL);
        if (id > 0) MsgReply(id, (long)regs[1], NULL, 0);
    }
}
