import pytest
import ipaddress
import ssl
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from custom_components.meross_local_cloud.tls import (
    build_client_ssl_context,
    certificate_hostnames,
    fingerprint,
    host_is_covered,
    is_ca,
    parse_certificate,
)


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _ca_pem():
    key = _key()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test CA")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None),
                       critical=True)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def _server_pem(ca_pem):
    ca = parse_certificate(ca_pem)
    # Only the SAN/extension handling is under test here; the server
    # certificate is self-signed by a throwaway key.
    key = _key()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Broker")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None),
                       critical=True)
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("homeassistant.local"),
                x509.IPAddress(ipaddress.ip_address("192.168.1.10")),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def test_ca_and_hostname_helpers():
    ca_pem = _ca_pem()
    ca = parse_certificate(ca_pem)
    assert ca is not None
    assert is_ca(ca)
    assert len(fingerprint(ca)) == 64

    server = parse_certificate(_server_pem(ca_pem))
    assert server is not None
    assert not is_ca(server)
    assert certificate_hostnames(server) == {
        "homeassistant.local", "192.168.1.10"}
    assert host_is_covered(server, "192.168.1.10")
    assert host_is_covered(server, "homeassistant.local")
    assert host_is_covered(server, "HOMEASSISTANT.LOCAL")
    assert not host_is_covered(server, "10.0.0.1")
    assert not host_is_covered(server, None)


def test_invalid_pem_is_rejected():
    assert parse_certificate("not a certificate") is None


def test_client_context_loads_the_ca():
    ca_pem = _ca_pem()
    context = build_client_ssl_context(ca_pem, check_hostname=False)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is False


def test_client_context_rejects_a_certificate_from_another_ca(tmp_path, socket_enabled):
    """A chain signed by a different CA must not be accepted."""
    import socket
    import threading

    ca_key = _key()
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Trusted CA")])
    now = datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
        .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .sign(ca_key, hashes.SHA256()))
    other_key = _key()
    other_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Other CA")])
    other_cert = (
        x509.CertificateBuilder().subject_name(other_name).issuer_name(other_name)
        .public_key(other_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(other_key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .sign(other_key, hashes.SHA256()))
    server_key = _key()
    server_cert = (
        x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Broker")]))
        .issuer_name(other_cert.subject).public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([
            x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
            other_key.public_key()), critical=False)
        .sign(other_key, hashes.SHA256()))
    ca_file = tmp_path / "ca.pem"
    cert_file = tmp_path / "server.pem"
    key_file = tmp_path / "server.key"
    ca_file.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    cert_file.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM)
                          + other_cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert_file, key_file)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def serve():
        try:
            connection, _ = listener.accept()
            with server_context.wrap_socket(connection, server_side=True):
                pass
        except Exception:
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        context = build_client_ssl_context(
            ca_file.read_text(encoding="utf-8"), check_hostname=True)
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with pytest.raises(ssl.SSLCertVerificationError):
                context.wrap_socket(raw, server_hostname="127.0.0.1")
    finally:
        listener.close()
        thread.join(3)
