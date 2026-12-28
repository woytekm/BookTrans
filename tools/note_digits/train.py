#!/usr/bin/env python3
"""Trains the reader of raised footnote numbers -> ``src/booktrans/note_digits.npz`` (about 10 s, numpy only).

``samples.npz`` holds the signs it learns from: raised numbers of two printed books (Antiqua and Fraktur), what stands above the
line there without being a number (quotation marks, parts of letters, specks), and digits and marks drawn with many fonts.
To teach it another typeface, add samples (``pack``) and run this again; ``--check`` tests every fifth part of the printed
samples with a network that has not seen the pages they come from."""
import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
SRC = HERE.parent.parent / 'src' / 'booktrans'
sys.path.insert(0, str(SRC))
from note_marks import classify, features, place   # noqa: E402

FONT, PAGE_GROUPS = -1, 4


def pack(samples, path):
    """``samples``: [(crop, h, up, over, near, xh, label 0-10, page or -1 for a font)] -> one file."""
    np.savez_compressed(path, pixels=np.concatenate([s[0].ravel() for s in samples]), shape=np.array([s[0].shape for s in samples], np.int16),
                        place=np.array([[s[1], s[2], s[0].shape[1] / s[5], s[3], s[4]] for s in samples], np.float32),
                        label=np.array([s[6] for s in samples], np.int8), page=np.array([s[7] for s in samples], np.int32))


def unpack(path):
    d = np.load(path)
    pixels, out, at = d['pixels'], [], 0
    for (h, w), p, y, page in zip(d['shape'], d['place'], d['label'], d['page']):
        n = int(h) * int(w)
        out.append((pixels[at:at + n].reshape(h, w), p, int(y), int(page)))
        at += n
    return out


def varied(job):
    """The sample itself and ``n`` versions of it: slanted, thicker, thinner, blurred, cut a little differently."""
    (crop, p, _, _), n, seed = job
    r = np.random.default_rng(seed)
    out = [features(crop, place(*p))]
    for _ in range(n):
        b = cv2.copyMakeBorder(crop, 3, 3, 3, 3, cv2.BORDER_REPLICATE)
        b = cv2.warpAffine(b, np.float32([[1, r.uniform(-.12, .12), 0], [r.uniform(-.05, .05), 1, 0]]), (b.shape[1], b.shape[0]), borderMode=cv2.BORDER_REPLICATE)
        if r.random() < .5:
            b = (cv2.erode if r.random() < .5 else cv2.dilate)(b, np.ones((r.integers(1, 4), r.integers(1, 4)), np.uint8))
        b = cv2.GaussianBlur(b, (0, 0), r.uniform(.4, 1.5))
        c = r.integers(0, 5, 4)
        q = p.copy()
        q[0] *= r.uniform(.93, 1.07)
        q[1] += r.normal(0, .05)
        out.append(features(b[c[0]:b.shape[0] - c[1], c[2]:b.shape[1] - c[3]], place(*q)))
    return out


def fit(x, y, seed=0, rounds=14, hidden=64):
    r = np.random.default_rng(seed)
    mean, spread = x.mean(0), x.std(0) + .05
    z = ((x - mean) / spread).astype(np.float32)
    par = [r.normal(0, .05, (z.shape[1], hidden)).astype(np.float32), np.zeros(hidden, np.float32), r.normal(0, .05, (hidden, 11)).astype(np.float32),
           np.zeros(11, np.float32)]
    m, v, step = [0 * t for t in par], [0 * t for t in par], 0
    for _ in range(rounds):
        order = r.permutation(len(z))
        for i in range(0, len(order), 128):
            j = order[i:i + 128]
            a = z[j] + r.normal(0, .25, (len(j), z.shape[1])).astype(np.float32)
            h = np.maximum(0, a @ par[0] + par[1])
            h *= (r.random(h.shape) < .8) / .8
            q = h @ par[2] + par[3]
            q = np.exp(q - q.max(1, keepdims=True))
            q /= q.sum(1, keepdims=True)
            q[np.arange(len(j)), y[j]] -= 1
            q /= len(j)
            back = (q @ par[2].T) * (h > 0)
            step += 1
            for t, g, mm, vv in zip(par, [a.T @ back + 1e-3 * par[0], back.sum(0), h.T @ q + 1e-3 * par[2], q.sum(0)], m, v):
                mm *= .9
                mm += .1 * g
                vv *= .999
                vv += .001 * g * g
                t -= (2e-3 * (mm / (1 - .9 ** step)) / (np.sqrt(vv / (1 - .999 ** step)) + 1e-8)).astype(np.float32)
    return dict(mean=mean, spread=spread, w1=par[0], b1=par[1], w2=par[2], b2=par[3])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    s = unpack(HERE / 'samples.npz')
    with Pool(6) as pool:
        many = pool.map(varied, [(x, 2 if x[3] == FONT else 12 if x[2] < 10 else 0, i) for i, x in enumerate(s)], chunksize=20)
        def rows(use):
            return np.array([f for i in use for f in many[i]]), np.array([s[i][2] for i in use for _ in many[i]])
        if a.check:
            part = [None if x[3] == FONT else x[3] // PAGE_GROUPS % 5 for x in s]
            nets = pool.starmap(fit, [rows([i for i in range(len(s)) if part[i] != k]) + (k,) for k in range(5)], chunksize=1)
            right = wrong = missed = extra = 0
            for k, net in enumerate(nets):
                use = [i for i in range(len(s)) if part[i] == k]
                for i, g in zip(use, classify([many[i][0] for i in use], net).argmax(1)):
                    y = s[i][2]
                    right, wrong, missed, extra = right + (y == g < 10), wrong + (y != g and y < 10 and g < 10), missed + (y < 10 == g), extra + (y == 10 > g)
            print('printed digits on unseen pages: %d right, %d another digit, %d not seen as a digit; %d other signs taken for one' % (right, wrong, missed, extra))
    net = fit(*rows(range(len(s))))
    np.savez_compressed(SRC / 'note_digits.npz', **{k: v.astype(np.float16) for k, v in net.items()})
    print('wrote', SRC / 'note_digits.npz', (SRC / 'note_digits.npz').stat().st_size, 'bytes from', len(s), 'samples')


if __name__ == '__main__':
    main()
