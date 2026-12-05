from machine import Pin, ADC, I2C, PWM
from time import sleep_ms, ticks_ms, ticks_diff, time
from pico_i2c_lcd import I2cLcd

CODE = "1234"

unlocked = False
entered = ""
last_key_ms = 0
entry_timeout_ms = 10000
threshold_closed = 36000
threshold_open = 45000
drawer_open = False
last_opened_s = None
lock_angle = 0
open_angle = 90
min_us = 500
max_us = 2500
move_ms = 400

row_pins = [5, 4, 3, 2]
col_pins = [9, 8, 7, 6]
keys = [
    ["1", "2", "3", "A"],
    ["4", "5", "6", "B"],
    ["7", "8", "9", "C"],
    ["*", "0", "#", "D"],
]

rows = [Pin(p, Pin.OPEN_DRAIN, value=1) for p in row_pins]
cols = [Pin(p, Pin.IN, Pin.PULL_UP) for p in col_pins]
last_key = None

ldr = ADC(Pin(26))

i2c = I2C(0, sda=Pin(16), scl=Pin(17), freq=400000)
devices = i2c.scan()

lcd = I2cLcd(i2c, devices[0], 2, 16)
shown = ["", ""]   # what each LCD line currently shows

servo = PWM(Pin(15))
servo.freq(50)

buzzer = PWM(Pin(13))
buzzer.duty_u16(0)

def beep(ms, freq=2000):
    buzzer.freq(freq)
    buzzer.duty_u16(32768)
    sleep_ms(ms)
    buzzer.duty_u16(0)

def buzzer_sound(status):
    if status == "unlocked":
        beep(100, 1500)
        sleep_ms(60)
        beep(100, 2500)

    elif status == "locked":
        beep(400, 800)

    elif status == "wrong":
        beep(150, 400)
        sleep_ms(80)
        beep(150, 400)

def move_to(angle):
    angle = max(0, min(180, angle))
    pulse = min_us + (max_us - min_us) * angle / 180
    servo.duty_ns(int(pulse * 1000))
    sleep_ms(move_ms)

def servo_action(open_safe):
    global unlocked

    if open_safe:
        move_to(open_angle)
        unlocked = True
        update_lcd()
        buzzer_sound("unlocked")
        return "Door is unlocked"

    else:
        move_to(lock_angle)
        unlocked = False
        update_lcd()
        buzzer_sound("locked")
        return "Door is locked"

def scan_keypad():
    for r, row in enumerate(rows):
        row.value(0)

        for c, col in enumerate(cols):
            if col.value() == 0:   # a pressed key connects its column to the row
                row.value(1)
                return keys[r][c]

        row.value(1)
    return None

def get_key():
    global last_key

    key = scan_keypad()
    new_press = key is not None and key != last_key
    last_key = key

    if new_press:
        sleep_ms(20)
        if scan_keypad() == key:
            return key
    return None

def handle_key(key):
    global entered, last_key_ms

    last_key_ms = ticks_ms()

    # While unlocked, # locks the safe again
    if unlocked:
        if key == "#":
            print(servo_action(False))
            print("ENTER CODE TO UNLOCK")
        return

    # * clears the digits typed so far
    if key == "*":
        entered = ""
        return

    # Letter keys and # do nothing while locked
    if key not in "0123456789":
        return

    entered += key
    beep(30, 3000)   # short click so you know the press registered

    # Check the code as soon as 4 digits are in
    if len(entered) == len(CODE):
        correct = entered == CODE
        entered = ""

        if correct:
            print(servo_action(True))
            print("PRESS # TO LOCK")
        else:
            print("Wrong code")
            write_line(1, "Wrong code")
            buzzer_sound("wrong")
            sleep_ms(800)


# Turn a number of seconds into short text like "45s", "12m", "3h05m"
def time_since(seconds):
    if seconds < 60:
        return "{}s ago".format(seconds)

    minutes = seconds // 60
    if minutes < 60:
        return "{}m ago".format(minutes)

    hours = minutes // 60
    if hours < 24:
        return "{}h{:02d}m ago".format(hours, minutes % 60)

    days = hours // 24
    return "{}d{:02d}h ago".format(days, hours % 24)


# Write one LCD line, but only if it changed (avoids flicker)
def write_line(row, text):
    text = "{:<16}".format(text)[:16]

    if shown[row] != text:
        lcd.move_to(0, row)
        lcd.putstr(text)
        shown[row] = text


# Update the LCD with the lock status, drawer status and time since opened
def update_lcd():
    lock_text = "UNLOCKED" if unlocked else "LOCKED"
    drawer_text = "OPEN" if drawer_open else "CLOSED"

    # Top line, e.g. "UNLOCKED  CLOSED" (exactly 16 characters)
    write_line(0, "{:<10}{:>6}".format(lock_text, drawer_text))

    # Bottom line: stars while typing, otherwise time since last opened
    if entered:
        write_line(1, "Code: " + "*" * len(entered))
    elif last_opened_s is None:
        write_line(1, "Last: Never")
    else:
        write_line(1, "Last: " + time_since(time() - last_opened_s))


# Read the photoresistor to check if the drawer was opened
def light_val():
    global drawer_open, last_opened_s

    light_value = ldr.read_u16()

    if not drawer_open and light_value >= threshold_open:
        drawer_open = True
        last_opened_s = time()   # save when the drawer opened
        print("Drawer opened")

    elif drawer_open and light_value <= threshold_closed:
        drawer_open = False
        print("Drawer closed")


# Start with the safe locked
lcd.clear()
move_to(lock_angle)
update_lcd()

while True:
    # Keep checking if the drawer has been opened
    light_val()
    key = get_key()
    if key:
        handle_key(key)
    update_lcd()
    sleep_ms(20)