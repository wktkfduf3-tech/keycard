/* media - audio and media playback server.
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdint.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

int main(void)
{
    name_attach_t *att = name_attach(NULL, "cabin/media", 0);
    int log = open("/dev/vlog", O_WRONLY);
    for (;;) {
        uint16_t type;
        rcvid_t rcvid = MsgReceive(att->chid, &type, sizeof type, NULL);
        if (rcvid <= 0) continue;
        dprintf(log, "media: request %u\n", type);
        MsgReply(rcvid, 0, NULL, 0);
    }
}
