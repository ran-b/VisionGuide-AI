import os
import time
from PIL import Image
from luma.core.interface.serial import spi
from luma.lcd.device import st7789

serial = spi(port=0, device=0, gpio_DC=22, gpio_RST=27, bus_speed_hz=40000000) #yconnecti spi bus 0 chip select 0  data pin gpio 22 reset pin gpion27  40Mhz full color frames
disp = st7789(serial, width=240, height=240, rotate=0, gpio_LIGHT=18, active_low=False)

FRAME_PATH="/dev/shm/lcd_frame.rgb"
FRAME_BYTES=240*240*3
last_mtime=0.0
while True:
    try:
        st=os.stat(FRAME_PATH) #ychecki size wtimestamp
        if st.st_mtime!=last_mtime and st.st_size==FRAME_BYTES:
            last_mtime = st.st_mtime
            with open(FRAME_PATH, "rb") as f:
                raw=f.read()
            img=Image.frombytes("RGB", (240, 240), raw)
            disp.display(img)
    except Exception:
        pass
    time.sleep(0.015)
