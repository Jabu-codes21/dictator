"""What the PC plays (the other people on a call), recorded through WASAPI loopback with plain ctypes (no new package).

The sounddevice/PortAudio build Dictator ships lists no loopback devices, so this opens the default playback device
(speakers or headset) in shared loopback mode itself: IMMDeviceEnumerator -> IAudioClient (LOOPBACK) ->
IAudioCaptureClient. Read-only: nothing here plays, mutes or changes any device.

    cap = Loopback(on_block)       # on_block(np.ndarray float32 16 kHz mono), called from the capture thread
    cap.start(); ...; cap.stop()

WASAPI sends no packets while nothing is playing, so the gaps are filled with silence from the wall clock: the
stream keeps the same timeline as the microphone. If the default playback device changes (a headset plugged in),
the stream reopens on the new one.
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
E_RENDER, E_CONSOLE = 0, 0
SHARED, LOOPBACK = 0, 0x00020000
BUFFER_SILENT = 0x2
CLSCTX_ALL = 0x17

# vtable slots (IUnknown takes 0-2)
_ENUM_GetDefaultAudioEndpoint = 4
_DEV_Activate, _DEV_GetId = 3, 5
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


class Loopback:
    def __init__(self, on_block, poll_s: float = 0.01):
        self.on_block = on_block
        self.poll_s = poll_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.error: str | None = None
        self.device_id = ""
        self.samples = 0       # 16 kHz samples delivered so far (audio + filled silence)
        self.started = 0.0
        self.reopens = 0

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
        if len(x):
            self.samples += len(x)
            self.on_block(x)

    def _fill_to_clock(self, lead_s: float = 0.06) -> None:
        """No packets while nothing plays: deliver silence so this stream keeps the wall-clock timeline."""
        due = int((time.time() - self.started - lead_s) * SR)
        if due > self.samples:
            self._emit(np.zeros(due - self.samples, np.float32))

    def _run(self) -> None:
        hr = ole32.CoInitializeEx(None, 0x0)
        try:
            while not self._stop.is_set():
                try:
                    self._session()
                except OSError as e:
                    self.error = str(e)
                    self._fill_to_clock(0.0)
                    if self._stop.wait(1.0):
                        break
                    self.reopens += 1
        finally:
            if hr in (0, 1):
                ole32.CoUninitialize()

    def _default_id(self, enum) -> str:
        dev = ctypes.c_void_p()
        _method(enum, _ENUM_GetDefaultAudioEndpoint, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
            E_RENDER, E_CONSOLE, ctypes.byref(dev))
        try:
            pid = ctypes.c_wchar_p()
            _method(dev, _DEV_GetId, ctypes.POINTER(ctypes.c_wchar_p))(ctypes.byref(pid))
            s = pid.value or ""
            ole32.CoTaskMemFree(pid)
            return s
        finally:
            _release(dev)

    def _session(self) -> None:
        """One open device, until stop or until the default playback device changes."""
        enum, dev, client, cap = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        fmt_p = ctypes.c_void_p()
        try:
            ole32.CoCreateInstance(ctypes.byref(GUID(CLSID_MMDeviceEnumerator)), None, CLSCTX_ALL,
                                   ctypes.byref(GUID(IID_IMMDeviceEnumerator)), ctypes.byref(enum))
            if not enum:
                raise OSError("no audio device enumerator")
            _method(enum, _ENUM_GetDefaultAudioEndpoint, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
                E_RENDER, E_CONSOLE, ctypes.byref(dev))
            pid = ctypes.c_wchar_p()
            _method(dev, _DEV_GetId, ctypes.POINTER(ctypes.c_wchar_p))(ctypes.byref(pid))
            self.device_id = pid.value or ""
            ole32.CoTaskMemFree(pid)
            _method(dev, _DEV_Activate, ctypes.POINTER(GUID), wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(GUID(IID_IAudioClient)), CLSCTX_ALL, None, ctypes.byref(client))
            _method(client, _AC_GetMixFormat, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(fmt_p))
            wf = ctypes.cast(fmt_p, ctypes.POINTER(WAVEFORMATEX)).contents
            ch, rate, bits, align = wf.nChannels, wf.nSamplesPerSec, wf.wBitsPerSample, wf.nBlockAlign
            is_float = wf.wFormatTag == 3
            if wf.wFormatTag == 0xFFFE:
                ext = ctypes.cast(fmt_p, ctypes.POINTER(WAVEFORMATEXTENSIBLE)).contents
                is_float = ext.SubFormat == GUID(SUBTYPE_FLOAT)
            _method(client, _AC_Initialize, ctypes.c_int, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong,
                    ctypes.c_void_p, ctypes.c_void_p)(SHARED, LOOPBACK, 2_000_000, 0, fmt_p, None)  # 200 ms buffer
            _method(client, _AC_GetService, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(GUID(IID_IAudioCaptureClient)), ctypes.byref(cap))
            rs = Resampler(rate)
            _method(client, _AC_Start)()
            self.error = None
            next_check = time.time() + 2.0
            get_size = _method(cap, _CC_GetNextPacketSize, ctypes.POINTER(ctypes.c_uint32))
            get_buf = _method(cap, _CC_GetBuffer, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
                              ctypes.POINTER(wt.DWORD), ctypes.c_void_p, ctypes.c_void_p)
            rel_buf = _method(cap, _CC_ReleaseBuffer, ctypes.c_uint32)
            while not self._stop.is_set():
                n = ctypes.c_uint32()
                get_size(ctypes.byref(n))
                got = False
                while n.value:
                    data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), wt.DWORD()
                    get_buf(ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)
                    f = frames.value
                    if flags.value & BUFFER_SILENT or not data.value:
                        mono = np.zeros(f, np.float32)
                    else:
                        raw = ctypes.string_at(data.value, f * align)
                        if is_float and bits == 32:
                            x = np.frombuffer(raw, "<f4")
                        elif bits == 16:
                            x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
                        elif bits == 32:
                            x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
                        else:  # 24-bit packed
                            b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
                            x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) |
                                  (b[:, 2].astype(np.int8).astype(np.int32) << 16)) / 8388608.0).astype(np.float32)
                        mono = x.reshape(-1, ch).mean(axis=1) if ch > 1 else x
                    rel_buf(f)
                    self._emit(rs.feed(mono))
                    got = True
                    get_size(ctypes.byref(n))
                if not got:
                    self._fill_to_clock()
                now = time.time()
                if now >= next_check:
                    next_check = now + 2.0
                    if self._default_id(enum) != self.device_id:
                        self.reopens += 1
                        break  # the default playback device changed: reopen on the new one
                time.sleep(self.poll_s)
            try:
                _method(client, _AC_Stop)()
            except OSError:
                pass
        finally:
            if fmt_p:
                ole32.CoTaskMemFree(fmt_p)
            for o in (cap, client, dev, enum):
                _release(o)


if __name__ == "__main__":  # manual probe: record 5 s of what the PC plays, print the level
    import sys
    got = []
    lb = Loopback(got.append)
    lb.start()
    time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 5)
    lb.stop()
    a = np.concatenate(got) if got else np.zeros(0, np.float32)
    print(f"{len(a) / SR:.2f} s, peak {float(np.abs(a).max()) if len(a) else 0:.4f}, error {lb.error}, "
          f"device {lb.device_id[-12:]}")
