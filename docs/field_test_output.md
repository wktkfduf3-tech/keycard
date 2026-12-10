```text
random  (random_t, 10 files)  3 privileged
  interrupt                       sources.c:260  InterruptAttachEvent( intr, &event, _NTO_INTR_FLAGS_TRK_MSK )
  io                              sources.c:221  ThreadCtl( _NTO_TCTL_IO, 0 )
  pathspace                       resmgr.c:104  resmgr_attach( dispatch, &res_attr, "/dev/random", _FTYPE_ANY, 0, &connect_funcs, &io_func (+1)
  public_channel                  resmgr.c:84  dispatch_create() (+1)
  spawn                           random.c:99  system( path )
pipe  (pipe_t, 1 files)  1 privileged
  pathspace                       pipe.c:1048  resmgr_attach(Dispatch, &ResmgrAttr, Pipes.name = PIPE_NAME, _FTYPE_PIPE, 0, &PipeConnectF (+1)
  public_channel                  pipe.c:1032  dispatch_create()
mqueue  (mqueue_t, 16 files)  1 privileged
  pathspace                       io_open.c:41  resmgr_attach(dpp, NULL, strcat(strcpy(path, "/"), name), type, 0, &mq_connect_funcs, &mq_ (+2)
  public_channel                  main.c:64  dispatch_create()
slogger  (slogger_t, 12 files)  1 privileged
  pathspace                       main.c:75  resmgr_attach(dpp, &res_attr, "/dev/slog", _FTYPE_ANY, _RESMGR_FLAG_SELF, &connect_funcs1, (+1)
  public_channel                  main.c:55  dispatch_create()
tracelogger  (tracelogger_t, 7 files)  3 privileged
  io                              tracelogger.c:418  ThreadCtl( _NTO_TCTL_IO, 0 )
  mem_phys                        kernel_if.c:65  shm_ctl(fd, SHMCTL_PHYS, lpaddr, size) (+1)
  trace                           kernel_if.c:119  TraceEvent(_NTO_TRACE_DEALLOCBUFFER ) (+28)
  map_fixed                       kernel_if.c:164  mmap( (void *)vaddr, nbufs * _TRACEBUFSIZE, PROT_READ|PROT_WRITE, vaddr == 0 ? (MAP_SHARED
  public_channel                  tracelogger.c:432  ChannelCreate(0)
dumper  (dumper_t, 3 files)  1 privileged
  pathspace                       dumper.c:991  resmgr_attach(dpp, &resmgr_attr, "/proc/dumper", _FTYPE_DUMPER, 0, &connect, &io, &attr)
  public_channel                  dumper.c:975  dispatch_create()
rtc  (rtc_t, 14 files)  3 privileged
  clockset                        qnxrtc.c:482  ClockAdjust(CLOCK_REALTIME,&adj,NULL) (+2)
  io                              qnxrtc.c:264  ThreadCtl(_NTO_TCTL_IO,NULL)
  mem_phys                        qnxrtc.c:317  mmap_device_memory(NULL, size << chip.reg_shift, PROT_READ|PROT_WRITE|PROT_NOCACHE, 0, chi (+3)
nto  (nto_t, 1 files)  5 privileged
  chroot                          nto/on.c:278  chroot(path) (+1)
  priority                        nto/on.c:499  sched_setscheduler(getppid(), inherit.policy, &inherit.param)
  setgid                          nto/on.c:347  setgid(pw->pw_gid) (+4)
  setuid                          nto/on.c:348  setuid(pw->pw_uid) (+3)
  signal                          nto/on.c:163  SignalKill(net_spawn.nd, -net_spawn.pid, 0, signo, siginfo->si_code, siginfo->si_value.siv
  spawn                           nto/on.c:560  spawnp(cmd, nfds, nfds ? fds : 0, &inherit, argv, 0)
```
