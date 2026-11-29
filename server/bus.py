"""Small synchronous D-Bus helpers over PyGObject."""

from gi.repository import Gio, GLib

SESSION = Gio.BusType.SESSION
SYSTEM = Gio.BusType.SYSTEM

# Short so that one hung program (a frozen media player, say) cannot stall the
# remote. Arbitrary; local calls normally answer within a few milliseconds.
TIMEOUT_MS = 1000


def call(bus, name, path, interface, method, signature=None, args=()):
    connection = Gio.bus_get_sync(bus, None)
    parameters = GLib.Variant(f"({signature})", args) if signature else None
    reply = connection.call_sync(
        name, path, interface, method, parameters, None, Gio.DBusCallFlags.NONE, TIMEOUT_MS, None
    )
    return reply.unpack()


def get_all(bus, name, path, interface):
    (properties,) = call(
        bus, name, path, "org.freedesktop.DBus.Properties", "GetAll", "s", (interface,)
    )
    return properties
