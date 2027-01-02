# -*- coding: utf-8 -*-
from __future__ import annotations

import ssl
from datetime import timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.oid import ExtendedKeyUsageOID

from services.https_cert import ensure_cert


def _not_after(cert):
    value = getattr(cert, "not_valid_after_utc", None)
    return value if value is not None else cert.not_valid_after.replace(tzinfo=timezone.utc)


def _not_before(cert):
    value = getattr(cert, "not_valid_before_utc", None)
    return value if value is not None else cert.not_valid_before.replace(tzinfo=timezone.utc)


def test_ensure_cert_generates_ca_and_leaf_with_sans(tmp_path):
    info = ensure_cert(tmp_path / "certs")
    assert info["ca_cert"].is_file() and info["ca_key"].is_file()
    assert info["server_cert"].is_file() and info["server_key"].is_file()
    ca = x509.load_pem_x509_certificate(info["ca_cert"].read_bytes())
    leaf = x509.load_pem_x509_certificate(info["server_cert"].read_bytes())
    # CA 与服务器证书角色
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    assert leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.SERVER_AUTH in eku
    # SAN 覆盖 localhost / 127.0.0.1 / ::1 与局域网 IP
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    dns = set(san.get_values_for_type(x509.DNSName))
    ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
    assert "localhost" in dns
    assert {"127.0.0.1", "::1"}.issubset(ips)
    assert any(ip not in ("127.0.0.1", "::1") for ip in ips) or len(info["ips"]) >= 2
    # 签发关系与有效期
    ca.public_key().verify(leaf.signature, leaf.tbs_certificate_bytes, padding.PKCS1v15(), leaf.signature_hash_algorithm)
    assert _not_after(leaf) > _not_before(leaf)
    assert _not_after(ca) > _not_after(leaf)
    # 可被 OpenSSL 上下文加载
    ctx = ssl.create_default_context(cafile=str(info["ca_cert"]))
    ctx.load_cert_chain(str(info["server_cert"]), str(info["server_key"]))
    assert leaf.fingerprint(hashes.SHA256()).hex(":").upper().count(":") > 10


def test_ensure_cert_reuses_ca_and_rotates_leaf_for_new_ip(tmp_path):
    cert_dir = tmp_path / "certs"
    first = ensure_cert(cert_dir)
    ca_bytes = first["ca_cert"].read_bytes()
    leaf_bytes = first["server_cert"].read_bytes()
    second = ensure_cert(cert_dir)
    assert second["ca_cert"].read_bytes() == ca_bytes
    assert second["server_cert"].read_bytes() == leaf_bytes  # SAN 未变化，不重复签发
    # 新增一个额外 IP（模拟切换 Wi-Fi / 热点）：CA 不变，只重签服务器证书
    third = ensure_cert(cert_dir, extra_ips=["192.168.123.234"])
    assert third["ca_cert"].read_bytes() == ca_bytes
    assert third["server_cert"].read_bytes() != leaf_bytes
    leaf = x509.load_pem_x509_certificate(third["server_cert"].read_bytes())
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
    assert "192.168.123.234" in ips


def test_ensure_cert_adds_manual_hostname_to_san(tmp_path):
    cert_dir = tmp_path / "certs"
    first = ensure_cert(cert_dir)
    first_ca = first["ca_cert"].read_bytes()
    first_leaf = first["server_cert"].read_bytes()
    second = ensure_cert(cert_dir, extra_dns=["my-pc.local"])
    assert second["ca_cert"].read_bytes() == first_ca  # CA 不变
    second_leaf = second["server_cert"].read_bytes()
    assert second_leaf != first_leaf
    leaf = x509.load_pem_x509_certificate(second_leaf)
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    dns = set(san.get_values_for_type(x509.DNSName))
    assert "my-pc.local" in dns and "localhost" in dns
    # 后续不带额外域名调用时，现有证书仍覆盖当前需求，不重复签发
    third = ensure_cert(cert_dir)
    assert third["server_cert"].read_bytes() == second_leaf
