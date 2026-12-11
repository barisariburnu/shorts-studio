"""Create a measured 40 s mix and synchronize the animated dialogue to each take."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from array import array
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

RATE = 24000
DURATION = 40
MUSIC = Path(__file__).resolve().parents[1] / 'assets' / 'groove.wav'
FORMAT = ['-f', 's16le', '-ar', str(RATE), '-ac', '1']
ENDPOINT = 'https://api.elevenlabs.io/v1/text-to-speech/{}/with-timestamps?output_format=mp3_44100_128'
LIMIT = 12 * 1024 * 1024
UNBILLED = {f'ElevenLabs HTTP {status}' for status in (400, 401, 402, 403, 404, 422, 429)}


class AudioError(RuntimeError):
    """Expose safe operator messages only. Never pass provider bodies or keys through."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep API credentials on the original origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(voice: str, body: bytes, key: str) -> bytes:
    """Retry confirmed rate limits only. Ambiguous paid requests are not replayed here."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,100}', voice):
        raise AudioError('Invalid ElevenLabs voice ID')
    if not key or not key.strip() or not key.isascii() or not key.isprintable():
        raise AudioError('ElevenLabs API key missing or invalid')
    url = ENDPOINT.format(voice)
    req = urllib.request.Request(url, data=body, headers={
        'xi-api-key': key.strip(), 'Content-Type': 'application/json', 'Accept': 'application/json'})
    opener = urllib.request.build_opener(_NoRedirect)
    for n in range(3):
        try:
            with opener.open(req, timeout=150 if len(body)>1200 else 55) as response:
                raw = response.read(LIMIT + 1)
                if len(raw) > LIMIT:
                    raise AudioError('Oversized TTS response')
                if not raw:
                    raise AudioError('Empty TTS response')
                return raw
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 429 and n < 2:
                wait = (exc.headers or {}).get('Retry-After', '')
                wait = int(wait) if wait.isdigit() and len(wait) < 6 else 2 ** (n+1)
                if wait <= 30:
                    time.sleep(max(1, wait))
                    continue
            raise AudioError(f'ElevenLabs HTTP {exc.code}') from None
        except AudioError:
            raise
        except Exception:
            raise AudioError('ElevenLabs transport error. Request may have been billed.') from None
    raise AudioError('Voice request failed')


def _fingerprint(line, settings):
    """Reuse identical takes across episodes without including credentials in a key."""
    voice = settings['voices'][line['who']]
    model = settings.get('model', 'eleven_multilingual_v2')
    voice_settings = {'stability': 0.5, 'similarity_boost': 0.78}
    if model not in {'eleven_v4', 'eleven_v4_turbo'}:
        speed = float(settings.get('speed', 1))
        if not 0.7 <= speed <= 1.2:
            raise AudioError('ElevenLabs speed must be between 0.7 and 1.2')
        voice_settings.update(stability=0.54, speed=speed)
    body = json.dumps({
        'text': line['text'],
        'model_id': model,
        'voice_settings': voice_settings,
    }, ensure_ascii=False, sort_keys=True).encode('utf-8')
    if not isinstance(voice, str) or not re.fullmatch(r'[A-Za-z0-9_-]{5,100}', voice):
        raise AudioError('Invalid ElevenLabs voice ID')
    fingerprint = hashlib.sha256(ENDPOINT.format(voice).encode() + body).hexdigest()
    return fingerprint, voice, body, len(line['text'])


def _month():
    return datetime.now(timezone.utc).strftime('%Y-%m')


def take_ids(script: dict, cfg: dict) -> set[str]:
    """Return the exact cache keys used by this episode's paid synthesis."""
    try:
        lines = script['lines']
        if not isinstance(lines, list) or not lines:
            raise ValueError
        return {_fingerprint(line, cfg)[0] for line in lines}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise AudioError('Cannot determine protected audio cache keys') from None


def _ledger(db):
    """Keep budget and cached results in one recoverable database across all channels."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS charges(
            id INTEGER PRIMARY KEY, month TEXT, fingerprint TEXT, amount INTEGER, created REAL);
        CREATE INDEX IF NOT EXISTS month_idx ON charges(month);
        CREATE TABLE IF NOT EXISTS takes(fingerprint TEXT PRIMARY KEY, payload BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS evicted(
            month TEXT, fingerprint TEXT, through_id INTEGER NOT NULL,
            PRIMARY KEY (month, fingerprint)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS ayet_charges(
            charge_id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ayet_fingerprint_idx ON ayet_charges(fingerprint);
        CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY) WITHOUT ROWID;
    """)


def _shared_ledger(db, cache: Path):
    """Merge the legacy Ayet reservations once before either lane can spend."""
    _ledger(db)
    marker = 'separate-ayet-ledger'
    if db.execute('SELECT 1 FROM migrations WHERE name=?', (marker,)).fetchone():
        return
    legacy = cache.parent / 'ayet-audio' / 'elevenlabs.sqlite3'
    if legacy.parent.is_symlink() or legacy.is_symlink():
        raise AudioError('Refusing to migrate a linked Ayet audio ledger')
    if not legacy.exists():
        return
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM migrations WHERE name=?', (marker,)).fetchone():
                return
            uri = legacy.resolve().as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True, timeout=15)) as source:
                rows = source.execute('SELECT month,fingerprint,amount,created FROM charges ORDER BY id')
                for row in rows:
                    _reserve_ayet(db, row[0], row[1], row[2], row[3])
            db.execute('INSERT INTO migrations VALUES (?)', (marker,))
    except (OSError, sqlite3.Error):
        raise AudioError('Legacy Ayet audio ledger could not be merged') from None


def _reserve_ayet(db, month, fingerprint, amount, created):
    """Keep a durable Ayet retry guard alongside its billable reservation."""
    ticket = db.execute('INSERT INTO charges(month,fingerprint,amount,created) VALUES (?,?,?,?)',
                        (month, fingerprint, amount, created)).lastrowid
    db.execute('INSERT INTO ayet_charges VALUES (?,?)', (ticket, fingerprint))
    return ticket


def retain_takes(cache: Path, keep: set[str]) -> int:
    """Prune completed takes under the caller's studio-wide single-writer lock.

    The caller must collect keys from every unfinished episode, including paused
    channels. Current and future charges are preserved independently of the audio.
    """
    if not isinstance(keep, (set, frozenset)) or any(
        not isinstance(key, str) or not re.fullmatch('[0-9a-f]{64}', key) for key in keep
    ):
        raise AudioError('Invalid protected audio cache keys')
    folder = Path(cache)
    path = folder / 'elevenlabs.sqlite3'
    if folder.is_symlink() or path.is_symlink():
        raise AudioError('Refusing to prune a linked audio cache')
    if not path.exists():
        return 0
    try:
        uri = path.resolve().as_uri() + '?mode=rw'
        with closing(sqlite3.connect(uri, uri=True, timeout=15)) as db:
            _ledger(db)
            with db:
                db.execute('BEGIN IMMEDIATE')
                month = _month()
                db.execute('CREATE TEMP TABLE protected(fingerprint TEXT PRIMARY KEY) WITHOUT ROWID')
                db.executemany('INSERT INTO protected VALUES (?)', ((key,) for key in keep))
                # An intentionally evicted success is still billable, but does
                # not count as an unresolved attempt when a phrase recurs.
                db.execute('DELETE FROM evicted WHERE month < ?', (month,))
                db.execute("""
                    INSERT OR REPLACE INTO evicted(month, fingerprint, through_id)
                    SELECT c.month, c.fingerprint, MAX(c.id)
                    FROM charges c JOIN takes t ON c.fingerprint=t.fingerprint
                    WHERE c.month=? AND c.fingerprint NOT IN (SELECT fingerprint FROM protected)
                    GROUP BY c.month, c.fingerprint
                """, (month,))
                removed = db.execute('DELETE FROM takes WHERE fingerprint NOT IN '
                                     '(SELECT fingerprint FROM protected)').rowcount
                db.execute("DELETE FROM charges WHERE month < ? AND "
                           "month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]' AND "
                           "substr(month, 6, 2) BETWEEN '01' AND '12' AND "
                           "id NOT IN (SELECT charge_id FROM ayet_charges)", (month,))
            # VACUUM runs outside the transaction. Retry deferred compaction on
            # the next pass if a previous pass lacked enough temporary space.
            if db.execute('PRAGMA freelist_count').fetchone()[0]:
                db.execute('VACUUM')
            return removed
    except (OSError, sqlite3.Error):
        raise AudioError('Audio cache maintenance failed. Check disk space and permissions.') from None


def _check_budget(db, amount, limit, month=None):
    used, = db.execute('SELECT COALESCE(SUM(amount),0) FROM charges WHERE month=?',
                       (month or _month(),)).fetchone()
    if type(limit) is not int or limit <= 0 or used + amount > limit:
        raise AudioError(f'ElevenLabs monthly character limit. Used {used}, need {amount}.')


def _paid(lines, settings, cache: Path, api_key):
    """Reserve before sending, commit each response before decoding, and cap retries."""
    if not api_key or not api_key.strip():
        raise AudioError('ElevenLabs API key required for live audio')
    limit = settings.get('monthly_chars')
    requests = [_fingerprint(line, settings) for line in lines]
    cache.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(cache / 'elevenlabs.sqlite3', timeout=15)) as db:
        _shared_ledger(db, cache)
        missing = {fp: count for fp, _, _, count in requests if not db.execute(
            'SELECT 1 FROM takes WHERE fingerprint=?', (fp,)).fetchone()}
        _check_budget(db, sum(missing.values()), limit)
        for fp, voice, body, count in requests:
            with db:
                db.execute('BEGIN IMMEDIATE')
                hit = db.execute('SELECT payload FROM takes WHERE fingerprint=?', (fp,)).fetchone()
                if not hit:
                    month = _month()
                    retries, latest = db.execute(
                        'SELECT COUNT(*), MAX(created) FROM charges WHERE fingerprint=? AND month=? '
                        'AND id > COALESCE((SELECT through_id FROM evicted '
                        'WHERE month=? AND fingerprint=?), 0)',
                        (fp, month, month, fp)).fetchone()
                    if retries >= 3 or (latest and time.time() - latest < 900):
                        raise AudioError('Unresolved TTS request, retry guard active')
                    _check_budget(db, count, limit, month)
                    ticket = db.execute('INSERT INTO charges(month,fingerprint,amount,created) '
                                        'VALUES (?,?,?,?)', (month, fp, count, time.time())).lastrowid
            if hit:
                yield hit[0]
                continue
            try:
                raw = _request(voice, body, api_key)
            except AudioError as exc:
                # These rejections are known to occur before audio generation.
                if str(exc) in UNBILLED:
                    with db:
                        db.execute('DELETE FROM charges WHERE id=?', (ticket,))
                raise
            with db:
                db.execute('INSERT INTO takes VALUES (?,?)', (fp, raw))
            yield raw


def _ff(args, data=None, cwd=None):
    """Keep shell expansion disabled and avoid printing provider data on failures."""
    try:
        return subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *args], cwd=cwd,
                              input=data, capture_output=True, check=True, timeout=90).stdout
    except FileNotFoundError:
        raise AudioError('FFmpeg is not installed or not on PATH') from None
    except (subprocess.SubprocessError, OSError):
        raise AudioError('FFmpeg audio processing failed') from None


def _decode(raw, text, *, max_seconds=90):
    """Decode an ElevenLabs response, retaining original-text character timestamps."""
    try:
        item = json.loads(raw)
        audio = base64.b64decode(item['audio_base64'], validate=True)
        a = item['alignment']
        chars = a['characters']
        starts, ends = a['character_start_times_seconds'], a['character_end_times_seconds']
        if len(starts) != len(chars) or len(ends) != len(chars) or ''.join(chars) != text:
            raise ValueError
        spans = []
        for s, e, char in zip(starts, ends, chars):
            if not (0 <= s <= e <= max_seconds) or (spans and s < spans[-1][0]):
                raise ValueError
            spans.extend([(s, e)] * len(char))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise AudioError('Invalid ElevenLabs audio or alignment') from None
    pcm = _ff(['-f', 'mp3', '-i', 'pipe:0', *FORMAT, 'pipe:1'], data=audio)
    if not spans or spans[-1][1] > len(pcm)/(RATE*2) + .35:
        raise AudioError('Alignment exceeds audio duration')
    return pcm, spans


def _live_takes(lines, settings, cache, api_key):
    """Discard unusable payloads while retaining their charge and retry cooldown."""
    takes = []
    with closing(_paid(lines, settings, cache, api_key)) as paid:
        for line in lines:
            raw = next(paid)
            try:
                take = _trim(*_decode(raw, line['text']), False)
            except AudioError:
                fp = _fingerprint(line, settings)[0]
                with closing(sqlite3.connect(cache/'elevenlabs.sqlite3', timeout=15)) as db, db:
                    db.execute('DELETE FROM takes WHERE fingerprint=? AND payload=?', (fp, raw))
                raise
            takes.append(take)
    return takes


def _preview(text, who, folder, flite):
    """Synthesize locally when FFmpeg supports Flite, otherwise time a muted reading."""
    if flite:
        clean = text.translate(str.maketrans({'’':"'", '“':'', '”':'', '…':'.'}))
        (folder / 'line.txt').write_text(clean, encoding='utf-8')
        voice = {'N': 'awb', 'M': 'rms', 'Y': 'slt'}[who]
        pcm = _ff(['-f', 'lavfi', '-i', f'flite=textfile=line.txt:voice={voice}',
                   *FORMAT, 'pipe:1'], cwd=folder)
    else:
        pcm = bytes(2 * round(max(.65, len(text.split()) * .354) * RATE))
    return pcm, None


def _samples(pcm):
    buf = array('h', pcm)
    if sys.byteorder != 'little':
        buf.byteswap()
    return buf


def _bytes(buf):
    if sys.byteorder != 'little':
        buf = buf[:]
        buf.byteswap()
    return buf.tobytes()


def _trim(pcm, spans, muted):
    """Trim surplus silence only, keeping a guard interval around consonants."""
    if muted:
        return pcm, None
    samples = _samples(pcm)
    if not samples or max(map(abs, samples)) < 170:
        raise AudioError('Speech take is silent')
    start = next(i for i, x in enumerate(samples) if abs(x) >= 95)
    tail = next(i for i, x in enumerate(reversed(samples)) if abs(x) >= 95)
    first, last = max(0, start - 1320), len(samples) - max(0, tail - 1700)
    if last - first < RATE * .13:
        raise AudioError('Speech take too short')
    if spans:
        spans = [(s - first/RATE, e - first/RATE) for s, e in spans]
    return pcm[2*first:2*last], spans


def _estimated(text):
    """Use relative letter and punctuation weights only for offline preview."""
    total, spans = 0, []
    for ch in text:
        n = 2.1 if ch in '.,?!' else .64 if ch.isspace() else 1
        spans.append((total, total+n))
        total += n
    return [(s/total, e/total) for s, e in spans]


def _timing(line, start, end, spans, original):
    """Map character starts to words and approximate mouth shapes, not ASR phonemes."""
    text = line['text']
    if spans:
        spans = [(s/original, e/original) for s, e in spans]
    else:
        spans = _estimated(text)
    def stamp(t):
        return round(start + (end-start) * min(1, max(0, t)), 4)
    words = [[m.group(), stamp(spans[m.start()][0])] for m in re.finditer(r'\S+', text)]
    shapes = {'a':'aa','e':'eh','i':'iy','o':'ow','u':'uw','y':'ih','c':'k','x':'s'}
    lips = [[shapes.get(ch.lower(), ch.lower()), stamp(s), stamp(e)]
            for ch,(s,e) in zip(text,spans) if ch.isalnum() and stamp(e) > stamp(s)]
    return dict(who=line['who'], text=text, kind=line['kind'], st=round(start,4),
                en=round(end,4), p=lips, w=words)


def _soundtrack(lines, takes, muted):
    """Fit the whole dialogue, then derive all times from actual rendered sample counts."""
    total = sum(len(pcm) for pcm, _ in takes)/(2*RATE)
    gaps = [.43 if a['who'] != b['who'] else .25 for a,b in zip(lines, lines[1:])]
    available = DURATION - .94
    ideal = total/(available - sum(gaps))
    tempo = max(.84, ideal)
    if tempo > 1.48:
        raise AudioError('Script too long for a natural 40-second reading')
    audio = []
    for pcm, _ in takes:
        if muted:
            audio.append(bytes(2*round(len(pcm)/2/tempo)))
            continue
        samples = _samples(pcm)
        rms = math.sqrt(sum(x*x for x in samples)/len(samples))
        gain = min(10, 4400/max(rms, 1))
        chain = f'highpass=f=78,atempo={tempo:.7f},volume={gain:.6f},alimiter=limit=0.85:level=0:latency=1'
        audio.append(_ff([*FORMAT, '-i', 'pipe:0', '-af', chain, *FORMAT, 'pipe:1'], data=pcm))
    left = available - sum(map(len, audio))/(2*RATE)
    if left < len(gaps)*.09 or not gaps:
        raise AudioError('Dialogue did not fit the allotted time')
    track = bytearray(RATE * DURATION * 2)
    offset = round(.18*RATE)
    timeline = []
    for i,(line, (pcm, spans), clip) in enumerate(zip(lines,takes,audio)):
        stop = offset + len(clip)//2
        if stop > RATE*DURATION or not clip:
            raise AudioError('Invalid dialogue timing')
        track[offset*2:stop*2] = clip
        timeline.append(_timing(line, offset/RATE, stop/RATE, spans, len(pcm)/(2*RATE)))
        if i < len(gaps):
            offset = stop + round(RATE*left*gaps[i]/sum(gaps))
    return bytes(track), timeline


def _effects(timeline):
    """Subtle original message pops and a two-note resolution cue."""
    samples = array('h', [0]) * (RATE*DURATION)
    for row in timeline:
        closed = row['kind']=='close'
        f = {'N':580,'Y':700,'M':450}[row['who']]
        base = round((row['st']-.09)*RATE)
        for j in range(2 if closed else 1):
            for i in range(round(RATE*(.33 if closed else .14))):
                t = i/RATE
                note = (f*(1.5**j)*t if closed else f*(t+.012*math.exp(-65*t)))
                amp = min(1,t*550)*math.exp(-(16 if closed else 35)*t)
                k = base+i+j*round(.11*RATE)
                if 0 <= k < len(samples):
                    samples[k] += int(1900*math.sin(2*math.pi*note)*amp)
    return _bytes(samples)


def _mix(folder, track, timeline, path):
    """Duck music during voiced passages and output exactly 1,920,000 stereo frames."""
    for name, pcm in [('voice.wav', track), ('fx.wav', _effects(timeline))]:
        with wave.open(str(folder/name), 'wb') as out:
            out.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            out.writeframes(pcm)
    graph = (
        '[0:a]asplit[voice][side];[1:a]volume=0.27[bed];'
        '[bed][side]sidechaincompress=threshold=0.043:ratio=1.65:attack=10:release=210[duck];'
        '[duck][voice][2:a]amix=inputs=3:normalize=0,'
        'loudnorm=I=-15:LRA=7:TP=-1.7,aresample=48000,'
        'apad,atrim=end_sample=1920000,afade=t=in:d=0.015,afade=t=out:st=39.52:d=0.48[out]'
    )
    _ff(['-i',str(folder/'voice.wav'),'-i',str(MUSIC),'-i',str(folder/'fx.wav'),
         '-filter_complex',graph,'-map','[out]','-ac','2','-ar','48000','-c:a','pcm_s16le',
         str(folder/'mix.wav')])
    with wave.open(str(folder/'mix.wav'),'rb') as f:
        if f.getnframes() != 1920000 or f.getnchannels()!=2 or f.getframerate()!=48000:
            raise AudioError('Invalid rendered audio duration')
    (folder/'mix.wav').replace(path)


def prepare_audio(lines, settings, workdir, cache, *, live, api_key):
    """Render an English episode and return word and mouth animation timing in seconds."""
    workdir, cache = Path(workdir).resolve(), Path(cache).resolve()
    if type(live) is not bool or not 2 <= len(lines) <= 40:
        raise AudioError('Expected an explicit audio mode and 2–40 lines')
    if any(line['who'] not in ('N','M','Y') or not line['text'].strip()
           or len(line['text']) > 500 or not line['kind'] for line in lines):
        raise AudioError('Invalid dialogue line')
    if not MUSIC.is_file():
        raise AudioError('Missing groove.wav')
    workdir.mkdir(parents=True, exist_ok=True)
    filters = _ff(['-filters'])
    missing = [name for name in ('atempo', 'highpass', 'alimiter', 'loudnorm', 'sidechaincompress')
               if (' ' + name + ' ').encode() not in filters]
    if missing:
        raise AudioError('Missing FFmpeg filters: ' + ', '.join(missing))
    flite = b' flite ' in filters
    muted = not live and not flite
    with TemporaryDirectory(dir=workdir, prefix='audio-') as temp:
        folder = Path(temp)
        if live:
            takes = _live_takes(lines, settings, cache, api_key)
        else:
            takes = [_trim(*_preview(line['text'], line['who'], folder, flite), muted)
                     for line in lines]
        track, timeline = _soundtrack(lines, takes, muted)
        _mix(folder, track, timeline, workdir / 'mix.wav')
        (workdir / 'audio.json').write_text(json.dumps({
            'mode': 'elevenlabs' if live else 'preview-captions' if muted else 'preview-flite',
            'duration': DURATION, 'words': sum(len(row['w']) for row in timeline),
            'timing': 'character-to-viseme' if live else 'estimated',
        }, indent=2), encoding='utf-8')
    return timeline
