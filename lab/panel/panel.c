/* Codelab: the panel that shows the temperature.  SPDX-License-Identifier: Apache-2.0 */
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

int main(void)
{
    int thermo = name_open("lab/thermo", 0);
    for (;;) {
        uint16_t q = 1;
        long t = MsgSend(thermo, &q, sizeof q, NULL, 0);
        printf("%ld.%ld C\n", t / 10, t % 10);
        sleep(1);
    }
}
