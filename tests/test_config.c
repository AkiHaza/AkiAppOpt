#define main appopt_entry_for_test
#include "../module/AppOpt.c"
#undef main
#include <assert.h>

int main(void) {
    char path[] = "/tmp/appopt-config-XXXXXX";
    int fd = mkstemp(path);
    assert(fd != -1);
    const char* content =
        "# preserved syntax and upstream 2.2.6 syntax\n"
        "com.first\n# between header and brace\n{\n RenderThread=hp-core\n}\n"
        "com.second=\n{\n Worker-*:7=e-core,4 // mixed CPUs and existing delay\n}\n"
        "com.third=all-core { // base and thread rules\n IOThread=0-3 }\n"
        "com.fourth{Main}:2=4-7 {\n Other=p-core\n}\n"
        "com.exact{a=b}=0 # equals in upstream thread names\n"
        "com.bad=not-a-core\n";
    assert(write(fd, content, strlen(content)) == (ssize_t)strlen(content));
    close(fd);
    CpuTopology topo = { .base_cpuset_fd = -1 };
    strcpy(topo.base_path, "/unused");
    for (int i = 0; i < 8; i++) CPU_SET(i, &topo.present_cpus);
    for (int i = 0; i < 4; i++) CPU_SET(i, &topo.e_core);
    CPU_SET(4, &topo.p_core); CPU_SET(5, &topo.p_core);
    CPU_SET(6, &topo.hp_core); CPU_SET(7, &topo.hp_core);
    AppConfig* cfg = load_config(path, &topo, NULL);
    assert(cfg && cfg->num_rules == 7);
    assert(cfg->parse_failures == 1);
    assert(!strcmp(cfg->rules[0].pkg, "com.first"));
    assert(!strcmp(cfg->rules[0].thread, "RenderThread"));
    assert(CPU_EQUAL(&cfg->rules[0].cpus, &topo.hp_core));
    assert(cfg->rules[1].delay_ms == 700 && CPU_COUNT(&cfg->rules[1].cpus) == 5);
    assert(!strcmp(cfg->rules[2].thread, "") && CPU_COUNT(&cfg->rules[2].cpus) == 8);
    assert(!strcmp(cfg->rules[3].thread, "IOThread"));
    assert(cfg->rules[4].delay_ms == 200);
    assert(!strcmp(cfg->rules[5].pkg, "com.fourth") && !strcmp(cfg->rules[5].thread, "Other"));
    assert(!strcmp(cfg->rules[6].thread, "a=b"));
    assert(load_config(path, &topo, &cfg->file_stat) == NULL);
    config_release(cfg);
    unlink(path);
    puts("configuration compatibility tests passed");
    return 0;
}
