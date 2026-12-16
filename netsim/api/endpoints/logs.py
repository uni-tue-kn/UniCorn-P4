import os

from .Endpoint import Endpoint
from flask import jsonify, make_response
from flask_restful import reqparse

def read_log(stream, limit):
    """Read backwards in blocks until the requested lines are complete."""
    if not limit or limit < 0:
        return stream.read().decode('utf-8', errors='replace')
    offset = stream.seek(0, os.SEEK_END)
    blocks = []
    newlines = 0
    while offset and newlines <= limit:
        size = min(offset, 8192)
        offset -= size
        stream.seek(offset)
        block = stream.read(size)
        blocks.append(block)
        newlines += block.count(b'\n')
    lines = b''.join(reversed(blocks)).splitlines()
    return b'\n'.join(lines[-limit:]).decode('utf-8', errors='replace')



class LogFile(Endpoint):
    def get(self):

        parser = reqparse.RequestParser()
        parser.add_argument('file', required = True, type=str, location = 'values')
        parser.add_argument('limit', required=False, type=int, location = 'values')
        args = parser.parse_args()

        try:
            # Sanitize filename to prevent path traversal
            safe_name = os.path.basename(args.file)
            file_path = os.path.join(self.netsim.log_dir, safe_name)

            with open(file_path, 'rb') as file:
                data = read_log(file, args.limit)

        except FileNotFoundError as e:
            return make_response(jsonify({'file': args.file, "error": str(e)}), 404)                        
        except Exception as e:
            return make_response(jsonify({'file': args.file, "error": str(e)}), 500)                        
        
        return make_response(jsonify({'file': str(args.file), "content": str(data)}), 200)
