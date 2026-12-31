"""A Redis server for tests, on a real socket. fakeredis reads without blocking only where fcntl exists; on Windows its
connection threads would wait for input and never pass on a published message, so the reads are done here."""
import select
import socket
import threading

from fakeredis._clients import _tcp_server as base


class _Input:
    def __init__(self, conn: socket.socket):
        self.conn = conn

    def readline(self) -> bytes:
        ready, _, _ = select.select([self.conn], [], [], 0)
        return self.conn.recv(65536) if ready else b""

    def close(self) -> None: ...


class _Handler(base.TCPFakeRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.rfile = _Input(self.connection)


def start_redis() -> tuple[str, "base.TcpFakeServer"]:
    server = base.TcpFakeServer(("127.0.0.1", 0), server_type="redis")
    server.RequestHandlerClass, server.daemon_threads, server.block_on_close = _Handler, True, False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"redis://127.0.0.1:{server.server_address[1]}/0", server
