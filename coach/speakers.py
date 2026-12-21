"""Tell voices apart within one live session, from voiceprint vectors. Says "unknown" rather than guess.

Thresholds come from the local cam++ model on three hosts' saved livestream audio: two clips of the
same voice (2.5 s or longer) score about 0.7 against that voice, different voices at most about 0.2.
"""
import numpy as np

MIN_SECONDS = 1.2    # shorter clips are not judged at all
NEW_SECONDS = 2.5    # a new voice needs at least this much speech
MATCH = 0.50         # similarity to a known voice to be called that voice
MARGIN = 0.10        # ... and this far ahead of the next closest
NEW = 0.35           # below this against every known voice: someone new
MIXED = 0.35         # the two halves of a long sentence less alike than this: two people in it
MAX_VOICES = 10


class Voices:
    def __init__(self):
        self.centres = []        # unit vectors, one per voice
        self.weights = []        # seconds of speech behind each

    def judge(self, vector, seconds):
        """Return the voice number (0, 1, ...) or None for unknown."""
        if seconds < MIN_SECONDS:
            return None
        v = np.asarray(vector, dtype=np.float32)
        v = v / (np.linalg.norm(v) or 1)
        scores = [float(c @ v) for c in self.centres]
        ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        best = scores[ranked[0]] if ranked else -1.0
        second = scores[ranked[1]] if len(ranked) > 1 else -1.0
        if best >= MATCH and best - second >= MARGIN:
            i = ranked[0]
            if best >= 0.6 and seconds >= NEW_SECONDS:   # only clear, long clips reshape a voice
                weight = min(self.weights[i], 60.0)
                c = self.centres[i] * weight + v * seconds
                self.centres[i] = c / np.linalg.norm(c)
                self.weights[i] = weight + seconds
            return i
        if best < NEW and seconds >= NEW_SECONDS and len(self.centres) < MAX_VOICES:
            self.centres.append(v)
            self.weights.append(seconds)
            return len(self.centres) - 1
        return None
