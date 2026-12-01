"""What the PC plays (the other people on a call), recorded through WASAPI loopback with plain ctypes (no new package).

The sounddevice/PortAudio build Dictator ships lists no loopback devices, so this opens EVERY active playback device
(speakers, headset, HDMI...) in shared loopback mode itself: IMMDeviceEnumerator -> IAudioClient (LOOPBACK) ->
IAudioCaptureClient, and mixes them (the loudest device per 20 ms). A call app set to a speaker that is not the Windows
default is still heard. Read-only: nothing here plays, mutes or changes any device.

    cap = Loopback(on_block)       # on_block(np.ndarray float32 16 kHz mono), called from the capture thread
    cap.start(); ...; cap.stop()

WASAPI sends no packets while nothing is playing, so the gaps are filled with silence from the wall clock: the
stream keeps the same timeline as the microphone. Devices are listed again every 2 s: one plugged in joins, one
pulled out leaves.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time

import numpy as np

SR = 16000
ole32 = ctypes.WinDLL("ole32")


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    def __init__(self, s: str = ""):
        super().__init__()
        if s:
            ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), ctypes.byref(self))

    def __eq__(self, o):
        return bytes(self) == bytes(o)


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("wFormatTag", ctypes.c_uint16), ("nChannels", ctypes.c_uint16), ("nSamplesPerSec", ctypes.c_uint32),
                ("nAvgBytesPerSec", ctypes.c_uint32), ("nBlockAlign", ctypes.c_uint16),
                ("wBitsPerSample", ctypes.c_uint16), ("cbSize", ctypes.c_uint16)]


class WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("Format", WAVEFORMATEX), ("wValidBitsPerSample", ctypes.c_uint16), ("dwChannelMask", ctypes.c_uint32),
                ("SubFormat", GUID)]


CLSID_MMDeviceEnumerator = "BCDE0395-E52F-467C-8E3D-C4579291692E"
IID_IMMDeviceEnumerator = "A95664D2-9614-4F35-A746-DE8DB63617E6"
IID_IAudioClient = "1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"
IID_IAudioCaptureClient = "C8ADBD64-E71E-48a0-A4DE-185C395CD317"
SUBTYPE_FLOAT = "00000003-0000-0010-8000-00aa00389b71"
SUBTYPE_PCM = "00000001-0000-0010-8000-00aa00389b71"
E_RENDER = 0
SHARED, LOOPBACK = 0, 0x00020000
BUFFER_SILENT = 0x2
CLSCTX_ALL = 0x17

# vtable slots (IUnknown takes 0-2)
_ENUM_EnumAudioEndpoints = 3
_COL_GetCount, _COL_Item = 3, 4
_DEV_Activate, _DEV_GetId = 3, 5
DEVICE_STATE_ACTIVE = 1
FRAME = 320  # 20 ms at 16 kHz
_AC_Initialize, _AC_GetMixFormat, _AC_Start, _AC_Stop, _AC_GetService = 3, 8, 10, 11, 14
_CC_GetBuffer, _CC_ReleaseBuffer, _CC_GetNextPacketSize = 3, 4, 5


def _method(obj, index: int, *argtypes):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])
    return lambda *a: fn(obj, *a)


def _release(obj) -> None:
    if obj:
        _method(obj, 2)()


class Resampler:
    """Streaming mono resampler to 16 kHz: a short box low-pass, then linear interpolation. Plenty for speech."""

    def __init__(self, rate: int):
        self.rate = rate
        self.step = rate / SR
        self.box = max(1, int(round(self.step)))
        self.tail = np.zeros(0, np.float32)
        self.pos = 0.0  # next output position, in input samples relative to the start of `tail`

    def feed(self, x: np.ndarray) -> np.ndarray:
        if self.rate == SR:
            return x.astype(np.float32, copy=False)
        buf = np.concatenate([self.tail, x.astype(np.float32, copy=False)])
        if self.box > 1:
            sm = np.convolve(buf, np.ones(self.box, np.float32) / self.box, mode="same")
        else:
            sm = buf
        n_out = int(max(0.0, (len(buf) - 2 - self.pos) // self.step + 1)) if len(buf) > 2 else 0
        if n_out <= 0:
            self.tail = buf
            return np.zeros(0, np.float32)
        idx = self.pos + np.arange(n_out) * self.step
        i0 = idx.astype(np.int64)
        fr = (idx - i0).astype(np.float32)
        out = sm[i0] * (1 - fr) + sm[np.minimum(i0 + 1, len(sm) - 1)] * fr
        nxt = self.pos + n_out * self.step
        keep = int(nxt) - self.box  # keep a little history for the filter
        keep = max(0, keep)
        self.tail = buf[keep:]
        self.pos = nxt - keep
        return out.astype(np.float32)


class _Endpoint:
    """One playback device opened in shared loopback mode; its sound waits in `pending` (16 kHz mono) to be mixed."""

    def __init__(self, dev, dev_id: str):
        self.id = dev_id
        self.client, self.cap, self.fmt_p = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        self.pending: list[np.ndarray] = []
        self.n = 0
        self.heard = 0.0      # time.time() of the last packet with sound
        try:
            _method(dev, _DEV_Activate, ctypes.POINTER(GUID), wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(GUID(IID_IAudioClient)), CLSCTX_ALL, None, ctypes.byref(self.client))
            _method(self.client, _AC_GetMixFormat, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(self.fmt_p))
            wf = ctypes.cast(self.fmt_p, ctypes.POINTER(WAVEFORMATEX)).contents
            self.ch, rate, self.bits, self.align = wf.nChannels, wf.nSamplesPerSec, wf.wBitsPerSample, wf.nBlockAlign
            self.is_float = wf.wFormatTag == 3
            if wf.wFormatTag == 0xFFFE:
                ext = ctypes.cast(self.fmt_p, ctypes.POINTER(WAVEFORMATEXTENSIBLE)).contents
                self.is_float = ext.SubFormat == GUID(SUBTYPE_FLOAT)
            _method(self.client, _AC_Initialize, ctypes.c_int, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong,
                    ctypes.c_void_p, ctypes.c_void_p)(SHARED, LOOPBACK, 2_000_000, 0, self.fmt_p, None)  # 200 ms buffer
            _method(self.client, _AC_GetService, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(GUID(IID_IAudioCaptureClient)), ctypes.byref(self.cap))
            self.rs = Resampler(rate)
            self._size = _method(self.cap, _CC_GetNextPacketSize, ctypes.POINTER(ctypes.c_uint32))
            self._get = _method(self.cap, _CC_GetBuffer, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
                                ctypes.POINTER(wt.DWORD), ctypes.c_void_p, ctypes.c_void_p)
            self._rel = _method(self.cap, _CC_ReleaseBuffer, ctypes.c_uint32)
            _method(self.client, _AC_Start)()
        except Exception:
            self.close()
            raise

    def read(self) -> None:
        """Every packet waiting now (none while the device plays nothing). Raises OSError when the device is gone."""
        n = ctypes.c_uint32()
        self._size(ctypes.byref(n))
        while n.value:
            data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), wt.DWORD()
            self._get(ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)
            f = frames.value
            if flags.value & BUFFER_SILENT or not data.value:
                mono = np.zeros(f, np.float32)
            else:
                raw = ctypes.string_at(data.value, f * self.align)
                if self.is_float and self.bits == 32:
                    x = np.frombuffer(raw, "<f4")
                elif self.bits == 16:
                    x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
                elif self.bits == 32:
                    x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
                else:  # 24-bit packed
                    b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
                    x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) |
                          (b[:, 2].astype(np.int8).astype(np.int32) << 16)) / 8388608.0).astype(np.float32)
                mono = x.reshape(-1, self.ch).mean(axis=1) if self.ch > 1 else x
                if len(mono) and float(np.abs(mono).max()) > 1e-4:
                    self.heard = time.time()
            self._rel(f)
            y = self.rs.feed(mono)
            if len(y):
                self.pending.append(y)
                self.n += len(y)
            self._size(ctypes.byref(n))

    def take(self, n: int) -> np.ndarray:
        """The next n samples of this device (silence where it sent nothing)."""
        if not self.pending:
            return np.zeros(n, np.float32)
        buf = np.concatenate(self.pending) if len(self.pending) > 1 else self.pending[0]
        out, rest = buf[:n], buf[n:]
        if len(rest) > SR:  # this device runs ahead of the wall clock: keep the newest quarter second
            rest = rest[-SR // 4:]
        self.pending, self.n = ([rest] if len(rest) else []), len(rest)
        if len(out) < n:
            out = np.concatenate([out, np.zeros(n - len(out), np.float32)])
        return out

    def close(self) -> None:
        try:
            if self.client:
                _method(self.client, _AC_Stop)()
        except OSError:
            pass
        if self.fmt_p:
            ole32.CoTaskMemFree(self.fmt_p)
            self.fmt_p = ctypes.c_void_p()
        for o in (self.cap, self.client):
            try:
                _release(o)
            except OSError:
                pass
        self.cap, self.client = ctypes.c_void_p(), ctypes.c_void_p()


def mix(parts: list[np.ndarray]) -> np.ndarray:
    """Several devices into one stream: per 20 ms frame, the loudest device. Summing would double the sound when
    the same call plays on two devices (a virtual cable, a monitor copy) and blur it with the delay between them."""
    if len(parts) == 1:
        return parts[0]
    a = np.stack(parts)
    n = a.shape[1] // FRAME * FRAME
    if n:
        fr = a[:, :n].reshape(len(parts), -1, FRAME)
        pick = np.argmax((fr * fr).sum(axis=2), axis=0)
        head = fr[pick, np.arange(fr.shape[1])].reshape(-1)
    else:
        head = np.zeros(0, np.float32)
    tail = a[:, n:].max(axis=0) if a.shape[1] > n else np.zeros(0, np.float32)
    return np.concatenate([head, tail]).astype(np.float32)


class Loopback:
    """Every active playback device at once (speakers, headset, HDMI...): a call app set to a speaker that is not the
    Windows default is still heard. Devices are listed again every 2 s, so one plugged in mid-call joins and one
    pulled out leaves, with no gap on the timeline."""

    def __init__(self, on_block, poll_s: float = 0.01):
        self.on_block = on_block
        self.poll_s = poll_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.error: str | None = None
        self.device_id = ""    # the devices open now, joined by "|"
        self.devices: dict[str, _Endpoint] = {}
        self.samples = 0       # 16 kHz samples delivered so far (audio + filled silence)
        self.started = 0.0
        self.reopens = 0
        self._bad: dict[str, float] = {}  # device id -> try again after (a device that would not open)

    def start(self) -> None:
        self._stop.clear()
        self.samples, self.started = 0, time.time()
        self._thread = threading.Thread(target=self._run, name="loopback", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _emit(self, x: np.ndarray) -> None:
        if len(x) and not self._stop.is_set():
            self.samples += len(x)
            self.on_block(x)

    def _fill_to_clock(self, lead_s: float = 0.06) -> None:
        """Deliver up to the wall clock: each device's sound where it sent some, silence where none played."""
        due = int((time.time() - self.started - lead_s) * SR)
        n = (due - self.samples) // FRAME * FRAME
        if n <= 0:
            return
        eps = list(self.devices.values())
        self._emit(mix([e.take(n) for e in eps]) if eps else np.zeros(n, np.float32))

    def _run(self) -> None:
        hr = ole32.CoInitializeEx(None, 0x0)
        enum = ctypes.c_void_p()
        try:
            next_list = 0.0
            while not self._stop.is_set():
                now = time.time()
                if now >= next_list:
                    next_list = now + 2.0
                    try:
                        if not enum:
                            ole32.CoCreateInstance(ctypes.byref(GUID(CLSID_MMDeviceEnumerator)), None, CLSCTX_ALL,
                                                   ctypes.byref(GUID(IID_IMMDeviceEnumerator)), ctypes.byref(enum))
                            if not enum:
                                raise OSError("no audio device enumerator")
                        self._relist(enum)
                    except OSError as e:
                        self.error = str(e)
                        _release(enum)
                        enum = ctypes.c_void_p()
                for k, ep in list(self.devices.items()):
                    try:
                        ep.read()
                    except Exception as e:  # unplugged, disabled, an odd format: drop it, the next list reopens
                        ep.close()
                        self.devices.pop(k, None)
                        self.reopens += 1
                        self.error = None if self.devices else f"playback device lost: {e}"
                try:
                    self._fill_to_clock()
                except Exception as e:  # never let one bad block end the capture: Them would go silent
                    self.error = f"mix: {e}"
                time.sleep(self.poll_s)
        finally:
            for ep in self.devices.values():
                ep.close()
            self.devices = {}
            _release(enum)
            if hr in (0, 1):
                ole32.CoUninitialize()

    def _relist(self, enum) -> None:
        ids = active_render_ids(enum)
        for k in list(self.devices):
            if k not in ids:
                self.devices.pop(k).close()
                self.reopens += 1
        now = time.time()
        for k, dev in ids.items():
            try:
                if k in self.devices or self._bad.get(k, 0) > now:
                    continue
                try:
                    self.devices[k] = _Endpoint(dev, k)
                    self._bad.pop(k, None)
                except OSError as e:  # in exclusive use, or a device with no loopback: try again in 30 s
                    self._bad[k] = now + 30
                    if not self.devices:
                        self.error = f"playback device would not open: {e}"
            finally:
                _release(dev)
        self.device_id = "|".join(self.devices)
        if self.devices:
            self.error = None
        elif not ids:
            self.error = "no playback device"


def active_render_ids(enum) -> dict:
    """{device id: IMMDevice} for every active playback device. The caller releases the devices."""
    col = ctypes.c_void_p()
    _method(enum, _ENUM_EnumAudioEndpoints, ctypes.c_int, wt.DWORD, ctypes.POINTER(ctypes.c_void_p))(
        E_RENDER, DEVICE_STATE_ACTIVE, ctypes.byref(col))
    out = {}
    ok = False
    try:
        cnt = ctypes.c_uint32()
        _method(col, _COL_GetCount, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(cnt))
        for i in range(cnt.value):
            dev = ctypes.c_void_p()
            _method(col, _COL_Item, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))(i, ctypes.byref(dev))
            pid = ctypes.c_wchar_p()
            try:
                _method(dev, _DEV_GetId, ctypes.POINTER(ctypes.c_wchar_p))(ctypes.byref(pid))
                out[pid.value or str(i)] = dev
                ole32.CoTaskMemFree(pid)
            except OSError:
                _release(dev)
        ok = True
    finally:
        _release(col)
        if not ok:
            for d in out.values():
                _release(d)
    return out


if __name__ == "__main__":  # manual probe: record 5 s of what the PC plays, print the level
    import sys
    got = []
    lb = Loopback(got.append)
    lb.start()
    time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 5)
    lb.stop()
    a = np.concatenate(got) if got else np.zeros(0, np.float32)
    print(f"{len(a) / SR:.2f} s, peak {float(np.abs(a).max()) if len(a) else 0:.4f}, error {lb.error}, "
          f"{len(lb.device_id.split('|')) if lb.device_id else 0} device(s)")
