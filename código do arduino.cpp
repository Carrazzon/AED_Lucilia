#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

Adafruit_PWMServoDriver pwm  = Adafruit_PWMServoDriver(0x40);
Adafruit_PWMServoDriver pwm2 = Adafruit_PWMServoDriver(0x41);

#define SERVOMIN     1800
#define SERVOMIDDLE  2050
#define SERVOMAX     2450
#define HEAD_SERVOMIN     240
#define HEAD_SERVOMIDDLE  321
#define HEAD_SERVOMAX     400

unsigned long lastBlinkTime  = 0;
unsigned long blinkCloseTime = 0;
bool eyesClosed = false;

unsigned long mouthOpenTime = 0;
bool mouthIsOpen = false;

/*


Todos os pontos de referência são similares aos de medicina, sempre na perspectiva do paciente
    OLHOS
Pálpebra Superior Esquerda 1
Pálpebra Inferior Esquerda 0
Pálpebra Superior Dieita 3
Pálpebra Inferior Direita 2
Olho Esquerdo X 5
Olho Direito X 4
Olho Esquerdo Y 6
Olho Direito Y 7
Mandíbula 8
Cabeça X PCA2 11

*/

void eyeclose() {
    pwm.setPWM(1, 0, SERVOMAX + 45-230);
    pwm.setPWM(3, 0, SERVOMIN - 265+130);
    pwm.setPWM(0, 0, SERVOMIDDLE - 315);
    pwm.setPWM(2, 0, SERVOMIDDLE + 300);
}

void eyeclose_mask(){
    pwm.setPWM(1, 0, SERVOMAX + 45-180);
    pwm.setPWM(3, 0, SERVOMIN - 265+130);
    pwm.setPWM(0, 0, SERVOMIDDLE - 335);
    pwm.setPWM(2, 0, SERVOMIDDLE + 300);
}

void eyeopen() {
    pwm.setPWM(1, 0, SERVOMIDDLE - 100 + 100);
    pwm.setPWM(3, 0, SERVOMIDDLE - 100);
    pwm.setPWM(0, 0, SERVOMIDDLE - 50);
    pwm.setPWM(2, 0, SERVOMIDDLE);
}

void eyereset() {
    pwm.setPWM(4, 0, SERVOMIDDLE + 230);
    pwm.setPWM(5, 0, SERVOMIDDLE - 100);
    pwm.setPWM(6, 0, SERVOMIDDLE - 900);
    pwm.setPWM(7, 0, SERVOMIDDLE + 800);
}

void eyeright(){
    pwm.setPWM(4, 0, SERVOMIDDLE + 120);
    pwm.setPWM(5, 0, SERVOMIDDLE - 240);
}

void eyeleft(){
    pwm.setPWM(4, 0, SERVOMIDDLE + 430);
    pwm.setPWM(5, 0, SERVOMIDDLE - 50);
}

void eyesurprise(){
    pwm.setPWM(1, 0, SERVOMIDDLE - 100 + 140);
    pwm.setPWM(3, 0, SERVOMIDDLE - 80);
    pwm.setPWM(0, 0, SERVOMIDDLE - 10);
    pwm.setPWM(2, 0, SERVOMIDDLE-40);
}

void eyeserious(){
    pwm.setPWM(1, 0, SERVOMAX + 45-150);
    pwm.setPWM(3, 0, SERVOMIN - 265+150);
    pwm.setPWM(0, 0, SERVOMIDDLE - 155+110);
    pwm.setPWM(2, 0, SERVOMIDDLE + 160-110);
}

void mouthopen() {
    pwm.setPWM(8, 0, SERVOMIDDLE + 1400);
    pwm.setPWM(8, 0, SERVOMIDDLE + 1200);
}

void mouthopen_nomask(){
    pwm.setPWM(8, 0, SERVOMIDDLE + 800);
}

void mouthclose() {
    pwm.setPWM(8, 0, SERVOMIDDLE + 130);
}

void headreset() {
    pwm2.setPWM(11, 0, HEAD_SERVOMIDDLE);
}

char inputBuffer[16];
int  bufIndex = 0;

void setup() {
    Serial.begin(9600);
    Wire.begin();
    Wire.setClock(400000);
    pwm.begin();
    pwm2.begin();
    pwm.setOscillatorFrequency(25000000);
    pwm2.setOscillatorFrequency(25000000);
    pwm.setPWMFreq(330);
    pwm2.setPWMFreq(50);
    pwm.setOutputMode(true);
    pwm2.setOutputMode(true);
    delay(200);
    headreset();
    eyeopen();
    mouthclose();
    eyereset();
    lastBlinkTime = millis();
}

void loop() {
    unsigned long now = millis();

    //piscar a cada 7 segundos
    if (!eyesClosed && (now - lastBlinkTime >= 7000)) {
        eyeclose_mask();
        eyesClosed    = true;
        blinkCloseTime = now;
    }
    if (eyesClosed && (now - blinkCloseTime >= 200)) {
        eyeopen();
        eyesClosed    = false;
        lastBlinkTime = now;
    }

    //fechar a cada 200 milissegundos (check de garantia)
    if (mouthIsOpen && (now - mouthOpenTime >= 200)) {
        mouthclose();
        mouthIsOpen = false;
    }

    //comandos que ele vai receber do código da IA local
    while (Serial.available() > 0) {
        char c = Serial.read();

        if (c == 'V') {
            mouthopen();
            mouthIsOpen  = true;
            mouthOpenTime = now;

        } else if (c == '\n') {
            inputBuffer[bufIndex] = '\0';
            bufIndex = 0;

            if (inputBuffer[0] == 'H') {
                int ticks = atoi(&inputBuffer[1]);
                if (ticks > 0) {
                    ticks = constrain(ticks, HEAD_SERVOMIN, HEAD_SERVOMAX);
                    pwm2.setPWM(11, 0, ticks);
                }
            }

        } else if (bufIndex < 15) {
            inputBuffer[bufIndex++] = c;
        }
    }
}
