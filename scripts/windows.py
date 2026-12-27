"""Window-scoped capture and input. No desktop fallback and no global hooks."""

import ctypes as C
import struct
import sys
import time
from ctypes import wintypes as W

from PIL import Image

from motion import clamp, number

u = C.WinDLL("user32", use_last_error=True)
g = C.WinDLL("gdi32", use_last_error=True)
H, U, I, P, B = W.HWND, W.UINT, C.c_int, C.c_void_p, W.BOOL
enum_proc = C.WINFUNCTYPE(B, H, W.LPARAM)


def api(dll, name, result, *args):
    f = getattr(dll, name)
    f.argtypes, f.restype = args, result
    return f


api(u, "SetThreadDpiAwarenessContext", H, H)(-4)
api(u, "GetClientRect", B, H, C.POINTER(W.RECT))
api(u, "MonitorFromWindow", H, H, W.DWORD)
api(u, "GetWindowDisplayAffinity", B, H, C.POINTER(W.DWORD))
api(u, "GetKeyboardLayout", H, W.DWORD)
api(u, "MapVirtualKeyExW", U, U, U, H)
api(u, "GetWindowThreadProcessId", W.DWORD, H, C.POINTER(W.DWORD))
api(u, "EnumWindows", B, enum_proc, W.LPARAM)
api(u, "GetWindowTextW", I, H, W.LPWSTR, I)
api(u, "IsWindowVisible", B, H)
api(u, "IsIconic", B, H)
api(u, "IsHungAppWindow", B, H)
api(u, "IsWindowEnabled", B, H)
api(u, "GetCursorPos", B, C.POINTER(W.POINT))
api(u, "GetAsyncKeyState", C.c_short, I)
api(u, "GetAncestor", H, H, U)
api(u, "WindowFromPoint", H, W.POINT)
api(u, "ClientToScreen", B, H, C.POINTER(W.POINT))
api(u, "ScreenToClient", B, H, C.POINTER(W.POINT))
api(u, "ChildWindowFromPointEx", H, H, W.POINT, U)
api(u, "PostMessageW", B, H, U, W.WPARAM, W.LPARAM)
api(u, "PrintWindow", B, H, H, U)
api(g, "CreateCompatibleDC", H, H)
api(g, "CreateDIBSection", H, H, P, U, C.POINTER(P), H, W.DWORD)
api(g, "SelectObject", H, H, H)
api(g, "DeleteObject", B, H)
api(g, "DeleteDC", B, H)
api(g, "GdiFlush", B)


def check(value):
    if not value:
        raise C.WinError(C.get_last_error())
    return value


def pid_of(hwnd):
    pid = W.DWORD()
    u.GetWindowThreadProcessId(hwnd, C.byref(pid))
    return pid.value


def client(hwnd):
    r = W.RECT()
    check(u.GetClientRect(hwnd, C.byref(r)))
    return r.right, r.bottom


def windows(include_untitled=False):
    result = []

    @enum_proc
    def visit(hwnd, unused):
        if u.IsWindowVisible(hwnd):
            text = C.create_unicode_buffer(1024)
            if u.GetWindowTextW(hwnd, text, len(text)) or include_untitled:
                result.append(dict(hwnd=hwnd, pid=pid_of(hwnd), title=text.value))
        return True

    check(u.EnumWindows(visit, 0))
    return result


def lookup(spec):
    if not (spec.get("hwnd") or spec.get("title")):
        raise ValueError("Select one window by hwnd or exact title")
    # Never wait for a stale handle to be reassigned to a new window.
    wait = number(spec.get("windowTimeout", 3), 0, 60, "windowTimeout")
    deadline = time.monotonic() + (0 if spec.get("hwnd") else wait)
    while True:
        matches = [w for w in windows(include_untitled=bool(spec.get("hwnd")))
                   if all(spec.get(k) in (None, w[k]) for k in ("hwnd", "pid", "title"))]
        if matches or time.monotonic() >= deadline:
            break
        time.sleep(.10)
    if len(matches) != 1:
        raise ValueError(f"Matched {len(matches)} windows. Use windows to check the current hwnd and pid.")
    return matches[0]


def packed(p):
    return (p.x & 65535) | (p.y & 65535) << 16


def scan_code(hwnd, vk):
    layout = u.GetKeyboardLayout(u.GetWindowThreadProcessId(hwnd, None))
    code = u.MapVirtualKeyExW(vk, 4, layout)
    if not code:
        raise ValueError(f"No scan code for virtual key {vk} on the target keyboard layout")
    # Some layouts report the shared keypad scan code without its E0 prefix.
    # Our named navigation keys always refer to the separate navigation block.
    navigation = 0x21 <= vk <= 0x28 or vk in (0x2D, 0x2E)
    return code & 255, navigation or bool(code & 0xff00)


class Window:
    def __init__(self, spec, foreground=False):
        w = lookup(spec)
        self.hwnd, self.pid = w["hwnd"], w["pid"]
        self.size = width, height = client(self.hwnd)
        if spec.get("client") and list(self.size) != spec["client"]:
            raise ValueError(f"Client size changed to {self.size}. Inspect before clicking.")
        if min(self.size) < 8 or width * height > 40000000:
            raise ValueError(f"Unusable client size {self.size}")
        self.dc = self.bmp = self.original = self.graphics = self.driver = None
        self.target = self.hwnd
        self.pressed = None
        self.last = (.5, .5)
        self.sample_down = False
        self.input_backend = "observe" if "observe" in spec else "messages"
        self.backend = spec.get("captureBackend", "auto")
        if self.backend not in ("auto", "wgc", "printwindow"):
            raise ValueError("captureBackend must be auto, wgc or printwindow")
        try:
            self.guard()
            self._initialize_capture(spec.get("captureFps", 40))
            if foreground:
                if "observe" in spec:
                    raise ValueError("Do not combine --foreground and observe")
                from win_input import Foreground
                self.driver = Foreground(self)
                self.input_backend = "sendinput"
        except BaseException:
            self.close()
            raise

    def _initialize_capture(self, fps):
        from capture import check_image
        from wgc import GraphicsCapture
        if self.backend == "wgc" or (self.backend == "auto" and u.MonitorFromWindow(self.hwnd, 0)):
            try:
                self.graphics = GraphicsCapture(self.hwnd, self.size, fps)
                self.graphics.warm_up(check_image)
                self.guard()
                self.backend = "wgc"
                return
            except OSError as exc:
                if self.backend == "wgc":
                    raise OSError(f"Windows Graphics Capture failed: {exc}") from exc
                if self.graphics:
                    self.graphics.close()
                    self.graphics = None
                self.guard()
                print(f"WGC unavailable ({exc}). Checking PrintWindow before input.", file=sys.stderr)
        self.backend = "printwindow"
        width, height = self.size
        self.dc = check(g.CreateCompatibleDC(None))
        # Negative height gives us top-to-bottom rows without a vertical flip.
        header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = P()
        self.bmp = check(g.CreateDIBSection(self.dc, header, 0, C.byref(self.bits), None, 0))
        self.original = check(g.SelectObject(self.dc, self.bmp))

    def close(self):
        try:
            if self.driver:
                self.driver.close()
            elif self.pressed:
                self.button(False, self.pressed_button)
        finally:
            if self.graphics:
                self.graphics.close()
            if self.original:
                g.SelectObject(self.dc, self.original)
            if self.bmp:
                g.DeleteObject(self.bmp)
            if self.dc:
                g.DeleteDC(self.dc)

    def guard(self):
        h = self.hwnd
        if (pid_of(h) != self.pid or not u.IsWindowVisible(h) or u.IsIconic(h)
                or u.IsHungAppWindow(h) or client(h) != self.size):
            raise OSError("The target closed, froze, was minimized or resized. Take stopped.")
        affinity = W.DWORD()
        if u.GetWindowDisplayAffinity(h, C.byref(affinity)) and affinity.value:
            raise OSError("The selected window restricts capture. Choose another source.")

    def grab(self):
        self.guard()
        if self.driver:
            self.driver.guard()
        if self.graphics:
            return self.graphics.current()
        check(u.PrintWindow(self.hwnd, self.dc, 3))
        check(g.GdiFlush())
        data = C.string_at(self.bits, self.size[0] * self.size[1] * 4)
        return Image.frombytes("RGB", self.size, data, "raw", "BGRX")

    def position(self, xy, child=None):
        self.guard()
        p = W.POINT(*(min(n-1, round(q*n)) for q, n in zip(xy, self.size)))
        h = self.hwnd
        if child is None:
            for _ in range(32):
                nxt = u.ChildWindowFromPointEx(h, p, 1 | 2 | 4)
                if not nxt or nxt == h:
                    break
                check(u.ClientToScreen(h, C.byref(p)))
                check(u.ScreenToClient(nxt, C.byref(p)))
                h = nxt
        else:
            check(u.ClientToScreen(h, C.byref(p)))
            check(u.ScreenToClient(child, C.byref(p)))
            h = child
        return h, p

    def post(self, h, msg, wp, lp):
        if (pid_of(h) != self.pid or u.GetAncestor(h, 2) != self.hwnd
                or not u.IsWindowEnabled(self.hwnd) or not u.IsWindowEnabled(h)):
            raise OSError("Input target changed, is disabled or belongs to another process.")
        check(u.PostMessageW(h, msg, wp, lp))

    def move(self, xy):
        self.last = xy
        if self.driver:
            return self.driver.move(xy)
        h, p = self.position(xy, self.pressed)
        self.post(h, 0x200, self.pressed_mask if self.pressed else 0, packed(p))

    def button(self, down, button="left"):
        if self.driver:
            return self.driver.button(down, button)
        msg, mask = {"left":(0x201,1), "right":(0x204,2), "middle":(0x207,16)}[button]
        h, p = self.position(self.last, self.pressed)
        self.post(h, msg if down else msg+1, mask if down else 0, packed(p))
        self.pressed = h if down else None
        self.pressed_mask, self.pressed_button = mask, button
        self.target = h

    def type_char(self, ch):
        if self.driver:
            return self.driver.type_char(ch)
        self.guard()
        data = ch.encode("utf-16-le")
        for c, in struct.iter_unpack("<H", data):
            self.post(self.target, 0x102, c, 1)

    def key(self, key, wait, seconds):
        if self.driver:
            return self.driver.key(key, wait, seconds)
        from controls import key_codes
        code, = key_codes(key)
        self.guard()
        scan, extended = scan_code(self.target, code)
        flags = 1 | scan << 16 | int(extended) << 24
        self.post(self.target, 0x100, code, flags)
        try:
            wait(seconds)
        finally:
            self.post(self.target, 0x101, code, flags | 0xC0000000)

    def scroll(self, pixels):
        if self.driver:
            return self.driver.scroll(pixels)
        h, p = self.position(self.last)
        check(u.ClientToScreen(h, C.byref(p)))
        self.post(h, 0x20A, (-pixels & 65535) << 16, packed(p))

    def observe(self):
        # Only sample the primary button while over the selected client.
        self.guard()
        p = W.POINT()
        if (not u.GetCursorPos(C.byref(p)) or u.GetAncestor(u.WindowFromPoint(p), 2) != self.hwnd
                or not u.ScreenToClient(self.hwnd, C.byref(p))
                or not (0 <= p.x < self.size[0] and 0 <= p.y < self.size[1])):
            self.sample_down = False
            return {"kind": "hide"}
        down = bool(u.GetAsyncKeyState(1) & 0x8000)
        kind = ("click" if down else "up") if self.sample_down != down else "move"
        self.sample_down = down
        return dict(kind=kind, x=clamp(p.x / self.size[0]), y=clamp(p.y / self.size[1]))
