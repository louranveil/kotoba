"""Descarga de ficheros de datos con caché local, manifiesto y actualización condicional.

Cada fichero descargado va acompañado de un manifiesto `<nombre>.json` con su URL, su SHA-256, su
tamaño y las cabeceras `Last-Modified` y `ETag` del servidor. El manifiesto sirve para reproducir y
auditar la construcción, y para preguntar al servidor solo si el fichero cambió (`If-None-Match` e
`If-Modified-Since`), de modo que una actualización sin cambios no vuelve a descargar nada.

EDRDG no publica sumas de verificación de sus ficheros: el SHA-256 registrado es el de lo que se
descargó, no se contrasta con el editor.
"""

import hashlib
import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from kotoba import __version__

_CHUNK_SIZE = 1024 * 1024
DEFAULT_TIMEOUT = 60.0


class DownloadError(Exception):
    """No se pudo descargar o guardar el fichero."""


@dataclass(frozen=True)
class Manifest:
    """Registro de un fichero descargado."""

    url: str
    filename: str
    sha256: str
    size: int
    last_modified: str | None
    etag: str | None
    downloaded_at: str
    checked_at: str


@dataclass(frozen=True)
class Download:
    """Resultado de `fetch`: dónde está el fichero y si hubo bytes nuevos."""

    path: Path
    manifest: Manifest
    changed: bool


def default_user_agent() -> str:
    return f"kotoba/{__version__}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def manifest_path(path: Path) -> Path:
    return path.with_name(path.name + ".json")


def read_manifest(path: Path) -> Manifest | None:
    """Lee el manifiesto de un fichero descargado, o None si falta o está dañado."""
    try:
        data = json.loads(manifest_path(path).read_text(encoding="utf-8"))
        return Manifest(**data)
    except (OSError, ValueError, TypeError):
        return None


def _write_manifest(path: Path, manifest: Manifest) -> None:
    target = manifest_path(path)
    temporary = target.with_name(target.name + ".part")
    temporary.write_text(json.dumps(asdict(manifest), indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)


def _filename_from_url(url: str) -> str:
    name = Path(urllib.parse.urlparse(url).path).name
    if not name:
        raise DownloadError(f"no se puede obtener un nombre de fichero de {url!r}")
    return name


def _stream_to_file(response, destination: Path) -> tuple[str, int]:
    """Copia la respuesta a un fichero temporal y devuelve (sha256, tamaño)."""
    digest = hashlib.sha256()
    size = 0
    with open(destination, "wb") as handle:
        while chunk := response.read(_CHUNK_SIZE):
            handle.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def fetch(
    url: str,
    directory: Path,
    *,
    refresh: bool = False,
    user_agent: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    allow_insecure: bool = False,
) -> Download:
    """Devuelve el fichero de `url` en `directory`, descargándolo solo si hace falta.

    - Sin `refresh`, un fichero ya descargado con manifiesto se reutiliza sin tocar la red.
    - Con `refresh`, se pregunta al servidor si cambió y solo se descarga si es así.
    - Solo se aceptan URLs https, salvo con `allow_insecure` (pensado para pruebas locales).
    """
    scheme = urllib.parse.urlparse(url).scheme
    if scheme != "https" and not (allow_insecure and scheme == "http"):
        raise DownloadError(f"solo se aceptan URLs https, se recibió {url!r}")

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    filename = _filename_from_url(url)
    path = directory / filename
    cached = read_manifest(path) if path.is_file() else None
    if cached is not None and cached.url != url:
        cached = None  # el fichero venía de otra URL: no sirve para las cabeceras condicionales

    if cached is not None and not refresh:
        return Download(path=path, manifest=cached, changed=False)

    headers = {"User-Agent": user_agent or default_user_agent()}
    if cached is not None:
        if cached.etag:
            headers["If-None-Match"] = cached.etag
        if cached.last_modified:
            headers["If-Modified-Since"] = cached.last_modified
    request = urllib.request.Request(url, headers=headers)

    temporary = path.with_name(path.name + ".part")
    try:
        try:
            response = urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 304 and cached is not None:
                manifest = Manifest(**{**asdict(cached), "checked_at": _now()})
                _write_manifest(path, manifest)
                return Download(path=path, manifest=manifest, changed=False)
            raise DownloadError(f"{url}: HTTP {error.code} {error.reason}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise DownloadError(f"{url}: {error}") from error

        with response:
            expected = response.headers.get("Content-Length")
            try:
                sha256, size = _stream_to_file(response, temporary)
            except (http.client.HTTPException, OSError) as error:
                raise DownloadError(f"{url}: transferencia interrumpida ({error})") from error
            if expected is not None and int(expected) != size:
                raise DownloadError(f"{url}: se recibieron {size} bytes y se esperaban {expected}")
            now = _now()
            manifest = Manifest(
                url=url,
                filename=filename,
                sha256=sha256,
                size=size,
                last_modified=response.headers.get("Last-Modified"),
                etag=response.headers.get("ETag"),
                downloaded_at=now,
                checked_at=now,
            )
        os.replace(temporary, path)
        _write_manifest(path, manifest)
        return Download(path=path, manifest=manifest, changed=True)
    finally:
        temporary.unlink(missing_ok=True)
