"""Shared, bounded Clef cooldown metadata; never stores requests or credentials."""
import email.utils
import fcntl
import hashlib
import json
import math
import os
import stat
import time
import tempfile

import profiles

MAX_ENTRIES = 128
MAX_BYTES = 16384


def retry_delay(headers):
    value = headers.get('Retry-After', '') if headers else ''
    try:
        if value.isascii() and value.isdigit():
            delay = int(value)
        else:
            date = email.utils.parsedate_to_datetime(value)
            delay = date.timestamp() - time.time()
        if not math.isfinite(delay):
            raise ValueError()
        return max(1, min(86400, delay))
    except (ValueError, TypeError, OverflowError, AttributeError):
        return 60


class Circuit:
    def __init__(self, cfg, home, harness):
        self.directory = profiles._check_store_dirs(home, harness)
        os.makedirs(self.directory, mode=0o700, exist_ok=True)
        profiles._check_store_dirs(home, harness)
        self.key = hashlib.sha256((cfg['endpoint'] + '\0' + cfg['model']).encode()).hexdigest()
        self.probe = None

    def _open(self, name):
        fd = os.open(os.path.join(self.directory, name), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or st.st_mode & 0o077:
            os.close(fd)
            raise ValueError('unsafe circuit file')
        return fd

    def _update(self, change=None):
        lock = self._open('clef-circuit.lock')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX if change else fcntl.LOCK_SH)
            try:
                fd = os.open(os.path.join(self.directory, 'clef-circuit.json'),
                             os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                raw = b''
            else:
                try:
                    st = os.fstat(fd)
                    if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                            or st.st_nlink != 1 or st.st_mode & 0o077):
                        raise ValueError('unsafe circuit file')
                    raw = os.read(fd, MAX_BYTES + 1)
                finally:
                    os.close(fd)
            if len(raw) > MAX_BYTES:
                raise ValueError('circuit state too large')
            state = json.loads(raw) if raw else {}
            try:
                invalid = (not isinstance(state, dict) or len(state) > MAX_ENTRIES or
                    any(not isinstance(k, str) or len(k) != 64 or type(v) not in (int, float)
                        or not math.isfinite(v) for k, v in state.items()))
            except OverflowError:
                invalid = True
            if invalid:
                raise ValueError('invalid circuit state')
            if change is None:
                return state.get(self.key, 0)
            before = dict(state)
            result = change(state)
            if state == before:
                return result
            data = json.dumps(state, separators=(',', ':')).encode()
            if len(data) > MAX_BYTES or len(state) > MAX_ENTRIES:
                raise ValueError('circuit state too large')
            fd, path = tempfile.mkstemp(prefix='.clef-circuit-', dir=self.directory)
            try:
                with os.fdopen(fd, 'wb') as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(path, os.path.join(self.directory, 'clef-circuit.json'))
                directory_fd = os.open(self.directory, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                if os.path.exists(path):
                    os.unlink(path)
            return result
        finally:
            os.close(lock)

    def route(self):
        now = time.time()
        deadline = self._update()
        if not deadline:
            return 'clef'
        if deadline > now:
            return 'open'
        self.probe = self._open('clef-probe-' + self.key)
        try:
            fcntl.flock(self.probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.probe)
            self.probe = None
            return 'open'
        # Recheck after obtaining the probe lock in case another probe just finished.
        deadline = self._update()
        if deadline > time.time():
            self.close()
            return 'open'
        return 'clef'

    def throttle(self, delay):
        now = time.time()
        def update(state):
            for key in list(state):
                if key != self.key and state[key] <= now:
                    del state[key]
            state[self.key] = max(state.get(self.key, 0), now + delay)
        self._update(update)

    def recovered(self):
        if self.probe is not None:
            def clear_expired(state):
                if state.get(self.key, 0) <= time.time():
                    state.pop(self.key, None)
            self._update(clear_expired)

    def close(self):
        if self.probe is not None:
            os.close(self.probe)
            self.probe = None
