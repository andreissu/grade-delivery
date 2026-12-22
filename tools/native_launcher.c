/*
 * Keep the Finder-registered Mach-O process alive while running the desktop
 * Python module. exec() into an unrelated executable breaks status-item
 * registration on some macOS releases. No interpreter is bundled; use the
 * installed, already validated virtual environment and its shared library.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int read_line(const char *file, char *out, size_t size) {
    FILE *f = fopen(file, "r");
    if (!f) return 0;
    int ok = fgets(out, (int)size, f) != NULL;
    fclose(f);
    if (!ok) return 0;
    size_t n = strlen(out);
    if (!n || out[n - 1] != '\n') return 0;
    out[n - 1] = '\0';
    return out[0] == '/';
}

int main(int argc, char **argv) {
    char resources[PATH_MAX], python[PATH_MAX], library[PATH_MAX];
    CFURLRef url = CFBundleCopyResourcesDirectoryURL(CFBundleGetMainBundle());
    int ok = url && CFURLGetFileSystemRepresentation(
        url, true, (UInt8 *)resources, sizeof(resources));
    if (url) CFRelease(url);
    if (!ok || chdir(resources) ||
        !read_line("runtime-path", python, sizeof(python)) ||
        !read_line("runtime-library", library, sizeof(library))) {
        fputs("Grade Delivery: could not locate the installed runtime.\n", stderr);
        return 1;
    }
    void *handle = dlopen(library, RTLD_NOW | RTLD_GLOBAL);
    if (!handle) {
        fputs("Grade Delivery: could not load the installed Python library.\n", stderr);
        return 1;
    }
    int (*python_main)(int, char **) = dlsym(handle, "Py_BytesMain");
    if (!python_main || setenv("__PYVENV_LAUNCHER__", python, 1)) {
        fputs("Grade Delivery: could not initialize Python.\n", stderr);
        return 1;
    }
    /* The venv executable must remain sys.executable for collector subprocesses. */
    if (argc == 2 && !strcmp(argv[1], "--validate-runtime")) {
        char *args[] = {python, "-c",
            "import sys, pathlib, tkinter, AppKit, cryptography, playwright; "
            "assert sys.executable == sys.argv[1] and sys.prefix != sys.base_prefix; "
            "assert pathlib.Path(sys.executable).parent.parent == pathlib.Path(sys.prefix)",
            python, NULL};
        return python_main(4, args);
    }
    if (argc == 2 && !strcmp(argv[1], "--diagnose-menu-bar")) {
        char *args[] = {python, "-m", "grade_delivery.gui", "--diagnose-menu-bar", NULL};
        return python_main(4, args);
    }
    char *args[] = {python, "-m", "grade_delivery.gui", NULL};
    return python_main(3, args);
}
