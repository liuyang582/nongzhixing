"""Read ESP32-S3 sensors and emit one JSON frame per sample over USB serial."""

import json
import time
from machine import ADC, Pin, SoftI2C

# SHT31: SDA to GPIO5, SCL to GPIO6, VCC to 3V3 and GND to GND.
AIR_SDA_GPIO = 5
AIR_SCL_GPIO = 6
AIR_I2C_ADDRESS = 0x44
SOIL_ADC_GPIO = 4
SOIL_USE_INTERNAL_PULLUP = True  # Bare probe between GPIO and GND
SOIL_RELAY_GPIO = None  # Optional isolated relay dry contact, COM to GND and NO to GPIO
SOIL_DRY = None  # Median read_u16 reading in the chosen dry reference soil
SOIL_WET = None  # Median read_u16 reading in the chosen wet reference soil
SAMPLE_MS = 200


def sht31_crc(data):
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0x31 if crc & 0x80 else 0)) & 0xFF
    return crc


class SHT31:
    def __init__(self, i2c):
        self.i2c = i2c
        self.single_shot_ready = False

    def read(self):
        try:
            if not self.single_shot_ready:
                # The sensor can still be running in periodic mode after a board reset.
                self.i2c.writeto(AIR_I2C_ADDRESS, b"\x30\x93")
                time.sleep_ms(1)
                self.single_shot_ready = True
            self.i2c.writeto(AIR_I2C_ADDRESS, b"\x24\x00")
            time.sleep_ms(20)
            return decode_air(self.i2c.readfrom(AIR_I2C_ADDRESS, 6))
        except OSError:
            self.single_shot_ready = False
            raise


def decode_air(data):
    if sht31_crc(data[:2]) != data[2] or sht31_crc(data[3:5]) != data[5]:
        raise ValueError("SHT31 checksum mismatch")
    temperature_raw = (data[0] << 8) | data[1]
    humidity_raw = (data[3] << 8) | data[4]
    return round(-45 + 175 * temperature_raw / 65535, 2), round(100 * humidity_raw / 65535, 2)


def soil_percent(raw, dry, wet):
    if dry is None or wet is None:
        return None
    if not (0 <= dry <= 65535 and 0 <= wet <= 65535) or dry == wet:
        raise ValueError("SOIL_DRY and SOIL_WET must be distinct readings in 0..65535")
    percent = 100 * (raw - dry) / (wet - dry)
    return round(min(100.0, max(0.0, percent)), 1)


def soil_reading(adc, pullup_pin=None):
    if pullup_pin is not None:
        pullup_pin.init(Pin.IN, Pin.PULL_UP)
    try:
        time.sleep_ms(12)
        raw_samples = []
        voltage_samples = []
        read_uv = getattr(adc, "read_uv", None)
        for _ in range(9):
            raw_samples.append(adc.read_u16())
            if read_uv is not None:
                try:
                    voltage_samples.append(read_uv())
                except (OSError, ValueError, NotImplementedError):
                    voltage_samples.clear()
                    read_uv = None
            time.sleep_ms(1)
        raw_samples.sort()
        voltage_samples.sort()
        voltage = voltage_samples[4] / 1_000_000 if voltage_samples else None
        return raw_samples[4], voltage
    finally:
        if pullup_pin is not None:
            pullup_pin.init(Pin.IN, None)


def sample(air, soil_adc, soil_relay, soil_pullup_pin=None):
    reading = {
        "temperature": None,
        "humidity": None,
        "soil_raw": None,
        "soil_voltage": None,
        "soil": None,
        "soil_relay_closed": None,
    }
    if air is not None:
        try:
            temperature, humidity = air.read()
            if not (-50 <= temperature <= 70 and 0 <= humidity <= 100):
                raise ValueError("reading outside the project's range")
            reading["temperature"] = temperature
            reading["humidity"] = humidity
        except (OSError, ValueError) as error:
            print("Air sensor:", error)
    if soil_adc is not None:
        try:
            reading["soil_raw"], reading["soil_voltage"] = soil_reading(soil_adc, soil_pullup_pin)
            reading["soil"] = soil_percent(reading["soil_raw"], SOIL_DRY, SOIL_WET)
        except (OSError, ValueError) as error:
            print("Soil analog sensor:", error)
    if soil_relay is not None:
        reading["soil_relay_closed"] = soil_relay.value() == 0
    return reading


def main(samples=None):
    pins = [
        gpio for gpio in (AIR_SDA_GPIO, AIR_SCL_GPIO, SOIL_ADC_GPIO, SOIL_RELAY_GPIO)
        if gpio is not None
    ]
    if len(set(pins)) != len(pins):
        raise ValueError("Each sensor signal must use a separate GPIO")
    if (AIR_SDA_GPIO is None) != (AIR_SCL_GPIO is None):
        raise ValueError("Configure both SHT31 I2C pins or disable both")
    air = None
    if AIR_SDA_GPIO is not None:
        i2c = SoftI2C(sda=Pin(AIR_SDA_GPIO), scl=Pin(AIR_SCL_GPIO), freq=100_000)
        air = SHT31(i2c)
    soil_adc = None
    soil_pullup_pin = None
    if SOIL_ADC_GPIO is not None:
        if not 1 <= SOIL_ADC_GPIO <= 10:
            raise ValueError("Use an ESP32-S3 ADC1 pin (GPIO1 through GPIO10)")
        soil_pin = Pin(SOIL_ADC_GPIO, Pin.IN, None)
        soil_adc = ADC(soil_pin, atten=ADC.ATTN_11DB)
        if SOIL_USE_INTERNAL_PULLUP:
            soil_pullup_pin = soil_pin
    soil_relay = None if SOIL_RELAY_GPIO is None else Pin(SOIL_RELAY_GPIO, Pin.IN, Pin.PULL_UP)
    while samples is None or samples > 0:
        started = time.ticks_ms()
        reading = sample(air, soil_adc, soil_relay, soil_pullup_pin)
        print("NX_SENSORS", json.dumps(reading))
        if samples is not None:
            samples -= 1
            if samples == 0:
                break
        elapsed = time.ticks_diff(time.ticks_ms(), started)
        time.sleep_ms(max(0, SAMPLE_MS - elapsed))


if __name__ == "__main__":
    main()
