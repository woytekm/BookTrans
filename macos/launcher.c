/* The program inside BookTrans.app: runs src/booktrans/gui.py with the Python that make_app.py was started with.
 *
 * Python is loaded into this process instead of being started as another program: "python3.12 gui.py" always becomes
 * Python.app, with Python's name and icon in the Dock and in macOS's questions about access to folders.
 * PYTHON_EXE, PYTHON_LIB and GUI_PY are set by make_app.py.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <libgen.h>
#include <locale.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wchar.h>

/* Runs the script like "python gui.py".  sys.exit("message") would end this process before the message can be shown in a
 * window, so it becomes an error that comes back here. */
static const char *RUN =
    "import os, runpy, sys\n"
    "del sys.argv[0]\n"
    "sys.path[0] = os.path.dirname(sys.argv[0])\n"
    "try:\n"
    "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
    "except SystemExit as e:\n"
    "    if e.code not in (None, 0):\n"
    "        raise RuntimeError(e.code) from None\n";

static int fail(const char *what, const char *detail) {
    CFStringRef head = CFStringCreateWithCString(NULL, what, kCFStringEncodingUTF8);
    CFStringRef body = CFStringCreateWithCString(NULL, detail, kCFStringEncodingUTF8);
    CFOptionFlags r;
    fprintf(stderr, "%s\n%s\n", what, detail);
    if (!getenv("BOOKTRANS_NO_ALERT"))
        CFUserNotificationDisplayAlert(0, kCFUserNotificationStopAlertLevel, NULL, NULL, NULL, head, body, NULL, NULL, NULL, &r);
    return 1;
}

/* An app started from the Finder has only the system's PATH: add where tesseract and claude are. */
static void set_path(void) {
    char exe[4096], path[16384];
    const char *home = getenv("HOME"), *old = getenv("PATH");
    snprintf(exe, sizeof exe, "%s", PYTHON_EXE);
    snprintf(path, sizeof path, "%s:%s/.local/bin:/opt/local/bin:/opt/homebrew/bin:/usr/local/bin:%s", dirname(exe),
             home ? home : "", old && *old ? old : "/usr/bin:/bin:/usr/sbin:/sbin");
    setenv("PATH", path, 1);
}

/* Messages go to ~/Library/Logs/BookTrans.log (started anew each time) unless a terminal is there to show them. */
static void set_log(char *log, size_t n) {
    const char *home = getenv("HOME");
    snprintf(log, n, "%s/Library/Logs/BookTrans.log", home ? home : "");
    if (isatty(2)) return;
    int fd = open(log, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    dup2(fd, 1);
    dup2(fd, 2);
    if (fd > 2) close(fd);
}

int main(int argc, char **argv) {
    char log[4096], msg[8192], dir[4096];
    struct stat st;
    set_log(log, sizeof log);
    set_path();
    setenv("LANG", "en_US.UTF-8", 0);
    setenv("BOOKTRANS_APP", "1", 1);                       /* gui.py: the Dock icon is there already */

    int fd = open(GUI_PY, O_RDONLY);                       /* also makes macOS ask for access to the folder, once */
    if (fd < 0) {
        int gone = stat(GUI_PY, &st) != 0;
        snprintf(msg, sizeof msg, gone ? "%s is not there. If the BookTrans folder was moved, run macos/make_app.py in it again."
                 : "%s cannot be read. Allow BookTrans in System Settings > Privacy & Security > Files and Folders.", GUI_PY);
        return fail("BookTrans cannot start", msg);
    }
    close(fd);
    void *py = dlopen(PYTHON_LIB, RTLD_NOW | RTLD_GLOBAL);
    void (*set_name)(const wchar_t *) = py ? (void (*)(const wchar_t *))dlsym(py, "Py_SetProgramName") : NULL;
    int (*run)(int, char **) = py ? (int (*)(int, char **))dlsym(py, "Py_BytesMain") : NULL;
    if (!run || !set_name) {
        snprintf(msg, sizeof msg, "Python (%s) cannot be loaded. After installing another Python, run macos/make_app.py with it.\n\n%s",
                 PYTHON_LIB, py ? "" : dlerror());
        return fail("BookTrans cannot start", msg);
    }
    static wchar_t name[4096];
    setlocale(LC_CTYPE, "en_US.UTF-8");
    mbstowcs(name, PYTHON_EXE, 4095);
    set_name(name);                                        /* sys.executable: the pipeline's steps are started with it */
    snprintf(dir, sizeof dir, "%s", GUI_PY);
    if (chdir(dirname(dir)) != 0) perror("chdir");

    char **av = calloc(argc + 4, sizeof *av);
    int n = 0;
    av[n++] = (char *)PYTHON_EXE;
    av[n++] = "-c";
    av[n++] = (char *)RUN;
    av[n++] = (char *)GUI_PY;
    for (int i = 1; i < argc; i++)
        if (strncmp(argv[i], "-psn_", 5) != 0) av[n++] = argv[i];
    int code = run(n, av);
    if (code != 0) {
        snprintf(msg, sizeof msg, "The program ended with an error. The message is in\n%s", log);
        return fail("BookTrans stopped", msg);
    }
    return 0;
}
