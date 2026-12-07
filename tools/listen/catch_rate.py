#!/usr/bin/env python3
"""Measure how well real speech recognition hears a track's lines, and how fast Listen locks on.

usage: catch_rate.py TRACK_DIR TRANSCRIPT.jsonl [--offset-search]

TRANSCRIPT is what tools/listen/Transcribe.swift printed for the film's soundtrack.
Reports: share of anchor/near lines heard (fuzzy match within +-4 s after a global offset fit),
word error estimate on heard lines, and simulated lock-on waits from 300 random start points
using only what the recogniser really produced.
Standard library only.
"""
import json, glob, re, sys, random, statistics as st
from difflib import SequenceMatcher

def norm(s):
    s = re.sub(r'<[^>]+>|\{[^}]+\}|\[[^\]]*\]|\([^)]*\)', '', s.lower())
    s = re.sub(r"[^a-z0-9' ]+", ' ', s.replace('\n', ' '))
    return s.split()

def track_lines(d):
    out = []
    for f in glob.glob(d + '/notes/*.json'):
        n = json.load(open(f)); a = n['anchor']
        out.append((a.get('cue_start_ms', n['start_ms']) / 1000, norm(a['text'])))
        for x in a.get('near', []):
            if isinstance(x.get('cue_start_ms'), int):
                out.append((x['cue_start_ms'] / 1000, norm(x['text'])))
    return [(t, w) for t, w in out if w]

def transcript(p):
    segs = []
    for line in open(p):
        line = line.strip()
        if not line.startswith('{'): continue
        o = json.loads(line); w = norm(o['text'])
        if w: segs.append((o['start'], o['end'], w))
    segs.sort()
    return segs

def windows(segs):
    """Every run of recognised words cut into chunks of up to 14 words with a start time, as the phone would see them."""
    words = []
    for s, e, w in segs:
        step = (e - s) / max(1, len(w))
        words += [(s + i * step, x) for i, x in enumerate(w)]
    return words

def best_in(words, line, t, off, span=4.0):
    lo, hi = t + off - span, t + off + span + 4
    ws = [x for x in words if lo <= x[0] <= hi]
    best = 0
    n = len(line)
    for i in range(len(ws)):
        for L in (n - 1, n, n + 1):
            if L < 1 or i + L > len(ws): continue
            s = SequenceMatcher(None, [x[1] for x in ws[i:i + L]], line).ratio()
            best = max(best, s)
    return best

def main():
    d, tp = sys.argv[1], sys.argv[2]
    lines = track_lines(d); segs = transcript(tp); words = windows(segs)
    # global offset: try -120..120 s in 0.5 s steps on long lines
    long_ = [(t, w) for t, w in lines if len(w) >= 6][:40]
    best = (0, 0)
    for k in range(-240, 241):
        off = k / 2
        sc = sum(1 for t, w in long_ if best_in(words, w, t, off, 1.0) >= 0.8)
        if sc > best[0]: best = (sc, off)
    off = best[1]
    res = [(t, w, best_in(words, w, t, off)) for t, w in lines]
    for th in (0.6, 0.75, 0.9):
        print(f'heard >= {th}: {sum(1 for r in res if r[2] >= th)}/{len(res)} lines')
    for minw in (1, 5):
        sub = [r for r in res if len(r[1]) >= minw]
        print(f'lines {minw}+ words: heard (>=0.75) {sum(1 for r in sub if r[2] >= 0.75)}/{len(sub)}')
    print('offset s', off, 'recognised words', len(words))
    # lock-on: walk the transcript from random start; a chunk locks when it matches a 5+ word line at >=0.75
    cands = [(t + off, w) for t, w in lines if len(w) >= 5]
    rng = random.Random(7); end = words[-1][0] if words else 0
    waits = []; wrong = 0
    for _ in range(300):
        t0 = rng.uniform(60, max(61, end - 900)); got = None
        for (ct, w) in cands:
            pass
        idx = [i for i, x in enumerate(words) if x[0] >= t0]
        if not idx: continue
        i = idx[0]
        while i < len(words) and words[i][0] - t0 < 900 and got is None:
            for (ct, w) in cands:
                L = len(w)
                if i + L > len(words): continue
                if SequenceMatcher(None, [x[1] for x in words[i:i + L]], w).ratio() >= 0.75:
                    got = (words[i + L - 1][0], abs(words[i][0] - ct) < 4); break
            i += 1
        if got:
            waits.append(got[0] - t0); wrong += (not got[1])
    if waits:
        waits.sort()
        print(f'lock-on (anchors only, real recogniser): median {st.median(waits):.0f} s, p90 {waits[int(.9*len(waits))-1]:.0f} s, wrong {wrong}/{len(waits)}, never {300-len(waits)}')

if __name__ == '__main__':
    main()
