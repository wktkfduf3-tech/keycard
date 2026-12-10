/* diag_gw - workshop diagnostics gateway.  Accepts diagnostic sessions on the
 * workshop port, sets the clock from the tester, and starts the flash tool.
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdio.h>
#include <signal.h>
#include <spawn.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <netinet/in.h>

#define DIAG_PORT 13400

extern char **environ;

int main(void)
{
    int log = open("/dev/vlog", O_WRONLY);
    int s = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(DIAG_PORT) };
    bind(s, (struct sockaddr *)&a, sizeof a);
    listen(s, 1);
    pid_t flasher = -1;

    for (;;) {
        int c = accept(s, NULL, NULL);
        struct { char op; struct timespec now; } req;
        if (read(c, &req, sizeof req) != sizeof req) { close(c); continue; }
        if (req.op == 'T') {
            clock_settime(CLOCK_REALTIME, &req.now);       /* tester is the time master */
        } else if (req.op == 'F' && flasher < 0) {
            char *argv[] = { "flash_tool", "--from-tester", NULL };
            posix_spawn(&flasher, "/proc/boot/flash_tool", NULL, NULL, argv, environ);
        } else if (req.op == 'X' && flasher > 0) {
            kill(flasher, SIGTERM);
            flasher = -1;
        }
        dprintf(log, "diag: op %c\n", req.op);
        close(c);
    }
}
