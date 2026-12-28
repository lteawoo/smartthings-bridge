"""Prepare one installation. Never write a CA signing key or an ST credential."""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .model import validate


def initialize(root, listen, hub, instance, port=18443):
    bind, peer = IPv4Address(listen), IPv4Address(hub)
    for addr in (bind, peer):
        if not addr.is_private or addr.is_unspecified or addr.is_multicast or addr.is_reserved:
            raise ValueError("select a private network interface")
    if not 1024 <= port <= 65535:
        raise ValueError("choose a non-privileged TCP port")
    folder = Path(root).resolve()
    cfg = {
        "devices": {},
        "instance": instance,
        "mode": "shadow",
        "listen": str(bind),
        "port": port,
        "hub": str(peer),
        "data": str(folder),
        "enroll_until": int(time.time()) + 900,
    }
    validate(cfg)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    rootkey = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)

    def issue(common, signer, subject_key, is_root):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])
        builder = (
            x509.CertificateBuilder()
            .serial_number(x509.random_serial_number())
            .subject_name(name)
            .issuer_name(name if is_root else signer.subject)
            .public_key(subject_key.public_key())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=366 if is_root else 365))
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(subject_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(rootkey.public_key()),
                critical=False,
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=not is_root,
                    content_commitment=False,
                    key_encipherment=not is_root,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=is_root,
                    crl_sign=is_root,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.BasicConstraints(ca=is_root, path_length=0 if is_root else None),
                critical=True,
            )
        )
        if not is_root:
            builder = builder.add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(bind)]), critical=False
            ).add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
            )
        return builder.sign(rootkey, hashes.SHA256())

    ca = issue("CAPBRIDGE installation", None, rootkey, True)
    cert = issue("CAPBRIDGE server", ca, key, False)
    pem = serialization.Encoding.PEM
    for name, body in (
        (
            "server.key",
            key.private_bytes(
                pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
        ),
        ("root.crt", ca.public_bytes(pem)),
        ("server.crt", cert.public_bytes(pem)),
        ("config.json", json.dumps(cfg, indent=2).encode()),
    ):
        with os.fdopen(
            os.open(folder / name, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb"
        ) as handle:
            handle.write(body)
    return cfg
