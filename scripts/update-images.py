#!/usr/bin/env python3
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

NAMESPACE = "pedrogiraldi"
IMAGE_ENV_VARS = {
    "sax-alertas": "ALERTAS_IMG",
    "sax-ia": "IA_IMG",
    "sax-front": "FRONT_IMG",
    "sax-back": "BACK_IMG",
    "sax-db": "DB_IMG",
}
REPOSITORIES = tuple(IMAGE_ENV_VARS)
API_URL = f"https://hub.docker.com/v2/repositories/{NAMESPACE}/{{repository}}/tags?page_size=100"
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "iac" / "Ansible" / "images.yml"
ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
ENV_LINE_PATTERN = re.compile(
    r"^(?P<indent>\s*)(?P<export>export\s+)?"
    r"(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*=.*$"
)
REQUEST_TIMEOUT = 30


def fetch_json(url):
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "sax-images-updater",
        },
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return json.load(response)
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        raise RuntimeError(f"failed to fetch {url}: {error}") from error


def parse_timestamp(value):
    if not value:
        return None
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp


def get_latest_tag(repository):
    url = API_URL.format(repository=repository)
    seen_urls = set()
    latest = None

    while url:
        if url in seen_urls:
            raise RuntimeError(f"pagination loop detected for {repository}")
        seen_urls.add(url)

        payload = fetch_json(url)
        results = payload.get("results")
        if not isinstance(results, list):
            raise RuntimeError(f"unexpected API response for {repository} at {url}")

        for tag in results:
            if tag.get("tag_status", "active") != "active":
                continue

            name = tag.get("name")
            timestamp = parse_timestamp(
                tag.get("tag_last_pushed") or tag.get("last_updated")
            )
            if not name or timestamp is None:
                continue

            if latest is None or timestamp > latest[0]:
                latest = (timestamp, name)

        next_url = payload.get("next")
        url = urljoin(url, next_url) if next_url else None

    if latest is None:
        raise RuntimeError(f"no active tags with a push date found for {repository}")

    return latest[1]


def atomic_write(path, content, default_mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = path.stat().st_mode & 0o777 if path.exists() else None

    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as temporary_file:
        temporary_file.write(content)
        temporary_path = Path(temporary_file.name)

    try:
        temporary_path.chmod(
            existing_mode if existing_mode is not None else default_mode
        )
        os.replace(temporary_path, path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def write_images(images):
    content = "images:\n" + "".join(
        f"  {repository}: {image}\n" for repository, image in images.items()
    )
    atomic_write(OUTPUT_PATH, content)


def write_env_images(images):
    updates = {
        IMAGE_ENV_VARS[repository]: image
        for repository, image in images.items()
        if repository in IMAGE_ENV_VARS
    }
    existing = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    lines = []
    updated_keys = set()

    for line in existing.splitlines():
        match = ENV_LINE_PATTERN.match(line)
        if match and match.group("key") in updates:
            key = match.group("key")
            export = "export " if match.group("export") else ""
            lines.append(f"{match.group('indent')}{export}{key}={updates[key]}")
            updated_keys.add(key)
        else:
            lines.append(line)

    missing = [
        f"{key}={value}"
        for key, value in updates.items()
        if key not in updated_keys
    ]
    if missing:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(missing)

    content = "\n".join(lines) + "\n" if lines else ""
    atomic_write(ENV_PATH, content, default_mode=0o600)


def main():
    images = {}
    for repository in REPOSITORIES:
        tag = get_latest_tag(repository)
        images[repository] = f"{NAMESPACE}/{repository}:{tag}"
        print(f"{repository}: {images[repository]}")

    write_images(images)
    write_env_images(images)
    print(f"wrote {OUTPUT_PATH}")
    print(f"updated {ENV_PATH}")


if __name__ == "__main__":
    main()
