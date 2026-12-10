/* door_ctrl - drives the door-lock actuators through a GPIO block and reacts
 * to the lock switch interrupt.  The only process that may touch the hardware.
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdint.h>
#include <stdio.h>
#include <pthread.h>
#include <sched.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>
#include <hw/inout.h>

#define DOOR_GPIO_BASE   0xfe200000
#define DOOR_GPIO_SIZE   0x100
#define DOOR_SWITCH_IRQ  49
#define DOOR_NAME        "cabin/door"
#define PULSE_SWITCH     (_PULSE_CODE_MINAVAIL + 1)

enum { DOOR_LOCK = 1, DOOR_UNLOCK = 2, DOOR_STATUS = 3 };

int main(void)
{
    /* hardware access: I/O privilege, the GPIO block, the switch interrupt */
    ThreadCtl(_NTO_TCTL_IO, 0);
    volatile uint32_t *gpio = mmap_device_memory(NULL, DOOR_GPIO_SIZE,
                                                 PROT_READ | PROT_WRITE | PROT_NOCACHE, 0, DOOR_GPIO_BASE);
    if (gpio == MAP_FAILED) { perror("mmap_device_memory"); return 1; }

    struct sched_param param = { .sched_priority = 40 };
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &param);

    name_attach_t *att = name_attach(NULL, DOOR_NAME, 0);
    int self = ConnectAttach(0, 0, att->chid, _NTO_SIDE_CHANNEL, 0);
    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, self, 40, PULSE_SWITCH, 0);
    int iid = InterruptAttachEvent(DOOR_SWITCH_IRQ, &ev, _NTO_INTR_FLAGS_TRK_MSK);

    for (;;) {
        union { uint16_t type; struct _pulse pulse; } msg;
        rcvid_t rcvid = MsgReceive(att->chid, &msg, sizeof msg, NULL);
        if (rcvid == 0 && msg.pulse.code == PULSE_SWITCH) {
            gpio[1] ^= 1u;                           /* toggle lock from the switch */
            InterruptUnmask(DOOR_SWITCH_IRQ, iid);
            continue;
        }
        if (rcvid <= 0) continue;
        switch (msg.type) {
        case DOOR_LOCK:   gpio[0] |= 1u;  MsgReply(rcvid, 0, NULL, 0); break;
        case DOOR_UNLOCK: gpio[0] &= ~1u; MsgReply(rcvid, 0, NULL, 0); break;
        case DOOR_STATUS: MsgReply(rcvid, (long)(gpio[2] & 1u), NULL, 0); break;
        default:          MsgError(rcvid, ENOSYS);
        }
    }
}
