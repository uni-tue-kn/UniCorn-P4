from io import BytesIO
from types import SimpleNamespace

import pytest
from flask import Flask

from netsim.api.endpoints.logs import LogFile, read_log


@pytest.mark.parametrize('size,limit', [(0, 200), (150, 200), (200, 200), (250, 200), (1010, 1000)])
@pytest.mark.parametrize('ending', ['', '\n', '\r\n'])
def test_log_endpoint_preserves_last_lines(tmp_path, size, limit, ending):
    lines = [f'line {i}' for i in range(size)]
    (tmp_path / 's1.log').write_bytes(((ending or '\n').join(lines) + (ending if lines else '')).encode())
    with Flask(__name__).test_request_context(f'/?file=s1.log&limit={limit}'):
        response = LogFile(SimpleNamespace(log_dir=tmp_path), None).get()
        assert response.get_json()['content'] == '\n'.join(lines[-limit:])


def test_log_tail_reads_only_needed_blocks():
    class CountingStream(BytesIO):
        total = 0

        def read(self, size=-1):
            chunk = super().read(size)
            self.total += len(chunk)
            return chunk

    long_line = 'ü' * 9000
    stream = CountingStream(b'old\n' * 100000 + (long_line + '\nlast').encode())
    assert read_log(stream, 2) == long_line + '\nlast'
    assert stream.total < 32768
    assert read_log(BytesIO(b'full\nlog\n'), None) == 'full\nlog\n'
