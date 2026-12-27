"""Read one window's Windows Graphics Capture stream through FFmpeg."""

import subprocess as sp
import threading
import time
from functools import lru_cache

from motion import number


@lru_cache(maxsize=1)
def available():
    try:
        probe = sp.run(["ffmpeg", "-hide_banner", "-h", "filter=gfxcapture"],
                       capture_output=True, timeout=5, creationflags=getattr(sp, "CREATE_NO_WINDOW", 0))
    except (OSError, sp.TimeoutExpired):
        return False
    help_text = probe.stdout + probe.stderr
    return all(name in help_text for name in (b"hwnd", b"capture_cursor", b"capture_border"))


def command(hwnd, fps):
    if type(hwnd) is not int or hwnd <= 0:
        raise ValueError("Graphics Capture requires a nonzero window handle")
    rate = number(fps, 1, 60, "captureFps")
    # No monitor index or name matching. The filter strips non-client borders.
    graph = (f"gfxcapture=hwnd={hwnd}:capture_cursor=0:capture_border=0:max_framerate={rate:g}"
             ",hwdownload,format=bgra,format=rgb24")
    return ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
            "-filter_complex_threads", "1", "-filter_complex", graph, "-threads", "1",
            "-c:v", "ppm", "-fps_mode", "passthrough", "-flush_packets", "1",
            "-f", "image2pipe", "pipe:1"]


def read_frame(stream, size):
    # FFmpeg's PPM header lets us reject geometry changes before reading pixels.
    if stream.readline(8) != b"P6\n":
        raise OSError("Graphics Capture stream ended or returned an invalid frame")
    dims = tuple(int(part) for part in stream.readline(48).split())
    if dims != size or stream.readline(8) != b"255\n":
        raise OSError(f"Graphics Capture returned {dims}, expected client size {size}")
    count = size[0] * size[1] * 3
    pixels = stream.read(count)
    if len(pixels) != count:
        raise OSError("Incomplete Graphics Capture frame")
    return pixels


class GraphicsCapture:
    """Drain hardware frames independently of pointer timing and PNG writes."""

    def __init__(self, hwnd, size, fps):
        if not available():
            raise OSError("This FFmpeg build lacks gfxcapture with hwnd support")
        self.size = size
        self.ready = threading.Event()
        self.stopping = threading.Event()
        self.latest = self.previous = self.image = self.error = None
        self.proc = sp.Popen(command(hwnd, fps), stdin=sp.DEVNULL, stdout=sp.PIPE,
                             stderr=sp.DEVNULL, creationflags=getattr(sp, "CREATE_NO_WINDOW", 0))
        self.reader = threading.Thread(target=self._drain, daemon=True, name="EasyDemo-WGC")
        self.reader.start()

    def _drain(self):
        try:
            while not self.stopping.is_set():
                pixels = read_frame(self.proc.stdout, self.size)
                # Keep a single current frame. Static windows may stop presenting.
                if pixels != self.latest:
                    self.latest = pixels
                    self.ready.set()
        except (ValueError, OSError) as exc:
            self.error = str(exc)
            self.ready.set()

    def current(self):
        from PIL import Image
        if self.error or self.proc.poll() is not None:
            raise OSError(self.error or "Graphics Capture process exited")
        pixels = self.latest
        if pixels is not self.previous:
            self.image = Image.frombytes("RGB", self.size, pixels)
            self.previous = pixels
        return self.image

    def warm_up(self, check_image, timeout=2.5):
        # The compositor may initially supply an empty surface. Do not start
        # input until a real frame has arrived, with a finite startup deadline.
        deadline = time.monotonic() + timeout
        last_error = "No frame from Graphics Capture"
        while self.ready.wait(max(0., deadline-time.monotonic())):
            self.ready.clear()
            image = self.current()
            if image is not None:
                try:
                    check_image(image)
                    return
                except ValueError:
                    last_error = "Graphics Capture returned only blank frames"
            if time.monotonic() >= deadline:
                break
        raise OSError(last_error)

    def close(self):
        self.stopping.set()
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            self.proc.wait(timeout=2)
        except sp.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.reader.join(timeout=2)
        self.proc.stdout.close()
