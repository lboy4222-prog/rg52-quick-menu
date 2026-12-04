#define _GNU_SOURCE
#include <SDL2/SDL.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <limits.h>
#include <errno.h>
#include <string.h>
static int fd=-1;
static int seen;
static int psp;
static int ready_fd=-1;
static int pipe_fd(const char *key) {
    const char *s=getenv(key);
    char *end;
    if (!s || !*s) return -1;
    errno=0; long n=strtol(s,&end,10);
    if (errno || *end || n<3 || n>INT_MAX) return -1;
    int flags=fcntl((int)n,F_GETFL);
    return (flags<0 || !(flags&O_NONBLOCK)) ? -1 : (int)n;
}
__attribute__((constructor)) static void setup(void) {
    // This build is scoped to the two qualified SDL processes.
    char exe[512];
    ssize_t size=readlink("/proc/self/exe",exe,sizeof(exe)-1);
    if (size <= 0 || size >= (ssize_t)sizeof(exe)-1) return;
    exe[size]=0;
    psp = strcmp(exe,"/opt/ppsspp/PPSSPPSDL") == 0;
    if (!psp &&
        strcmp(exe,"/roms/ports/powdertoy/powdertoy-kmsdrm") != 0) return;
    fd=pipe_fd("R6D_QUIT_FD");
    if (fd<0) return;
    ready_fd=pipe_fd("R6D_READY_FD");
    fcntl(fd,F_SETFD,FD_CLOEXEC);
    if (ready_fd>=0) fcntl(ready_fd,F_SETFD,FD_CLOEXEC);
}
static void psp_pause(void) {
    // PPSSPP 1.20.4 maps MISC1 to PAD_0 / BUTTON_11. The launcher
    // authorizes this only when the existing config maps it solely to Pause.
    SDL_JoystickID which = -1;
    for (int i=0; i<SDL_NumJoysticks(); ++i) {
        SDL_JoystickID id=SDL_JoystickGetDeviceInstanceID(i);
        if (id < 0 || !SDL_GameControllerFromInstanceID(id)) continue;
        if (which >= 0) {
            fputs("R9: ambiguous PPSSPP pad; no menu event\n", stderr);
            return;
        }
        which=id;
    }
    if (which < 0) {
        fputs("R9: no active PPSSPP pad; no menu event\n", stderr);
        return;
    }
    SDL_Event events[2] = {{0}, {0}};
    events[0].cbutton.type=SDL_CONTROLLERBUTTONDOWN;
    events[0].cbutton.which=which;
    events[0].cbutton.button=SDL_CONTROLLER_BUTTON_MISC1;
    events[0].cbutton.state=SDL_PRESSED;
    events[1]=events[0];
    events[1].cbutton.type=SDL_CONTROLLERBUTTONUP;
    events[1].cbutton.state=SDL_RELEASED;
    int added=SDL_PeepEvents(events, 2, SDL_ADDEVENT, 0, 0);
    if (added == 1) (void)SDL_PushEvent(&events[1]);
    fprintf(stderr,"R9: PPSSPP native pause events queued=%d\n",added);
}

int SDL_PollEvent(SDL_Event *event) {
    static int (*poll_real)(SDL_Event*);
    if (!poll_real) poll_real=dlsym(RTLD_NEXT,"SDL_PollEvent");
    if (!poll_real) { fputs("R6D: SDL lookup failed\n",stderr); _exit(125); }
    if (fd>=0 && event) {
        if (!seen && (seen=1)) {
            if (ready_fd>=0) {
                ssize_t result=write(ready_fd,"R",1);
                (void)result;
                close(ready_fd);
                ready_fd=-1;
            }
            fputs("R6D: event loop ready\n",stderr);
        }
        char command;
        ssize_t n=read(fd,&command,1);
        if(n==1 && command=='M' && psp) psp_pause();
        if(n==0 || (n==1 && command=='Q')) {
            close(fd); fd=-1;
            if(n==1) {
                SDL_Event quit={0};
                quit.type=SDL_QUIT;
                int result=SDL_PushEvent(&quit);
                fprintf(stderr,"R6D: SDL_QUIT queued=%d\n",result);
            }
        }
    }
    return poll_real(event);
}

