#define _GNU_SOURCE
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

static void* worker(void* unused) {
    (void)unused;
    pthread_setname_np(pthread_self(), "Worker-new");
    printf("thread %ld\n", syscall(SYS_gettid));
    for (;;) sleep(1);
    return NULL;
}

int main(void) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    pthread_setname_np(pthread_self(), "FixtureMain");
    printf("pid %d\n", getpid());
    char line[32];
    while (fgets(line, sizeof(line), stdin)) {
        if (!strncmp(line, "spawn", 5)) {
            pthread_t thread;
            if (!pthread_create(&thread, NULL, worker, NULL)) pthread_detach(thread);
        } else if (!strncmp(line, "rename", 6)) {
            pthread_setname_np(pthread_self(), "Worker-main");
            printf("renamed\n");
        } else if (!strncmp(line, "quit", 4)) break;
    }
    return 0;
}
