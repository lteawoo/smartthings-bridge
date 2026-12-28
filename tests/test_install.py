import json
import ssl
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_core import demo

from capbridge.adapters.rules import sync
from capbridge.provision import initialize


class Install(unittest.TestCase):
    def test_tls(self):
        with TemporaryDirectory() as folder:
            location = Path(folder) / "node"
            config = initialize(location, "127.0.0.1", "127.0.0.1", "local")
            self.assertEqual(config["mode"], "shadow")
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(location / "server.crt", location / "server.key")
            client = ssl.create_default_context(cafile=str(location / "root.crt"))
            client.verify_flags |= ssl.VERIFY_X509_STRICT
            a, b, c, d = [ssl.MemoryBIO() for _ in range(4)]
            left = server.wrap_bio(a, b, server_side=True)
            right = client.wrap_bio(c, d, server_hostname="127.0.0.1")
            for _ in range(10):
                try:
                    right.do_handshake()
                except ssl.SSLWantReadError:
                    pass
                a.write(d.read())
                try:
                    left.do_handshake()
                except ssl.SSLWantReadError:
                    pass
                c.write(b.read())
                if left.version() and right.version():
                    break
            self.assertIsNotNone(right.getpeercert())
            with self.assertRaises(FileExistsError):
                initialize(location, "127.0.0.1", "127.0.0.1", "local")

    def test_rule_ownership(self):
        with TemporaryDirectory() as folder:
            cfg = demo()
            cfg["location"] = "test"
            path = Path(folder) / "journal.json"
            name = "capbridge-demo:in:meter:power"
            path.write_text(json.dumps({name: {"id": "managed", "actions": []}}))
            with patch("capbridge.adapters.rules.cli") as request:
                request.return_value = [
                    {"id": "original", "name": "routine"},
                    {"id": "managed", "name": name},
                ]
                sync(cfg, "drv", "cli", path, apply=True, remove=True)
                self.assertEqual(
                    request.call_args_list[-1].args[1],
                    ["rules:delete", "managed", "-l", "test"],
                )
                self.assertEqual(json.loads(path.read_text()), {})
            path.write_text(json.dumps({name: {"id": "original", "actions": []}}))
            with patch("capbridge.adapters.rules.cli") as request:
                request.return_value = [{"id": "original", "name": "routine"}]
                with self.assertRaises(ValueError):
                    sync(cfg, "drv", "cli", path, apply=True, remove=True)
                self.assertEqual(request.call_count, 1)
