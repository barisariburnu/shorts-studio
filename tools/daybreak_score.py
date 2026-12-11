"""Rebuild the optional original piano score. Requires NumPy + SciPy only to regenerate."""
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io.wavfile import write

RATE = 48000
SIZE = RATE * 40
TAU = np.pi * 2.0


def timebase(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def hz(midi):
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def filt(x, cutoff, family='lowpass'):
    return signal.sosfilt(signal.butter(2, cutoff, family, fs=RATE, output='sos'), x, axis=0)


class Daybreak:
    """Render a soft hammer attack, a detuned pair of strings and a fading room response."""

    def __init__(self):
        self.rng = np.random.default_rng(16816)
        self.mains = np.zeros((SIZE, 2))
        self.send = np.zeros((SIZE, 2))

    def place(self, onset, data, pan, level, wet):
        start = max(0, round(onset * RATE))
        limit = min(SIZE - start, len(data))
        angle = (pan + 1) * np.pi / 4
        value = data[:limit, None] * level * np.array([[np.cos(angle), np.sin(angle)]])
        self.mains[start:start + limit] += value
        self.send[start:start + limit] += value * wet

    def piano(self, midi, onset, level, length, pan):
        t = timebase(length + 2.2)
        freq = hz(midi)
        attack = .005 + self.rng.uniform(0, .004)
        # The bridge admittance differs at each harmonic. Stiffness sharpens upper partials.
        stiffness = .00014 * (1 + abs(midi - 58) * .031)
        power = (.91, .49, .24, .109, .047, .030, .011, .009, .003)
        tone = np.zeros_like(t)
        for i, gain in enumerate(power, 1):
            if i * freq > 4200:
                break
            cycles = freq * i * np.sqrt(1 + stiffness * (i**2 - 1))
            phase = self.rng.uniform(0, .19) + TAU * cycles * (t + .00015 * (1 - np.exp(-23*t)))
            pair = (.61 * np.sin(phase) + .39 * np.sin(phase * 1.00083 + .06))
            damping = (.49 + .207 * i) * (.86 + freq/1070)
            sustain = (.68 * np.exp(-t * damping) + .32 * np.exp(-t * damping * .31))
            tone += gain * pair * sustain * np.exp(-t * max(i-2, 0) * .54)
        hammer = filt(self.rng.normal(size=len(t)), [94, 1900], 'bandpass')
        tone += .15 * hammer * np.exp(-t * 29)
        tone *= (1 - np.exp(-t/attack))**1.75 * np.exp(-np.maximum(0, t-length)*3.41)
        self.place(onset, tone, pan, level, .42)

    def wash(self, midi, onset, length, level, pan):
        t = timebase(length + 2.45)
        env = np.minimum(1, t / 1.72)
        env *= np.minimum(1, (t[-1]-t)/2.45)
        env = np.sin(env*np.pi/2.0)**2
        y = np.zeros_like(t)
        for offset in (-.0028, 0, .0023):
            phase = self.rng.uniform(0, TAU)
            drift = np.sin(.71*t + phase)*.19 + np.sin(3.1*t + phase)*.083
            cycle = TAU*hz(midi)*(1+offset)*t + drift + phase
            y += .54 * (np.sin(cycle) + .144*np.sin(2*cycle+.1) + .032*np.sin(3*cycle))
        self.place(onset, y * env, pan, level, .61)

    def melody(self):
        # A small, rising 5–1–2 gesture returns over the final open voicing.
        bars = [
            (0.02, 43, [50, 59, 62], [(0.07,69), (1.19,74), (2.84,76)]),
            (3.66, 42, [50, 57, 62], [(0.12,78), (1.97,76), (2.98,69)]),
            (7.15, 40, [47, 55, 62], [(0.24,71), (1.17,74)]),
            (10.7, 45, [52, 57, 62], [(0.08,69), (1.88,73), (2.8,76)]),
            (14.25, 38, [45, 54, 64], [(0.08,74), (2.33,69)]),
            (17.93, 47, [54, 57, 62], [(0.15,66), (1.00,69), (2.53,74)]),
            (21.68, 43, [50, 59, 66], [(0.08,76), (1.13,74), (2.76,71)]),
            (25.38, 42, [50, 57, 62], [(0.25,69), (1.23,74), (2.35,76)]),
            (28.90, 40, [47, 55, 62], [(0.15,78), (1.02,76), (2.81,74)]),
            (32.53, 45, [52, 59, 62], [(0.12,69), (1.78,73), (2.57,76)]),
            (36.03, 38, [45, 54, 64], [(0.22,74), (1.40,69), (2.28,62)]),
        ]
        for k, (start, bass, voicing, melody) in enumerate(bars):
            lift = [1, .82, .77, .79, .93, .77, .87, .9, 1, .86, .93][k]
            self.piano(bass, start, .126*lift, 3.38, -.14)
            for j, note in enumerate(voicing):
                offset = [.13, .43, .86][j] if k%3 else [.05, .18, .27][j]
                self.piano(note, start+offset, [.071, .054, .064][j]*lift, 3.26-offset,
                           self.rng.uniform(-.38, .37))
            chord = [bass+12, *voicing]
            for j, note in enumerate(chord):
                self.wash(note, max(0, start - .88), 3.56,
                          [.048, .032, .041, .026][j]*lift, [-.25, .71, -.68, .39][j])
            for j, (delay, note) in enumerate(melody):
                self.piano(note, start+delay, [.099, .073, .066][j]*lift, 2.04, .178)
            if k in (0, 4, 7, 10):
                self.piano(81, start+.27, .018, 2.64, -.54)

    def room(self):
        t = timebase(4.65)
        for ch in (0, 1):
            noise = self.rng.standard_normal(len(t))
            ir = filt(noise, [130, 3000], 'bandpass') * np.exp(-1.68*t)
            ir *= (1-np.exp(-np.maximum(0,t-.023)*19))
            ir /= np.sqrt(np.sum(ir**2))
            room = self.send[:, ch]*.78 + self.send[:, 1-ch]*.22
            self.mains[:, ch] += signal.fftconvolve(room, ir)[:SIZE]
            # A quiet, non-tonal high-frequency rustle for the outdoor setting.
            breeze = filt(self.rng.standard_normal(SIZE), [650, 5600], 'bandpass')
            self.mains[:, ch] += breeze*.0009

    def master(self):
        y = filt(self.mains, 48, 'highpass')
        y = filt(y, 5150)
        y *= .122/np.sqrt(np.mean(y**2))
        y = .89 * np.tanh(y * 1.15)
        y[-RATE:] *= (.5+.5*np.cos(np.linspace(0, np.pi, RATE)))[:, None]
        y[:520] *= np.linspace(0, 1, 520)[:, None]
        return np.int16(np.rint(y * 32767))


if __name__ == '__main__':
    scene = Daybreak()
    scene.melody()
    scene.room()
    write(Path(__file__).resolve().parents[1]/'assets/daybreak.wav', RATE, scene.master())
