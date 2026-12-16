"""Embed a detached CMS signature and preserve the signed PDF byte ranges."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from core.security.key_files import write_key_once

from .pdf import BYTE_RANGE, SIGNATURE_BYTES, SIGNATURE_CONTENTS


class PdfSigningError(Exception):
    pass


def _openssl(*args: str, data: bytes | None = None) -> bytes:
    try:
        completed = subprocess.run(
            ["openssl", *args], input=data, capture_output=True, check=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise PdfSigningError("OpenSSL could not complete the PDF signature operation") from error
    return completed.stdout


class PdfSigner:
    def __init__(self, directory: Path):
        self.identity = directory / "pdf-signing.pem"

    def ensure_identity(self) -> None:
        if self.identity.is_file():
            return
        with TemporaryDirectory(prefix="harp-pdf-signing-") as directory:
            cert, key = Path(directory) / "cert.pem", Path(directory) / "key.pem"
            _openssl(
                "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "3650",
                "-subj", "/CN=Harp Document Signing", "-addext", "keyUsage=critical,digitalSignature",
                "-addext", "basicConstraints=critical,CA:FALSE", "-out", str(cert), "-keyout", str(key),
            )
            try:
                write_key_once(self.identity, cert.read_bytes() + key.read_bytes())
            except FileExistsError:
                # A concurrent export already initialized the shared signing identity.
                pass
            except OSError as error:
                raise PdfSigningError("The PDF signing identity could not be saved") from error

    def certificate(self) -> bytes:
        self.ensure_identity()
        return _openssl("x509", "-in", str(self.identity), "-outform", "PEM")

    def sign(self, pdf: bytes) -> bytes:
        self.ensure_identity()
        if pdf.count(BYTE_RANGE) != 1 or pdf.count(SIGNATURE_CONTENTS) != 1:
            raise PdfSigningError("Invalid PDF signature reservation")
        start = pdf.index(SIGNATURE_CONTENTS)
        end = start + len(SIGNATURE_CONTENTS)
        ranges = f"/ByteRange [0 {start:10d} {end:10d} {len(pdf) - end:10d}]".encode()
        if len(ranges) != len(BYTE_RANGE):
            raise PdfSigningError("The PDF is too large to sign")
        unsigned = pdf.replace(BYTE_RANGE, ranges, 1)
        signature = _openssl(
            "cms", "-sign", "-binary", "-outform", "DER", "-signer", str(self.identity),
            "-inkey", str(self.identity), "-md", "sha256", "-nosmimecap",
            data=unsigned[:start] + unsigned[end:],
        )
        if not signature or len(signature) > SIGNATURE_BYTES:
            raise PdfSigningError("The PDF signature exceeds its reservation")
        return unsigned[:start + 1] + signature.hex().upper().encode().ljust(SIGNATURE_BYTES * 2, b"0") + unsigned[end - 1:]
