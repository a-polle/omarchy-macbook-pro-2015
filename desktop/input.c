// Small Fcitx reader for a single group and two methods.
// Keep the existing Python reader for more complicated keyboard setups.
#include <gio/gio.h>
#include <glib-unix.h>
#include <json-c/json.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define NAME "org.fcitx.Fcitx5"
#define API "org.fcitx.Fcitx.Controller1"
static GDBusConnection *bus;
static GMainLoop *loop;
static char *methods[2], *entry[2], *previous;
static int pending = -1, last = -1;
static guint timer;
static const char *reader;

static void fallback(void) G_GNUC_NORETURN;
static void fallback(void) {
    execl("/usr/bin/python3", "python3", reader, (char *)NULL);
    _exit(1);
}

static GVariant *request(const char *method, GVariant *args, const char *signature) {
    GVariant *v = g_dbus_connection_call_sync(bus, NAME, "/controller", API, method,
        args, G_VARIANT_TYPE(signature), G_DBUS_CALL_FLAGS_NO_AUTO_START, 1000, NULL, NULL);
    if (!v) fallback();
    return v;
}

static int index_of(const char *s) {
    if (!strcmp(s, methods[0])) return 0;
    if (!strcmp(s, methods[1])) return 1;
    return -1;
}

static const char *field(GVariant *v, int i) {
    const char *value;
    g_variant_get_child(v, i, "&s", &value);
    return value;
}

static char *encode(GVariant *method) {
    json_object *data = json_object_new_object(), *list = json_object_new_array();
    for (int i = 0; i < 2; i++)
        json_object_array_add(list, json_object_new_string(methods[i]));
    json_object_object_add(data, "methods", list);
    const char *names[] = {"current", "name", "label", "language"};
    int fields[] = {0, 1, 4, 5};
    for (int i = 0; i < 4; i++)
        json_object_object_add(data, names[i], json_object_new_string(field(method, fields[i])));
    char *text = g_strdup(json_object_to_json_string_ext(data, JSON_C_TO_STRING_PLAIN));
    json_object_put(data);
    return text;
}

static void configure(void) {
    g_autoptr(GVariant) groups = request("InputMethodGroups", NULL, "(as)");
    g_autoptr(GVariant) group = g_variant_get_child_value(groups, 0);
    if (g_variant_n_children(group) != 1) fallback();
    g_autoptr(GVariant) info = request("InputMethodGroupInfo",
        g_variant_new("(s)", field(group, 0)), "(sa(ss))");
    g_autoptr(GVariant) pairs = g_variant_get_child_value(info, 1);
    if (g_variant_n_children(pairs) != 2) fallback();
    for (int i = 0; i < 2; i++) {
        g_autoptr(GVariant) pair = g_variant_get_child_value(pairs, i);
        methods[i] = g_strdup(field(pair, 0));
    }
    if (!strcmp(methods[0], methods[1])) fallback();
}

static void cache_entries(void) {
    g_autoptr(GVariant) reply = request("AvailableInputMethods", NULL, "(a(ssssssb))");
    g_autoptr(GVariant) list = g_variant_get_child_value(reply, 0);
    for (gsize i = 0; i < g_variant_n_children(list); i++) {
        g_autoptr(GVariant) item = g_variant_get_child_value(list, i);
        int ix = index_of(field(item, 0));
        if (ix >= 0 && !entry[ix]) entry[ix] = encode(item);
    }
    if (!entry[0] || !entry[1]) fallback();
}

static GVariant *current(void) {
    return request("CurrentInputMethodInfo", NULL, "(sssssssbsa{sv})");
}

static gboolean tick(gpointer unused);
static void refresh(gboolean cycle) {
    g_autoptr(GVariant) state = current();
    int ix = index_of(field(state, 0));
    if (ix < 0 && *field(state, 0)) fallback();
    int chosen = pending >= 0 ? pending : ix >= 0 ? ix : last >= 0 ? last : 0;
    if (cycle) pending = 1 - chosen;
    if (pending >= 0 && ix >= 0) {
        g_variant_unref(request("SetCurrentIM", g_variant_new("(s)", methods[pending]), "()"));
        g_variant_unref(state);
        state = current();
        ix = index_of(field(state, 0));
        if (ix == pending) pending = -1;
    }
    g_autofree char *output = NULL;
    if (ix >= 0) {
        last = ix;
        output = encode(state);
    } else {
        if (!entry[0]) cache_entries();
        output = g_strdup(entry[pending >= 0 ? pending : last >= 0 ? last : 0]);
    }
    if (g_strcmp0(previous, output)) {
        puts(output);
        fflush(stdout);
        g_free(previous);
        previous = g_steal_pointer(&output);
    }
    if (timer) g_source_remove(timer);
    timer = g_timeout_add(pending >= 0 ? 50 : 500, tick, NULL);
}

static gboolean tick(gpointer unused) {
    (void)unused;
    timer = 0;
    refresh(FALSE);
    return G_SOURCE_REMOVE;
}

// Leave multi-layout shortcuts to the full implementation. Check before
// consuming the line so the replacement process receives the same command.
static gboolean simple_layout(void) {
    char *argv[] = {"hyprctl", "-j", "devices", NULL};
    g_autofree char *output = NULL;
    int status = 0;
    if (!g_spawn_sync(NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDERR_TO_DEV_NULL,
                      NULL, NULL, &output, NULL, &status, NULL) || status) return FALSE;
    json_object *obj = json_tokener_parse(output);
    if (!obj) return FALSE;
    json_object *keys = json_object_object_get(obj, "keyboards");
    gboolean ok = json_object_is_type(keys, json_type_array) && json_object_array_length(keys) > 0;
    for (size_t i = 0; ok && i < json_object_array_length(keys); i++) {
        json_object *k = json_object_array_get_idx(keys, i);
        const char *layout = json_object_get_string(json_object_object_get(k, "layout"));
        if (!layout || strchr(layout, ',')) ok = FALSE;
    }
    json_object_put(obj);
    return ok;
}

static gboolean input(gint fd, GIOCondition condition, gpointer unused) {
    (void)unused;
    static char line[64];
    static size_t n;
    if (!(condition & G_IO_IN)) {
        g_main_loop_quit(loop);
        return G_SOURCE_REMOVE;
    }
    if (!n && !simple_layout()) fallback();
    char c;
    if (read(fd, &c, 1) != 1) {
        g_main_loop_quit(loop);
        return G_SOURCE_REMOVE;
    }
    if (c == '\n') {
        line[n] = 0;
        n = 0;
        if (!strcmp(line,"cycle") || !strcmp(line,"cycle back")) refresh(TRUE);
    } else if (n < sizeof(line)-1) line[n++] = c;
    return G_SOURCE_CONTINUE;
}

static void changed(GFileMonitor *watch, GFile *f, GFile *other,
                    GFileMonitorEvent event, gpointer data) {
    (void)watch; (void)f; (void)other; (void)event; (void)data;
    fallback();
}

static void retired(GDBusConnection *connection, const gchar *sender, const gchar *path,
                    const gchar *api, const gchar *event, GVariant *args, gpointer user) {
    (void)connection; (void)sender; (void)path; (void)api;
    (void)event; (void)args; (void)user;
    fallback();
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    reader = argv[1];
    if (!g_path_is_absolute(argv[2]) || !g_file_test(argv[2], G_FILE_TEST_IS_REGULAR)) fallback();
    g_autoptr(GFile) file = g_file_new_for_path(argv[2]);
    g_autoptr(GFileMonitor) watcher = g_file_monitor_file(file, G_FILE_MONITOR_WATCH_MOVES, NULL, NULL);
    if (!watcher) fallback();
    g_signal_connect(watcher, "changed", G_CALLBACK(changed), NULL);
    bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (!bus) fallback();
    g_dbus_connection_signal_subscribe(bus, "org.freedesktop.DBus", "org.freedesktop.DBus",
        "NameOwnerChanged", "/org/freedesktop/DBus", NAME, G_DBUS_SIGNAL_FLAGS_NONE, retired, NULL, NULL);
    g_dbus_connection_signal_subscribe(bus, NAME, API, "InputMethodGroupsChanged", "/controller",
        NULL, G_DBUS_SIGNAL_FLAGS_NONE, retired, NULL, NULL);
    configure();
    loop = g_main_loop_new(NULL, FALSE);
    g_unix_fd_add(STDIN_FILENO, G_IO_IN | G_IO_ERR | G_IO_HUP, input, NULL);
    refresh(FALSE);
    g_main_loop_run(loop);
    return 0;
}
