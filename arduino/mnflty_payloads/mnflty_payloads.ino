#include <Servo.h>

const uint8_t START_BYTE = 0x7E;
const uint8_t MAX_LEN = 16;
const uint8_t TYPE_CMD = 1, TYPE_REPLY = 2, TYPE_PING = 3, TYPE_PONG = 4;
const uint8_t ST_OK = 0, ST_BAD_CRC = 1, ST_BAD_PAYLOAD = 2, ST_BAD_ACTION = 3, ST_BAD_LENGTH = 4;

const uint8_t GRIPPER_PINS[2] = {9, 10}; // servo signal pins
const uint8_t PUMP_PINS[2] = {5, 6};     // PWM pins
const uint8_t OPEN_ANGLE = 30;           // adjust to your gripper
const uint8_t CLOSE_ANGLE = 150;
const unsigned long WATCHDOG_MS = 2000;     // no frame for this long -> pumps off
const unsigned long FRAME_TIMEOUT_MS = 100; // abandon a half-received frame

Servo grippers[2];
uint8_t rx[MAX_LEN + 2]; // LEN, SEQ, TYPE, DATA..., CRC
uint8_t rxPos = 0, rxNeed = 0;
bool inFrame = false;
unsigned long lastByteMs = 0, lastFrameMs = 0;
bool pumpsRunning = false;

uint8_t crc8(const uint8_t *data, uint8_t n)
{
    uint8_t crc = 0;
    while (n--)
    {
        crc ^= *data++;
        for (uint8_t i = 0; i < 8; i++)
            crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    }
    return crc;
}

void sendFrame(uint8_t seq, uint8_t type, const uint8_t *data, uint8_t n)
{
    uint8_t buf[MAX_LEN + 3];
    buf[0] = START_BYTE;
    buf[1] = n + 2;
    buf[2] = seq;
    buf[3] = type;
    if (n)
        memcpy(buf + 4, data, n);
    buf[4 + n] = crc8(buf + 1, n + 3);
    Serial.write(buf, n + 5);
}

void sendReply(uint8_t seq, uint8_t status, uint8_t payload, uint8_t action)
{
    uint8_t data[3] = {status, payload, action};
    sendFrame(seq, TYPE_REPLY, data, 3);
}

void stopPumps()
{
    for (uint8_t i = 0; i < 2; i++)
        analogWrite(PUMP_PINS[i], 0);
    pumpsRunning = false;
}

uint8_t execute(uint8_t payload, uint8_t action, uint8_t arg)
{
    if (payload == 1 || payload == 2)
    { // grippers
        Servo &g = grippers[payload - 1];
        uint8_t pin = GRIPPER_PINS[payload - 1];
        if (action == 1 || action == 2)
        {
            if (!g.attached())
                g.attach(pin);
            g.write(action == 1 ? OPEN_ANGLE : CLOSE_ANGLE);
            return ST_OK;
        }
        if (action == 3)
        { // stop: release the servo
            g.detach();
            return ST_OK;
        }
        return ST_BAD_ACTION;
    }
    if (payload == 3 || payload == 4)
    { // pumps
        uint8_t pin = PUMP_PINS[payload - 3];
        if (action == 1)
        {
            analogWrite(pin, arg ? arg : 255);
            pumpsRunning = true;
            return ST_OK;
        }
        if (action == 2)
        {
            analogWrite(pin, 0);
            return ST_OK;
        }
        return ST_BAD_ACTION;
    }
    return ST_BAD_PAYLOAD;
}

void handleFrame()
{
    uint8_t len = rx[0];
    if (crc8(rx, len + 1) != rx[len + 1])
    {
        sendReply(0, ST_BAD_CRC, 0, 0);
        return;
    }
    uint8_t seq = rx[1], type = rx[2], n = len - 2;
    const uint8_t *d = rx + 3;
    lastFrameMs = millis();
    if (type == TYPE_PING)
    {
        sendFrame(seq, TYPE_PONG, NULL, 0);
    }
    else if (type == TYPE_CMD)
    {
        if (n != 3)
        {
            sendReply(seq, ST_BAD_LENGTH, 0, 0);
            return;
        }
        sendReply(seq, execute(d[0], d[1], d[2]), d[0], d[1]);
    }
}

void onByte(uint8_t b)
{
    if (!inFrame)
    {
        if (b == START_BYTE)
        {
            inFrame = true;
            rxPos = 0;
            rxNeed = 0;
        }
        return;
    }
    if (rxPos == 0)
    { // this byte is LEN
        if (b < 2 || b > MAX_LEN)
        {
            inFrame = (b == START_BYTE);
            return;
        }
        rxNeed = b + 2; // LEN + (SEQ,TYPE,DATA) + CRC
    }
    rx[rxPos++] = b;
    if (rxPos == rxNeed)
    {
        inFrame = false;
        handleFrame();
    }
}

void setup()
{
    Serial.begin(115200);
    for (uint8_t i = 0; i < 2; i++)
    {
        pinMode(PUMP_PINS[i], OUTPUT);
        analogWrite(PUMP_PINS[i], 0);
    }
    lastFrameMs = millis();
}

void loop()
{
    while (Serial.available())
    {
        lastByteMs = millis();
        onByte(Serial.read());
    }
    unsigned long now = millis();
    if (inFrame && now - lastByteMs > FRAME_TIMEOUT_MS)
        inFrame = false;
    // Failsafe: lose the operator and the pumps stop (grippers hold their position).
    if (pumpsRunning && now - lastFrameMs > WATCHDOG_MS)
        stopPumps();
}