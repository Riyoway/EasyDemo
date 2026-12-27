"""Opt-in foreground input for custom controls. No hooks or global listeners."""

import ctypes as C
import struct
import time
from ctypes import wintypes as W

from controls import absolute_axis, key_codes
from windows import api, check, scan_code, u, B, H, I, U


class Mouse(C.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG), ("data", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", C.c_size_t)]


class Keyboard(C.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", C.c_size_t)]


class Payload(C.Union):
    _fields_ = [("mouse", Mouse), ("key", Keyboard)]


class Input(C.Structure):
    _anonymous_ = ("payload",)
    _fields_ = [("type", W.DWORD), ("payload", Payload)]


class GuiInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("flags", W.DWORD), ("active", H), ("focus", H),
                ("capture", H), ("menu", H), ("move_size", H), ("caret", H), ("rect", W.RECT)]


api(u, "SendInput", U, U, C.POINTER(Input), I)
api(u, "GetForegroundWindow", H)
api(u, "SetForegroundWindow", B, H)
api(u, "GetGUIThreadInfo", B, W.DWORD, C.POINTER(GuiInfo))
api(u, "GetSystemMetrics", I, I)
api(u, "SetCursorPos", B, I, I)
api(u, "MonitorFromPoint", H, W.POINT, W.DWORD)
api(u, "VkKeyScanExW", C.c_short, W.WCHAR, H)
api(u, "GetKeyState", C.c_short, I)

BUTTONS = {"left":(0x02,0x04), "right":(0x08,0x10), "middle":(0x20,0x40)}
MOVE_ABSOLUTE = 0x0001 | 0x4000 | 0x8000  # MOVE | VIRTUALDESK | ABSOLUTE
SCANCODE, EXTENDED, UP, UNICODE = 0x08, 0x01, 0x02, 0x04


def mouse(flags, x=0, y=0, data=0):
    return Input(type=0, mouse=Mouse(x, y, data, flags, 0, 0))


def key(scan, flags):
    return Input(type=1, key=Keyboard(0, scan, flags, 0, 0))


def send(*events):
    packet = (Input * len(events))(*events)
    written = u.SendInput(len(events), packet, C.sizeof(Input))
    if written != len(events):
        # Release accepted downs or the unfinished suffix of a release batch.
        # Never retry a press, text entry or click after a partial write.
        pending = {}
        for event in events[:written]:
            if event.type != 1:
                continue
            ident = event.key.scan, event.key.flags & ~UP
            if event.key.flags & UP:
                pending.pop(ident, None)
            else:
                pending[ident] = key(event.key.scan, event.key.flags | UP)
        cleanup = list(reversed(pending.values()))
        if all(e.type == 1 and e.key.flags & UP for e in events):
            cleanup.extend(events[written:])
        for release in cleanup:
            u.SendInput(1, C.byref(release), C.sizeof(Input))
        raise OSError(f"SendInput accepted {written}/{len(events)} events. "
                      "Check the foreground window and application permission level.")


def cursor():
    p = W.POINT()
    check(u.GetCursorPos(C.byref(p)))
    return p.x, p.y


def nearby(a, b):
    return all(abs(x-y) <= 2 for x,y in zip(a,b))


class Foreground:
    def __init__(self, window):
        self.window = window
        self.hwnd = window.hwnd
        self.last = self.pressed = None
        self.original = cursor()
        self.check_idle()
        if not u.MonitorFromWindow(self.hwnd, 0):
            raise OSError("Foreground input needs a visible window on a monitor")
        if u.GetForegroundWindow() != self.hwnd:
            u.SetForegroundWindow(self.hwnd)
            deadline = time.monotonic() + .8
            while u.GetForegroundWindow() != self.hwnd and time.monotonic() < deadline:
                time.sleep(.02)
        self.guard()

    @staticmethod
    def check_idle():
        if any(u.GetAsyncKeyState(vk) & 0x8000 for vk in (1,2,4,16,17,18,91,92,123)):
            raise OSError("A mouse button, modifier or F12 is held. Foreground input stopped.")

    def guard(self, keyboard=False):
        self.window.guard()
        if u.GetAsyncKeyState(123) & 0x8000:
            raise OSError("F12 stopped foreground input")
        info = GuiInfo(size=C.sizeof(GuiInfo))
        check(u.GetGUIThreadInfo(0, C.byref(info)))
        if (u.GetForegroundWindow() != self.hwnd or info.active != self.hwnd
                or not u.IsWindowEnabled(self.hwnd)
                or (info.capture and u.GetAncestor(info.capture, 2) != self.hwnd)
                or (keyboard and (not info.focus or u.GetAncestor(info.focus, 2) != self.hwnd))):
            raise OSError("Target lost foreground, capture or keyboard focus. Input stopped.")
        if self.last and not nearby(cursor(), self.last):
            raise OSError("Pointer moved outside the scripted path. Input stopped.")

    def hit(self, xy):
        width, height = self.window.size
        p = W.POINT(min(width-1,round(xy[0]*width)), min(height-1,round(xy[1]*height)))
        check(u.ClientToScreen(self.hwnd, C.byref(p)))
        if (not u.MonitorFromPoint(p, 0)
                or u.GetAncestor(u.WindowFromPoint(p), 2) != self.hwnd):
            raise OSError("Destination is offscreen or covered by another window")
        return p.x, p.y

    def move(self, xy):
        self.guard()
        x, y = self.hit(xy)
        dx = absolute_axis(x, u.GetSystemMetrics(76), u.GetSystemMetrics(78))
        dy = absolute_axis(y, u.GetSystemMetrics(77), u.GetSystemMetrics(79))
        send(mouse(MOVE_ABSOLUTE, dx, dy))
        self.last = x,y
        # The system input queue may not have dispatched the packet yet.
        # Wait briefly without sending extra motion or clicking a stale point.
        deadline = time.monotonic() + .05
        while not nearby(cursor(), self.last):
            if time.monotonic() >= deadline or u.GetForegroundWindow() != self.hwnd:
                raise OSError("Pointer failed to reach the requested point. Input stopped.")
            time.sleep(.001)

    def guard_point(self):
        self.guard()
        pos = cursor()
        if not nearby(pos, self.hit(self.window.last)) or (
                u.GetAncestor(u.WindowFromPoint(W.POINT(*pos)), 2) != self.hwnd):
            raise OSError("Cursor no longer points at the selected client")

    def button(self, down, button):
        if down:
            self.guard_point()
            self.check_idle()
            send(mouse(BUTTONS[button][0]))
            self.pressed = button
        elif self.pressed:
            # An emergency release must work even after losing focus mid-drag.
            send(mouse(BUTTONS[self.pressed][1]))
            self.pressed = None

    def scroll(self, delta):
        self.guard_point()
        send(mouse(0x0800, data=-delta))

    def type_char(self, char):
        self.guard(keyboard=True)
        self.check_idle()
        events = []
        for (unit,) in struct.iter_unpack("<H", char.encode("utf-16-le")):
            events.extend((key(unit, UNICODE), key(unit, UNICODE|UP)))
        send(*events)

    def key(self, name, wait, seconds):
        self.press_codes(key_codes(name), wait, seconds)

    def layout_text(self, text):
        """Resolve the complete string before typing any partial text."""
        self.guard(keyboard=True)
        layout = u.GetKeyboardLayout(u.GetWindowThreadProcessId(self.hwnd, None))
        result = []
        for char in text:
            value = u.VkKeyScanExW(char, layout) if char.isprintable() and ord(char) <= 65535 else -1
            if value < 0 or value >> 8 not in (0,1):
                raise ValueError("This character needs a different layout or Unicode mode")
            vk, shifted = value & 255, bool(value >> 8)
            if char.isalpha() and u.GetKeyState(20) & 1:
                shifted = not shifted
            result.append(([16] if shifted else []) + [vk])
        return result

    def press_codes(self, codes, wait, seconds):
        self.guard(keyboard=True)
        self.check_idle()
        if any(u.GetAsyncKeyState(vk) & 0x8000 for vk in codes):
            raise OSError("Requested key is already held")
        mapped = [scan_code(self.hwnd, vk) for vk in codes]
        press = [key(scan, SCANCODE | (EXTENDED if ext else 0)) for scan,ext in mapped]
        release = [key(k.key.scan, k.key.flags|UP) for k in reversed(press)]
        send(*press)
        try:
            wait(seconds)
        finally:
            send(*release)

    def close(self):
        if self.pressed:
            self.button(False, self.pressed)
        if self.last and u.GetForegroundWindow() == self.hwnd and nearby(cursor(), self.last):
            u.SetCursorPos(*self.original)
