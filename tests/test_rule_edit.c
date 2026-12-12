#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#define MAX_PKG_LEN 128
#define MAX_THREAD_LEN 32
#include "../module/AppOpt_rule_edit.h"

static void put_file(const char *path, const char *text) {
    FILE *f = fopen(path, "w"); assert(f);
    assert(fputs(text, f) >= 0); assert(fclose(f) == 0);
}
static char *get_file(const char *path) {
    FILE *f = fopen(path, "r"); assert(f); assert(!fseek(f, 0, SEEK_END));
    long len = ftell(f); assert(len >= 0); rewind(f);
    char *s = calloc((size_t)len + 1, 1); assert(s);
    assert(fread(s, 1, (size_t)len, f) == (size_t)len); fclose(f); return s;
}
static void expect_file(const char *path, const char *expected) {
    char *s = get_file(path); assert(!strcmp(s, expected)); free(s);
}
int main(void) {
    char dir[] = "/tmp/appopt-rule-test.XXXXXX"; assert(mkdtemp(dir));
    char path[PATH_MAX]; snprintf(path, sizeof(path), "%s/applist.conf", dir);
    const char *initial = "# keep\r\ncom.other=0-7 // untouched\r\ncom.app=0-3 # process\r\ncom.app{Worker-*}:100=0-3 // delay\r\ncom.app {\r\n    RenderThread:2=4-5 // thread\r\n    IOThread=0-1 } # close\r\n";
    put_file(path, initial);
    assert(rule_edit_file(path, "com.app", "Worker-*", "4-5", NULL, false) == EDIT_OK);
    expect_file(path, "# keep\r\ncom.other=0-7 // untouched\r\ncom.app=0-3 # process\r\ncom.app{Worker-*}:100=4-5 // delay\r\ncom.app {\r\n    RenderThread:2=4-5 // thread\r\n    IOThread=0-1 } # close\r\n");
    assert(rule_edit_file(path, "com.app", "RenderThread", "6-7", NULL, false) == EDIT_OK);
    char *s = get_file(path); assert(strstr(s, "RenderThread:2=6-7 // thread\r\n")); free(s);
    assert(rule_edit_file(path, "com.app", "IOThread", NULL, NULL, false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "} # close\r\n")); assert(!strstr(s, "IOThread")); free(s);
    assert(rule_edit_file(path, "com.app", "", NULL, "com.renamed", false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.renamed{Worker-*}:100=4-5")); assert(!strstr(s, "com.app")); free(s);
    assert(rule_edit_file(path, "com.renamed", "", NULL, "com.other", false) == EDIT_CONFLICT);
    assert(rule_edit_file(path, "com.renamed", "NewWorker", "0-1", NULL, false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.renamed{NewWorker}=0-1\n")); free(s);
    assert(rule_edit_file(path, "com.renamed", "", NULL, NULL, true) == EDIT_OK);
    expect_file(path, "# keep\r\ncom.other=0-7 // untouched\r\n");
    put_file(path, "com.app {\n Thread=0-1\n");
    assert(rule_edit_file(path, "com.other", "", "1-2", NULL, false) == EDIT_MALFORMED);
    expect_file(path, "com.app {\n Thread=0-1\n");
    put_file(path, "com.app=0-1");
    assert(rule_edit_file(path, "com.other", "", "1-2", NULL, false) == EDIT_OK);
    expect_file(path, "com.app=0-1\ncom.other=1-2\n");
    put_file(path, "com.pending=\n# between\n\n{\n Worker:10=0-1\n}\ncom.single{Render}:2=2-3 {\n IOThread=0-1\n}\ncom.keep=0-1\n");
    assert(rule_edit_file(path, "com.pending", "Worker", "all-core", NULL, false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.pending=\n# between\n\n{\n Worker:10=all-core\n}")); free(s);
    assert(rule_edit_file(path, "com.pending", "", NULL, "com.new", false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.new=\n# between\n\n{\n")); free(s);
    assert(rule_edit_file(path, "com.single", "Render", "4-5", NULL, false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.single{Render}:2=4-5 {\n")); free(s);
    assert(rule_edit_file(path, "com.single", "Render", NULL, NULL, false) == EDIT_OK);
    s = get_file(path); assert(strstr(s, "com.single { \n IOThread=0-1\n}")); free(s);
    assert(rule_edit_file(path, "com.new", "", NULL, NULL, true) == EDIT_OK);
    s = get_file(path); assert(!strstr(s, "between")); assert(!strstr(s, "com.new")); assert(strstr(s, "com.keep=0-1\n")); free(s);
    put_file(path, "com.exact{a=b}=0 # equals in thread\ncom.exact {\n a=b=0-1\n a{b=0\n}\ncom.keep=0-1\n");
    assert(rule_edit_file(path, "com.keep", "", "2-3", NULL, false) == EDIT_OK);
    expect_file(path, "com.exact{a=b}=0 # equals in thread\ncom.exact {\n a=b=0-1\n a{b=0\n}\ncom.keep=2-3\n");
    assert(rule_edit_file(path, "com.exact", "", NULL, NULL, true) == EDIT_OK);
    expect_file(path, "com.keep=2-3\n");
    unlink(path); rmdir(dir); puts("rule edit tests passed"); return 0;
}
