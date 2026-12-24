# -*- coding: utf-8 -*-
"""局域网自签名 HTTPS 证书生成（Python cryptography）。

生成一个本地根 CA（siteaudit-local-ca）与由它签发的服务器证书：
- CA 证书 10 年有效，手机/电脑只需安装信任一次；后续局域网 IP 变化只重签服务器证书，CA 不变；
- 服务器证书 365 天有效，SAN 覆盖 localhost、主机名、127.0.0.1、::1 与当前全部局域网 IPv4；
- 全部文件保存在 data/certs/，不依赖 openssl 命令行，Windows 开箱即用。

手机安装并信任 CA 后，8443 端口的 HTTPS 页面即可正常注册 Service Worker 实现离线缓存。
"""
from __future__ import annotations

import ipaddress
import os
import socket
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from services.network import get_lan_ips

CA_CERT_NAME = "ca.crt"
CA_KEY_NAME = "ca-key.pem"
SERVER_CERT_NAME = "server.crt"
SERVER_KEY_NAME = "server-key.pem"

# 同一时刻只允许一个线程签发/覆盖证书：手机链接探测与后台证书监视线程会并发调用 ensure_cert。
_CERT_LOCK = threading.RLock()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """先写同目录临时文件再原子替换，避免 HTTPS 服务在重签瞬间读到半截 PEM。"""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _not_after(cert: x509.Certificate) -> datetime:
    value = getattr(cert, "not_valid_after_utc", None)
    if value is not None:
        return value
    return cert.not_valid_after.replace(tzinfo=timezone.utc)


def _write_private_key(path: Path, key) -> None:
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    _atomic_write_bytes(path, pem)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _load_cert(path: Path) -> x509.Certificate | None:
    try:
        return x509.load_pem_x509_certificate(path.read_bytes())
    except Exception:
        return None


def _load_private_key(path: Path):
    try:
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    except Exception:
        return None


def _public_key_der(key_obj) -> bytes:
    return key_obj.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def _signature_valid_for_cert(cert: x509.Certificate, ca_cert: x509.Certificate) -> bool:
    """验证证书 issuer 匹配且签名确实由给定 CA 私钥对应公钥签发（而不只是主题字符串相等）。"""
    if cert.issuer != ca_cert.subject:
        return False
    try:
        ca_cert.public_key().verify(
            cert.signature,
            cert.tbs_certificate_bytes,
            padding.PKCS1v15(),
            cert.signature_hash_algorithm,
        )
        return True
    except Exception:
        return False


def _ensure_ca(cert_dir: Path) -> tuple[x509.Certificate, object]:
    ca_cert_path = cert_dir / CA_CERT_NAME
    ca_key_path = cert_dir / CA_KEY_NAME
    ca_cert = _load_cert(ca_cert_path) if ca_cert_path.is_file() and ca_key_path.is_file() else None
    if ca_cert is not None:
        ca_key = _load_private_key(ca_key_path)
        try:
            if (
                ca_key is not None
                and _not_after(ca_cert) > _now() + timedelta(days=30)
                and ca_cert.subject == ca_cert.issuer
                and _public_key_der(ca_cert.public_key()) == _public_key_der(ca_key.public_key())
                and _signature_valid_for_cert(ca_cert, ca_cert)
            ):
                return ca_cert, ca_key
        except Exception:
            pass

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "SiteAudit Local Root CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SiteAudit Local"),
        ]
    )
    now = _now()
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
    )
    ca_cert = builder.sign(private_key=ca_key, algorithm=hashes.SHA256())
    _atomic_write_bytes(ca_cert_path, ca_cert.public_bytes(serialization.Encoding.PEM))
    _write_private_key(ca_key_path, ca_key)
    return ca_cert, ca_key


def _desired_dns_names(extra_dns: list[str] | None = None) -> list[str]:
    names = ["localhost"]
    try:
        host = socket.gethostname()
        if host and host.lower() not in ("localhost",):
            names.append(host)
    except OSError:
        pass
    # 手动填写的域名（仅当用户在弹窗中手动生成 HTTPS 链接时传入）
    for name in extra_dns or []:
        value = str(name or "").strip()
        if value and value.lower() not in {n.lower() for n in names}:
            names.append(value)
    return names


def _desired_ip_addresses(extra_ips: list[str] | None = None) -> list[str]:
    ips: list[str] = ["127.0.0.1", "::1"]
    for ip in list(get_lan_ips()) + list(extra_ips or []):
        if ip and ip not in ips:
            ips.append(ip)
    return ips


def _leaf_covers(cert: x509.Certificate, dns_names: list[str], ips: list[str]) -> bool:
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return False
    cert_dns = set(san.get_values_for_type(x509.DNSName))
    cert_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
    if not set(dns_names).issubset(cert_dns):
        return False
    for ip in ips:
        try:
            if str(ipaddress.ip_address(ip)) not in cert_ips:
                return False
        except ValueError:
            return False
    return True


def ensure_cert(
    cert_dir: str | Path,
    extra_ips: list[str] | None = None,
    extra_dns: list[str] | None = None,
) -> dict[str, Path]:
    """确保本地 CA 与服务器证书存在且覆盖当前局域网 IP（含手动指定主机）；返回各 PEM 文件路径。"""
    with _CERT_LOCK:
        return _ensure_cert_locked(cert_dir, extra_ips=extra_ips, extra_dns=extra_dns)


def _ensure_cert_locked(
    cert_dir: str | Path,
    extra_ips: list[str] | None = None,
    extra_dns: list[str] | None = None,
) -> dict[str, Path]:
    cert_dir = Path(cert_dir)
    cert_dir.mkdir(parents=True, exist_ok=True)
    ca_cert_path = cert_dir / CA_CERT_NAME
    ca_key_path = cert_dir / CA_KEY_NAME
    server_cert_path = cert_dir / SERVER_CERT_NAME
    server_key_path = cert_dir / SERVER_KEY_NAME

    ca_cert, ca_key = _ensure_ca(cert_dir)
    dns_names = _desired_dns_names(extra_dns)
    ips = _desired_ip_addresses(extra_ips)
    server_cert = _load_cert(server_cert_path) if server_cert_path.is_file() and server_key_path.is_file() else None
    needs_leaf = True
    if server_cert is not None:
        try:
            srv_key = _load_private_key(server_key_path)
            if (
                srv_key is not None
                and _public_key_der(server_cert.public_key()) == _public_key_der(srv_key.public_key())
                and _not_after(server_cert) > _now() + timedelta(days=7)
                and _leaf_covers(server_cert, dns_names, ips)
                and _signature_valid_for_cert(server_cert, ca_cert)
            ):
                needs_leaf = False
        except Exception:
            needs_leaf = True

    if needs_leaf:
        leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = _now()
        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COMMON_NAME, "SiteAudit Local (LAN)"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SiteAudit Local"),
            ]
        )
        san_entries: list[x509.GeneralName] = [x509.DNSName(name) for name in dns_names]
        for ip in ips:
            try:
                san_entries.append(x509.IPAddress(ipaddress.ip_address(ip)))
            except ValueError:
                continue
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(ca_cert.subject)
            .public_key(leaf_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=True,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_cert.public_key()),
                critical=False,
            )
        )
        server_cert = builder.sign(private_key=ca_key, algorithm=hashes.SHA256())
        _atomic_write_bytes(server_cert_path, server_cert.public_bytes(serialization.Encoding.PEM))
        _write_private_key(server_key_path, leaf_key)

    return {
        "ca_cert": ca_cert_path,
        "ca_key": ca_key_path,
        "server_cert": server_cert_path,
        "server_key": server_key_path,
        "dns_names": dns_names,
        "ips": ips,
    }


def cert_fingerprint(cert_path: str | Path) -> str:
    cert = _load_cert(Path(cert_path))
    if cert is None:
        return ""
    return cert.fingerprint(hashes.SHA256()).hex(":").upper()
