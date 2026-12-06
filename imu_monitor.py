import math
#bch scamera tfreazich fl background w9t sensor ykhdm
import threading
import time
from typing import Callable, Optional
#the library littwasl m3a MPU-6050 over I2C wires ken 3l laptop brka it won't crash—it just sets smbus2 = None
try:
    import smbus2
except ImportError:
    smbus2=None
class MPUMonitor:
    #___init___ initialize setup awl mysir new mpumonitor it runs auto The Raspberry Pi uses I2C bus 1 lihouma pins GPIO 2 w 3 wl 0x68 is the hardware ID address t3 MPU-6050 chip
    def __init__(
        #self bch ysavi fl object own memory
        self,
    #1. Optional: You can leave it empty (None), OR...
#2. Callable: You can put a function in here.
#3. []: That function must take zero inputs.
#4. None: That function shouldn't give back any answer.
        on_fall_callback:Optional[Callable[[], None]] = None,
        on_stair_scan_callback: Optional[Callable[[bool], None]] = None,
        bus_num: int = 1,
        address: int = 0x68,
    ) -> None:
        #ysavi functions bch ki tih yringi the buzzer nd y9ol lklem
        self.on_fall_callback = on_fall_callback
        self.on_stair_scan_callback = on_stair_scan_callback
        self.bus_num = bus_num
        self.address = address
        #mahouch y8zr li stair thats why par defaut ybda false
        self.is_stair_scan_mode = False
        #kill switch Ww9t lthb tsakr sensor external code triggers this event donc  background loop sees it and shuts down safely.
        self._stop_event = threading.Event()
        #Stores a reference to the background worker thread once started so the class can check if it's running or wait for it to finish closing.
        self._thread: Optional[threading.Thread] = None
        self._bus = None
        self._last_impact_time = 0.0
self._last_impact_time = 0.0 #0.0 most recent harka ye5dm ken sudden impact b3d stillness/orientation
        self._last_fall_alert = 0.0 #e5r fall alert y3ml cooldown bch myspamich alerts for a single fall
        self._last_stair_alert = 0.0 #kifkif yspamich lihoi tal3 drouj wela habt alerts
    def start(self) -> bool:
        if smbus2 is None:
            return False
        try:
            #ken mch pc al raspberry pi yfay9 sensor  li\\
           #yhel a live communication channel to the Raspberry Pi's I2C bus and wysavi that active connection fl self._bus
            self._bus = smbus2.SMBus(self.bus_num)
            #Over the wire (self._bus), go to the sensor at address self.address, open its power-switch mailbox (0x6B), and write 0 into it to wake it up.
            self._bus.write_byte_data(self.address, 0x6B, 0)
        except Exception:
            self._bus = None
            return False
        self._stop_event.clear()
        #reates a background worker (a thread) so your sensor can check for falls continuously in the background while the rest of your program keeps running smoothly.

target=self._loop — Tells the worker which function to run (_loop). Notice there are no () after _loop because we are handing the function over to the thread to run later, not running it right this second.

#name="MPUMonitorThread" — Gives this background worker a name tag so it's easy to recognize if you ever print logs or debug errors.

#daemon=True — Marks this worker as a helper thread. When you close your main program, Python will automatically shut this worker down too instead of letting it get stuck running forever in the background.
        self._thread = threading.Thread(target=self._loop, name="MPUMonitorThread", daemon=True)
#The line above only created the worker; this line actually presses "GO" and starts running self._loop in the background.
        self._thread.start()
        return True
    def stop(self) -> None:
        #yrodha set bch twali true
        self._stop_event.set()
        #Checks two things: Was a background worker ever created (is not None), AND is it still actively running right now (is_alive())?
        if self._thread is not None and self._thread.is_alive():
        #.join() means: "Pause here and wait for the background worker to finish closing before moving to the next line." (If we closed the hardware wire while the worker was still reading it, the worker would crash!)
#timeout=1.0 — A safety limit: wait at most 1.0 second. If the worker is stuck for some reason, stop waiting after 1 second so your main app doesn't freeze forever.
            self._thread.join(timeout=1.0)

       
try: self._bus.close() —  yreleasi the I2C bus so other programs can use it.
        if self._bus is not None:  #ychof if the hardware wire connection was actually opened 
            try:
                self._bus.close()
            except Exception:
                pass
            #khtr sensor mailbox fihtiny 8-bit numbers (0 to 255) donc a single measurement is split across two mailboxes side by side wychd chatriin ylasa9hhm into one 16-bit number, and handles negative values.
    def _read_word(self, reg: int) -> int:
        high = self._bus.read_byte_data(self.address, reg)
        low = self._bus.read_byte_data(self.address, reg + 1)
        val = (high << 8) + low
        return val - 65536 if val >= 0x8000 else val
    def _loop(self) -> None:
        stair_enter_count = 0
        stair_exit_count = 0
        #y93d y3wd lin twalid sstop()
        while not self._stop_event.is_set():
            try:
                ax = self._read_word(0x3B) / 16384.0 #mailbox address ykhzn 9odem lwra
                ay = self._read_word(0x3D) / 16384.0 #imin isar
                az = self._read_word(0x3F) / 16384.0 #up down
            except Exception:
                time.sleep(0.25) #ken glitcha fi haja ystana 0.25s wykml next reading
                continue
            now = time.monotonic() #9deh t3ada w9t mn e5r reading
            total_g = math.sqrt(ax * ax + ay * ay + az * az) #yhsb acceleration strength 3D pythagore theorem
            # 1. Fall detection: sudden > 2.4g shock followed by horizontal/still posture within 1.6s
            if total_g > 2.4: #kenk we9f tot g ybda 1.0 ken toht ytal3 force fo9 2.4
                self._last_impact_time = now

            #ken t3ada a9al haja 0.35s ala tiha wken force rj3t normal= raw m3neha m3dch ythark
            if 0.35 <= (now - self._last_impact_time) <= 1.6 and 0.75 <= total_g <= 1.25: 
                #ki tbda we9f az ybda t9rib 0 donc kitbda tayh ybda fo9 0.72 and ychof 9deh t3ada cooldown bch yspamich
                if abs(az) > 0.72 and (now - self._last_fall_alert) >= 8.0:
                    self._last_fall_alert = now #ybda el 8s cooldown timer
                    self._last_impact_time = 0.0 #yfskh impact stopwatch bch y3wdch ytriggri
                    if self.on_fall_callback is not None:
                        self.on_fall_callback() #yruni fonction li tb3th sout wl buzzer

            #ken sensor m3wj bin 35 deg w 75deg  and mch m3wj l9odem/lteli and force mahouch ynagez wela tayh wela yor3ch
            tilted_down = (0.45 <= abs(ax) <= 0.88) and (0.35 <= abs(az) <= 0.85) and (0.85 <= total_g <= 1.20)
            if tilted_down: #while yemchi tilted_down ynjm ykoun True for 1 reading and then False donc these counters ensure the tilt is intentional
                stair_enter_count += 1
                stair_exit_count = 0
            else:
                stair_exit_count += 1
                stair_enter_count = 0

            if not self.is_stair_scan_mode and stair_enter_count >= 5: #ken stair mode off whoi mhabt raso f5reading  
                self.is_stair_scan_mode = True
                if (now - self._last_stair_alert) >= 5.0:
                    self._last_stair_alert = now
                    if self.on_stair_scan_callback is not None:
                        self.on_stair_scan_callback(True)
            elif self.is_stair_scan_mode and stair_exit_count >= 6:#user haz raso wl stair mode on f 6 readings 
                self.is_stair_scan_mode = False
                if self.on_stair_scan_callback is not None:
                    self.on_stair_scan_callback(False)

            time.sleep(0.12)
