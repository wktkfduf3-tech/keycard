/* cabin_ui - the touch screen.  Talks to the phone app over the network and
 * asks door_ctrl and media to act.  It needs no privileged ability at all.
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

enum { DOOR_LOCK = 1, DOOR_UNLOCK = 2, DOOR_STATUS = 3 };

int main(void)
{
    int door  = name_open("cabin/door", 0);
    int media = name_open("cabin/media", 0);
    int log   = open("/dev/vlog", O_WRONLY);

    /* companion phone app connects here */
    int s = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(8443) };
    bind(s, (struct sockaddr *)&a, sizeof a);
    listen(s, 4);

    for (;;) {
        int c = accept(s, NULL, NULL);
        char cmd;
        if (read(c, &cmd, 1) == 1) {
            uint16_t m = cmd == 'L' ? DOOR_LOCK : cmd == 'U' ? DOOR_UNLOCK : DOOR_STATUS;
            long st = MsgSend(door, &m, sizeof m, NULL, 0);
            dprintf(log, "ui: door cmd %c -> %ld\n", cmd, st);
            if (cmd == 'P') MsgSend(media, &m, sizeof m, NULL, 0);
        }
        close(c);
    }
}
