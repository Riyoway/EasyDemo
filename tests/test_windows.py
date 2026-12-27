"""Windows regression checks. No test sends events to the desktop."""

import io
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from PIL import Image
from capture import Recorder, validate_plan, read
from controls import absolute_axis, key_codes
from wgc import command, read_frame

if sys.platform == "win32":
    import windows
    import win_input as wi


class WindowPlanTests(unittest.TestCase):
    def test_examples_validate_before_launch(self):
        for name in ("windows", "windows-gpu", "web"):
            validate_plan(read(Path(__file__).parents[1] / "assets" / f"{name}.json"))

    def test_invalid_windows_settings_before_input(self):
        for step in [dict(op="key",key="F12"), dict(op="key",key="Ctrl+K"),
                     dict(op="click",at=[.2,.4],button="four"),
                     dict(op="click",at=[.3,.6],expectChange=[.8,0,.4,1]),
                     dict(op="key",key="A",hold=-1)]:
            with self.subTest(step=step), self.assertRaises(ValueError):
                validate_plan(dict(kind="windows", steps=[step]))
        with self.assertRaises(ValueError):
            validate_plan(dict(kind="windows", steps=[], inputBackend="sendinput"))
        with self.assertRaises(ValueError):
            validate_plan(dict(kind="windows", observe=10), foreground=True)
        with self.assertRaises(ValueError):
            validate_plan(dict(kind="web", steps=[]), foreground=True)
        validate_plan(dict(kind="windows", steps=[dict(op="key",key="Ctrl+K")]), True)

    def test_monitor_coordinates_include_negative_origins(self):
        for pixel in [-1920, -1, 0, 9, 2559]:
            encoded = absolute_axis(pixel,-1920,4480)
            self.assertEqual(encoded * 4480 // 65536 - 1920, pixel)
        with self.assertRaises(OSError):
            absolute_axis(2560,-1920,4480)

    def test_supported_keys(self):
        self.assertEqual(key_codes("ctrl+Shift+K"), [17,16,75])
        self.assertEqual(key_codes("ArrowRight"), [0x27])
        for key in ("F12", "Alt+Tab", "Ctrl+Ctrl+R", "Ctrl+", "A+B"):
            with self.assertRaises(ValueError):
                key_codes(key)
        plan = {"kind":"windows", "steps":[{"op":"type","text":"A","textMode":"scancode"}]}
        with self.assertRaisesRegex(ValueError,"foreground"):
            validate_plan(plan)
        validate_plan(plan, True)

    def test_gpu_command_is_hwnd_only(self):
        cmd = command(0x10528, 50)
        graph = cmd[cmd.index("-filter_complex")+1]
        self.assertIn("gfxcapture=hwnd=66856:",graph)
        self.assertIn("capture_cursor=0",graph)
        self.assertIn("capture_border=0",graph)
        for option in ("monitor_idx", "hmonitor", "window_title", "desktop"):
            self.assertNotIn(option, graph)
        for handle in (0,-1,None,"3:monitor_idx=0"):
            with self.assertRaises(ValueError):
                command(handle, 60)

    def test_stream_boundaries_and_size_checks(self):
        data = b"P6\n2 1\n255\n" + bytes(range(6))
        stream = io.BytesIO(data*2)
        self.assertEqual(read_frame(stream,(2,1)),bytes(range(6)))
        self.assertEqual(read_frame(stream,(2,1)),bytes(range(6)))
        for raw in (b"",data[:-1],data.replace(b"2 1",b"1 2")):
            with self.assertRaises(OSError):
                read_frame(io.BytesIO(raw),(2,1))

    def test_result_check_never_replays_a_failed_action(self):
        device = Mock()
        rec = Recorder(device, None, 30, None, False)
        rec.size = (120,90)
        rec.last_frame = Image.new("RGB",rec.size,"white")
        rec.xy = (.3,.4)
        rec.play = Mock()
        rec.sample = Mock()
        step = dict(op="click", at=[.3,.4],expectChange=[.2,.2,.6,.6],timeout=0)
        with self.assertRaisesRegex(ValueError,"No action was replayed"):
            rec.action(step)
        self.assertEqual(device.button.call_count, 2)
        self.assertEqual(rec.checks,[])
        before = rec.patch(step["expectChange"])
        rec.last_frame.paste("blue",(25,20,75,60))
        rec.verify_change(step["expectChange"],before,0)
        self.assertGreater(rec.checks[0]["rms"],6)


@unittest.skipUnless(sys.platform == "win32", "native Windows packet format")
class ForegroundTests(unittest.TestCase):
    def setUp(self):
        # Replace user32 at the actual boundary. Packet layout, the driver and
        # all guard conditions execute, but no OS mouse or keyboard is touched.
        self.api = Mock()
        for module in (wi, windows):
            mock = patch.object(module,"u",self.api)
            mock.start()
            self.addCleanup(mock.stop)
        self.position = (0,0)
        self.focus, self.active, self.capture = 810,810,None
        self.events = []
        self.window = Mock(hwnd=810,size=(960,540),last=(.5,.5))
        api = self.api
        api.GetAsyncKeyState.return_value = 0
        api.MonitorFromWindow.return_value = 1
        api.MonitorFromPoint.return_value = 1
        api.GetForegroundWindow.return_value = 810
        api.IsWindowEnabled.return_value = 1
        api.GetGUIThreadInfo.side_effect = self.gui
        api.GetCursorPos.side_effect = self.cursor
        api.ClientToScreen.return_value = True
        api.GetAncestor.side_effect = lambda h, root: h
        api.WindowFromPoint.return_value = 810
        api.GetSystemMetrics.side_effect = {76:-1920,77:0,78:4480,79:1440}.__getitem__
        api.SendInput.side_effect = self.sink
        api.MapVirtualKeyExW.side_effect = lambda vk, *_: {0x11:29,0x27:77,0x41:30}[vk]
        self.driver = wi.Foreground(self.window)

    def gui(self, thread, ptr):
        ptr._obj.focus,ptr._obj.active,ptr._obj.capture = self.focus,self.active,self.capture
        return True

    def cursor(self, ptr):
        ptr._obj.x,ptr._obj.y = self.position
        return True

    def sink(self, n, batch, size):
        self.assertEqual(size, 40 if wi.C.sizeof(wi.H)==8 else 28)
        for packet in batch:
            if packet.type:
                self.events.append(("key",packet.key.scan,packet.key.flags))
            else:
                event = packet.mouse
                self.events.append(("mouse",event.flags,event.data))
                if event.flags == wi.MOVE_ABSOLUTE:
                    self.position=(event.x*4480//65536-1920,event.y*1440//65536)
        return n

    def test_mouse_packets_and_restore(self):
        self.driver.move((.5,.5))
        self.assertEqual(self.position,(480,270))
        self.driver.button(True,"right")
        self.driver.button(False,"right")
        self.driver.scroll(120)
        self.assertEqual(self.events[-3:], [("mouse",8,0),("mouse",16,0),("mouse",2048,2**32-120)])
        self.driver.close()
        self.api.SetCursorPos.assert_called_once_with(0,0)

    def test_off_target_or_changed_focus_stops_input(self):
        self.api.WindowFromPoint.return_value = 9
        with self.assertRaisesRegex(OSError,"covered"):
            self.driver.move((.5,.5))
        self.focus = 9
        with self.assertRaisesRegex(OSError,"focus"):
            self.driver.type_char("A")
        self.capture = 34
        with self.assertRaisesRegex(OSError,"capture"):
            self.driver.move((.3,.3))
        self.api.SendInput.assert_not_called()

    def test_chord_release_on_interruption_and_extended_scan(self):
        def interrupt(t):
            self.active = 812
            self.driver.guard()
        with self.assertRaises(OSError):
            self.driver.key("Ctrl+ArrowRight",interrupt,.2)
        self.assertEqual(self.events,[("key",29,8),("key",77,9),("key",77,11),("key",29,10)])

    def test_short_writes_retry_only_releases(self):
        records = []
        def short(n, batch, size):
            if n == 1:
                records.append((batch._obj.key.scan, batch._obj.key.flags))
            return 1
        self.api.SendInput.side_effect = short
        with self.assertRaises(OSError):
            wi.send(wi.key(29,8),wi.key(30,8))
        self.assertEqual(records, [(29,10)])
        with self.assertRaises(OSError):
            wi.send(wi.key(30,10),wi.key(29,10))
        self.assertEqual(records, [(29,10),(29,10)])

    def test_unicode_surrogates(self):
        self.driver.type_char("\U0001F30D")
        self.assertEqual(self.events,[("key",0xd83c,4),("key",0xd83c,6),
                                      ("key",0xdf0d,4),("key",0xdf0d,6)])

    def test_layout_typing_and_unavailable_character(self):
        self.api.VkKeyScanExW.side_effect = lambda char, layout: {"a":65,"A":321}.get(char,-1)
        self.api.GetKeyState.return_value = 0
        self.assertEqual(self.driver.layout_text("aA"),[[65],[16,65]])
        self.api.GetKeyState.return_value = 1
        self.assertEqual(self.driver.layout_text("aA"),[[16,65],[65]])
        with self.assertRaisesRegex(ValueError,"Unicode"):
            self.driver.layout_text("a\U0001F30D")
        self.api.SendInput.assert_not_called()

    def test_ambiguous_or_stale_target(self):
        candidates = [dict(hwnd=1,pid=21,title="App"),dict(hwnd=2,pid=22,title="App")]
        with patch.object(windows, "windows", return_value=candidates):
            with self.assertRaisesRegex(ValueError,"Matched 2"):
                windows.lookup({"title":"App"})
            with self.assertRaisesRegex(ValueError,"Matched 0"):
                windows.lookup({"hwnd":1,"pid":22})
            self.assertEqual(windows.lookup({"hwnd":2,"pid":22}),candidates[1])

    def test_auto_fallback_before_input_but_never_on_forced_wgc(self):
        target = windows.Window.__new__(windows.Window)
        target.hwnd, target.size = 810,(960,540)
        target.guard = Mock()
        target.graphics = target.driver = target.pressed = None
        with patch("wgc.GraphicsCapture") as stream, patch.object(windows,"g") as g:
            stream.return_value.warm_up.side_effect = OSError("Blank")
            target.backend = "wgc"
            with self.assertRaisesRegex(OSError,"Graphics Capture failed"):
                target._initialize_capture(40)
            g.CreateCompatibleDC.assert_not_called()
            target.backend = "auto"
            with patch("sys.stderr",io.StringIO()):
                target._initialize_capture(40)
            self.assertEqual(target.backend,"printwindow")
            stream.return_value.close.assert_called_once()
            g.CreateCompatibleDC.assert_called_once()
            self.api.SendInput.assert_not_called()
            target.close()

    def test_abort_and_mouse_release(self):
        self.driver.move((.5,.5))
        self.driver.button(True,"left")
        self.api.GetAsyncKeyState.side_effect = lambda key: 0x8000 if key==123 else 0
        with self.assertRaisesRegex(OSError,"F12"):
            self.driver.move((.6,.6))
        self.driver.close()
        self.assertEqual(self.events[-1],("mouse",4,0))

    def test_pointer_takeover(self):
        self.driver.move((.5,.5))
        self.position = (80,90)
        with self.assertRaisesRegex(OSError,"moved"):
            self.driver.button(True,"left")
        self.driver.close()
        self.api.SetCursorPos.assert_not_called()
        self.assertEqual(len(self.events),1)

    def test_blocked_activation(self):
        self.api.GetForegroundWindow.return_value = 99
        with patch.object(wi.time,"monotonic",side_effect=[0,1]),self.assertRaises(OSError):
            wi.Foreground(self.window)
        self.api.SendInput.assert_not_called()
