import csv
import math
import random
import sys
import wave
from array import array
from pathlib import Path

ROOT = Path(sys.argv[1])
RATE, ENDTIME = 48000, 52
TAU = 2 * math.pi
RNG = random.Random(359)
STEREO = array("f", [0.0]) * (2 * RATE * ENDTIME)
with (ROOT / "events.csv").open(newline="") as event_file:
    EVENTS = list(csv.DictReader(event_file))
GOALS = [int(event["frame"]) / 30 for event in EVENTS if event["kind"] == "goal"]
CARD = next((int(e["frame"]) / 30 for e in EVENTS if e["kind"] == "card"), None)


def envelope(t, duration, attack, release):
    return min(1.0, max(0.0, min(t / attack, (duration - t) / release)))


def add(start, duration, tone, side=0):
    first = round(start * RATE)
    left = 1 - max(0, side) * .68
    right = 1 + min(0, side) * .68
    for i in range(min(round(duration * RATE), len(STEREO) // 2 - first)):
        sample = tone(i / RATE)
        j = (i + first) * 2
        STEREO[j] += sample * left
        STEREO[j + 1] += sample * right


def score_music():
    notes = [43.65, 43.65, 51.91, 51.91, 38.89, 38.89, 46.25, 41.20]
    for beat in range(104):
        time = beat * .5
        if GOALS and GOALS[-1] - .92 < time < GOALS[-1]:
            continue
        cues = GOALS if CARD is None else [*GOALS, CARD]
        duck = .43 if any(-.16 < time - stamp < 1.75 for stamp in cues) else 1
        gain = duck * min(1, max(0, (51.65 - time) / 2.6))
        frequency = notes[(beat // 4) % len(notes)]
        add(time, .45, lambda t: .095 * gain * envelope(t,.45,.018,.12) * math.exp(-4*t)
            * (math.sin(TAU*frequency*t)+.26*math.sin(TAU*frequency*3*t)))
        if beat % 2 == 0:
            add(time, .22, lambda t: .14 * gain * envelope(t,.22,.004,.045) * math.exp(-17*t)
                * math.sin(TAU*(48*t+2.8*(1-math.exp(-35*t)))))
        else:
            add(time, .12, lambda t: .042 * gain * envelope(t,.12,.003,.043) * math.exp(-28*t)
                * (.37*math.sin(TAU*184*t)+.63*RNG.uniform(-1,1)), .14)
        add(time+.25,.042,lambda t: .025*gain*math.exp(-69*t)*RNG.uniform(-1,1),-.25)
    for measure in range(0,52,4):
        duration = 3.76
        if GOALS and measure < GOALS[-1] < measure + 3.76:
            duration = max(.25,GOALS[-1]-.74-measure)
        base = 4 * notes[(measure//2) % len(notes)]
        for ratio, pan in [(1,-.68),(1.5,.66),(2,.12)]:
            frequency = base*ratio
            add(measure,duration,lambda t: .022*envelope(t,duration,.5,.68)
                * math.sin(TAU*frequency*t+.14*math.sin(t*4.2)),pan)


def crowd_slice(raw, start, offset, duration, gain, attack, release):
    out = 2 * round(start * RATE)
    incoming = 2 * round(offset * RATE)
    count = min(round(duration * RATE), (len(STEREO)-out)//2, (len(raw)-incoming)//2)
    for i in range(count):
        t = i / RATE
        amp = gain / 32768 * envelope(t, duration, attack, release)
        STEREO[out] += raw[incoming] * amp
        STEREO[out+1] += raw[incoming+1] * amp
        out += 2
        incoming += 2


def impact(start, strength, kind, side=0):
    if kind == "wall":
        add(start,.145,lambda t: strength * envelope(t,.145,.0028,.05) * math.exp(-26*t)
            * (.83*math.sin(TAU*(141*t+.4*(1-math.exp(-42*t))))+.15*math.sin(TAU*782*t)),side)
    elif kind == "post":
        add(start,.25,lambda t: strength * envelope(t,.25,.002,.05) * math.exp(-18*t)
            * (.68*math.sin(TAU*921*t)+.32*math.sin(TAU*1837*t)),side)
    elif kind == "clash":
        add(start,.19,lambda t: strength * envelope(t,.19,.0025,.06) * math.exp(-17*t)
            * (.82*math.sin(TAU*(99*t+.75*(1-math.exp(-50*t))))+.18*RNG.uniform(-1,1)),side)
    else:
        add(start,.38,lambda t: strength * envelope(t,.38,.004,.11) * math.exp(-10*t)
            * (.88*math.sin(TAU*(51*t+1.8*(1-math.exp(-29*t))))+.12*RNG.uniform(-1,1)),side)


def whistle(time,duration,gain):
    def signal(t):
        phase = TAU*(3140*t+1.05*(1-math.exp(-46*t)))+.44*math.sin(TAU*69*t)
        attack = envelope(t,duration,.014,.072)
        return gain * attack * (.83+.17*math.sin(TAU*68*t)) * (math.sin(phase)+.22*math.sin(phase*1.88))
    add(time,duration,signal,.16)
    add(time+.064,duration,lambda t: .16*signal(t),-.41)


def game_sound():
    with wave.open(str(ROOT / "cheer.wav"), "rb") as crowd:
        raw = array("h", crowd.readframes(crowd.getnframes()))
    for time in range(0,52,3):
        crowd_slice(raw,time,10.25,3.85,.31,.72,.8)
    for event in EVENTS:
        kind = event["kind"]
        t = int(event["frame"]) / 30
        force = float(event["force"])
        pan = .67 * max(-1,min(1,float(event["x"])/393))
        if kind == "wall" and force>=83:
            impact(t,.027+.048*min(1,force/565),"wall",pan)
        if kind == "post":
            impact(t,.057+.085*min(1,force/510),"post",pan)
        if kind == "clash":
            impact(t,.077+.097*min(1,force/850),"clash",pan)
    for i, t in enumerate(GOALS):
        gap = GOALS[i+1]-t if i+1 < len(GOALS) else 6.0
        offset = [2.65,5.18,7.63,2.77][i%4]
        gain = [1.37,1.41,1.46,1.35][i%4]
        duration = min(3.65 if i+1==len(GOALS) else 2.15,max(.32,gap-.11))
        tail = min(.85,duration*.43)
        crowd_slice(raw,t,offset,duration,gain,.041,tail)
        impact(t,.37 if i+1==len(GOALS) else .32,"goal")
    if CARD is not None:
        whistle(CARD,.38,.42)
        whistle(CARD+.42,.16,.29)
    whistle(47.90,.15,.15)
    whistle(48.08,.29,.21)


def save():
    peak = max(abs(s) for s in STEREO)
    gain = min(1.28,.92/peak)
    output = array("h")
    for i, value in enumerate(STEREO):
        t = i/(2*RATE)
        fade = envelope(t,ENDTIME,.038,.44)
        output.append(round(math.tanh(value*gain*1.08)*32767*fade))
    with wave.open(str(ROOT / "soundtrack.wav"), "wb") as wav:
        wav.setparams((2,2,RATE,0,"NONE","not compressed"))
        wav.writeframes(output.tobytes())
    print("Goal cheers at " + ", ".join(f"{t:.3f}s" for t in GOALS))
    if CARD is not None:
        print(f"Card whistle at {CARD:.3f}s")


score_music()
game_sound()
save()
