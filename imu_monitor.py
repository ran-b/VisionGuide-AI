import math
import threading
import time
from typing import Callable, Optional
try:
    import smbus2
except ImportError:
    smbus2=None
class MPUMonitor:
   def __init__(
        #self bch ysavi fl object own memory
        self,
        on_fall_callback:Optional[Callable[[], None]] = None,
        on_stair_scan_callback: Optional[Callable[[bool], None]] = None,
        bus_num: int = 1,
        address: int = 0x68,
    ) -> None:
        self.on_fall_callback = on_fall_callback
        self.on_stair_scan_callback = on_stair_scan_callback
        self.bus_num = bus_num
        self.address = address
        self.is_stair_scan_mode = False
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._bus = None
        self._last_impact_time = 0.0
self._last_impact_time = 0.0 
        self._last_fall_alert = 0.0 
        self._last_stair_alert = 0.0
    def start(self) -> bool:
        if smbus2 is None:
            return False
        try:
            self._bus = smbus2.SMBus(self.bus_num)
            self._bus.write_byte_data(self.address, 0x6B, 0)
        except Exception:
            self._bus = None
            return False
        self._stop_event.clear()
target=self._loop — Tells the worker which function to run (_loop). Notice there are no () after _loop because we are handing the function over to the thread to run later, not running it right this second.
     self._thread = threading.Thread(target=self._loop, name="MPUMonitorThread", daemon=True)
        self._thread.start()
        return True
    def stop(self) -> None:
      self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
        self._thread.join(timeout=1.0)

       
try: self._bus.close() —  yreleasi the I2C bus so other programs can use it.
        if self._bus is not None:  
            try:
                self._bus.close()
            except Exception:
                pass
               def _read_word(self, reg: int) -> int:
        high = self._bus.read_byte_data(self.address, reg)
        low = self._bus.read_byte_data(self.address, reg + 1)
        val = (high << 8) + low
        return val - 65536 if val >= 0x8000 else val
    def _loop(self) -> None:
        stair_enter_count = 0
        stair_exit_count = 0
          while not self._stop_event.is_set():
            try:
                ax = self._read_word(0x3B) / 16384.0 
                ay = self._read_word(0x3D) / 16384.0 
                az = self._read_word(0x3F) / 16384.0 #up down
            except Exception:
                time.sleep(0.25) 
                continue
            now = time.monotonic() 
            total_g = math.sqrt(ax * ax + ay * ay + az * az) 
            if total_g > 2.4:
                self._last_impact_time = now

           if 0.35 <= (now - self._last_impact_time) <= 1.6 and 0.75 <= total_g <= 1.25: 
               if abs(az) > 0.72 and (now - self._last_fall_alert) >= 8.0:
                    self._last_fall_alert = now 
                    self._last_impact_time = 0.0 
                    if self.on_fall_callback is not None:
                        self.on_fall_callback() 
            tilted_down = (0.45 <= abs(ax) <= 0.88) and (0.35 <= abs(az) <= 0.85) and (0.85 <= total_g <= 1.20)
            if tilted_down: 
                stair_enter_count += 1
                stair_exit_count = 0
            else:
                stair_exit_count += 1
                stair_enter_count = 0

            if not self.is_stair_scan_mode and stair_enter_count >= 5: 
                self.is_stair_scan_mode = True
                if (now - self._last_stair_alert) >= 5.0:
                    self._last_stair_alert = now
                    if self.on_stair_scan_callback is not None:
                        self.on_stair_scan_callback(True)
            elif self.is_stair_scan_mode and stair_exit_count >= 6:
                self.is_stair_scan_mode = False
                if self.on_stair_scan_callback is not None:
                    self.on_stair_scan_callback(False)

            time.sleep(0.12)
