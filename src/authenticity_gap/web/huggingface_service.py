"""
Hugging Face Hub Dataset Discovery & Retrieval Service for Avishkar.
Provides verified public tabular dataset search, repository tree inspection,
and controlled safe reference file retrieval.
"""

from __future__ import annotations

import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
CACHE_DIR = BASE_DIR / "data" / "cache" / "hf_reference"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

HF_API_BASE = "https://huggingface.co/api/datasets"
HF_RESOLVE_BASE = "https://huggingface.co/datasets"

# Strict safety constraints (synchronized with AVISHKAR_MAX_UPLOAD_MB; default 15 MB for Free Tier)
def get_max_download_bytes() -> int:
    try:
        mb = max(1, int(os.environ.get("AVISHKAR_MAX_UPLOAD_MB", "15")))
    except ValueError:
        mb = 15
    return mb * 1024 * 1024


MAX_DOWNLOAD_BYTES = get_max_download_bytes()
REQUEST_TIMEOUT_SECONDS = 15
MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 0.5
RETRYABLE_STATUS_CODES = {500, 502, 503, 504, 429}
SUPPORTED_TABULAR_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xls", ".parquet"}


def _get_with_retry(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    stream: bool = False,
    timeout: int = REQUEST_TIMEOUT_SECONDS,
    max_retries: int = MAX_RETRIES,
    backoff: float = RETRY_BACKOFF_SECONDS,
) -> requests.Response:
    """
    Execute an HTTP GET with bounded retries and exponential backoff on
    transient 5xx/429 errors and connection failures. Never masks final failure.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(url, params=params, stream=stream, timeout=timeout)
            if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_retries:
                if stream:
                    resp.close()
                time.sleep(backoff * (2 ** attempt))
                continue
            return resp
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(backoff * (2 ** attempt))
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise HuggingFaceServiceError("HTTP request failed after retries.")


class HuggingFaceServiceError(Exception):
    """Base exception for Hugging Face integration issues."""
    pass


class DatasetTooLargeError(HuggingFaceServiceError):
    """Raised when candidate file exceeds the download limit."""
    pass


class DatasetNotAccessibleError(HuggingFaceServiceError):
    """Raised when candidate repository is gated, private, or not found."""
    pass


def _sanitize_string(s: str) -> str:
    """Sanitize strings for safe filesystem caching."""
    return re.sub(r"[^a-zA-Z0-9_\-\.]", "_", s)


def search_public_tabular_datasets(
    domain: str,
    query: Optional[str] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    """
    Search Hugging Face Hub for publicly accessible tabular datasets matching domain and query.
    Only returns verified public repositories; filters out gated and private repos.
    """
    domain_terms = {
        "banking": "banking finance",
        "finance": "finance tabular",
        "healthcare": "healthcare clinical tabular",
        "education": "education student",
        "retail and e-commerce": "ecommerce retail sales",
        "retail": "retail ecommerce",
        "employment": "employment salary hr tabular",
        "government and public services": "census public government",
        "government": "government public services",
        "environment": "environment climate weather tabular",
    }

    clean_domain = (domain or "").strip().lower()
    base_search = domain_terms.get(clean_domain, clean_domain)

    if query and query.strip():
        search_query = f"{query.strip()} {clean_domain}"
    else:
        search_query = base_search or "tabular"

    params: Dict[str, Any] = {
        "search": search_query,
        "limit": min(max(limit, 5), 50),
        "full": "false",
    }

    try:
        resp = _get_with_retry(HF_API_BASE, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
        if resp.status_code != 200:
            raise HuggingFaceServiceError(f"Hugging Face API returned status {resp.status_code}: {resp.text}")
        raw_items = resp.json()
    except requests.exceptions.Timeout:
        raise HuggingFaceServiceError("Hugging Face API request timed out after 15 seconds.")
    except requests.exceptions.RequestException as e:
        raise HuggingFaceServiceError(f"Failed to communicate with Hugging Face API: {str(e)}")

    candidates = []
    for item in raw_items:
        # Exclude private, gated, or disabled datasets
        if item.get("private") or item.get("gated") or item.get("disabled"):
            continue

        repo_id = item.get("id")
        if not repo_id:
            continue

        tags = item.get("tags") or []
        
        # Check license tag if present
        license_name = "Unknown / Community"
        for t in tags:
            if t.startswith("license:"):
                license_name = t.split(":", 1)[1]
                break

        # Check format tags
        format_tags = [t.split(":", 1)[1] for t in tags if t.startswith("format:")]
        size_categories = [t.split(":", 1)[1] for t in tags if t.startswith("size_categories:")]

        candidates.append({
            "repo_id": repo_id,
            "name": repo_id.split("/")[-1] if "/" in repo_id else repo_id,
            "author": item.get("author") or (repo_id.split("/")[0] if "/" in repo_id else "Community"),
            "description": item.get("description") or "No description provided by repository author.",
            "downloads": item.get("downloads", 0),
            "likes": item.get("likes", 0),
            "license": license_name,
            "formats": format_tags if format_tags else ["tabular"],
            "size_category": size_categories[0] if size_categories else "Unknown",
            "last_modified": item.get("lastModified"),
            "source_url": f"https://huggingface.co/datasets/{repo_id}",
        })

    return candidates


def inspect_repository_files(repo_id: str) -> Dict[str, Any]:
    """
    Inspect the repository tree on Hugging Face Hub to verify downloadable tabular files.
    """
    clean_repo_id = urllib.parse.quote(repo_id.strip(), safe="/")
    tree_url = f"{HF_API_BASE}/{clean_repo_id}/tree/main"

    try:
        resp = _get_with_retry(tree_url, timeout=REQUEST_TIMEOUT_SECONDS)
        if resp.status_code == 404:
            raise DatasetNotAccessibleError(f"Repository '{repo_id}' was not found on Hugging Face Hub.")
        if resp.status_code == 403 or resp.status_code == 401:
            raise DatasetNotAccessibleError(f"Repository '{repo_id}' requires authentication or is gated.")
        if resp.status_code != 200:
            raise HuggingFaceServiceError(f"Hugging Face tree API returned status {resp.status_code}")
        tree_entries = resp.json()
    except requests.exceptions.Timeout:
        raise HuggingFaceServiceError("Hugging Face repository inspection timed out.")
    except requests.exceptions.RequestException as e:
        raise HuggingFaceServiceError(f"Failed to inspect repository files: {str(e)}")

    tabular_files = []
    max_download_bytes = get_max_download_bytes()
    for entry in tree_entries:
        if entry.get("type") != "file":
            continue
        path_str = entry.get("path", "")
        suffix = Path(path_str).suffix.lower()
        if suffix in SUPPORTED_TABULAR_EXTENSIONS:
            size_bytes = entry.get("size")
            tabular_files.append({
                "path": path_str,
                "filename": Path(path_str).name,
                "extension": suffix,
                "size_bytes": size_bytes,
                "is_size_ok": (size_bytes <= max_download_bytes) if size_bytes is not None else True,
            })

    return {
        "repo_id": repo_id,
        "source_url": f"https://huggingface.co/datasets/{repo_id}",
        "total_files": len(tree_entries),
        "tabular_files": tabular_files,
        "has_supported_file": len(tabular_files) > 0,
    }


def retrieve_reference_dataset_file(
    repo_id: str,
    file_path: Optional[str] = None,
) -> Tuple[bytes, str, Dict[str, Any]]:
    """
    Safely download a supported tabular data file from the candidate Hugging Face repository.
    Enforces maximum size limits (25MB), connection timeouts, and stream inspection.
    Returns: (file_bytes, filename, metadata)
    """
    inspection = inspect_repository_files(repo_id)
    tabular_files = inspection["tabular_files"]

    if not tabular_files:
        raise HuggingFaceServiceError(
            f"Repository '{repo_id}' does not contain any directly accessible tabular files ({', '.join(SUPPORTED_TABULAR_EXTENSIONS)})."
        )

    # If file_path is specified, find that specific file; otherwise choose the primary CSV/tabular file
    chosen_file = None
    if file_path:
        for f in tabular_files:
            if f["path"] == file_path or f["filename"] == file_path:
                chosen_file = f
                break
        if not chosen_file:
            raise HuggingFaceServiceError(f"File '{file_path}' not found among supported files in repository '{repo_id}'.")
    else:
        # Prefer CSV over others
        csv_files = [f for f in tabular_files if f["extension"] in {".csv", ".tsv"}]
        chosen_file = csv_files[0] if csv_files else tabular_files[0]

    # Pre-check size if known
    max_download_bytes = get_max_download_bytes()
    if chosen_file.get("size_bytes") and chosen_file["size_bytes"] > max_download_bytes:
        raise DatasetTooLargeError(
            f"File '{chosen_file['filename']}' ({chosen_file['size_bytes'] / (1024*1024):.1f} MB) "
            f"exceeds maximum allowed limit ({max_download_bytes // (1024*1024)} MB)."
        )

    target_path = chosen_file["path"]
    download_url = f"{HF_RESOLVE_BASE}/{repo_id}/resolve/main/{urllib.parse.quote(target_path)}"

    # Stream download with size guard
    try:
        with _get_with_retry(download_url, stream=True, timeout=REQUEST_TIMEOUT_SECONDS) as r:
            if r.status_code != 200:
                raise HuggingFaceServiceError(f"Download failed with status {r.status_code}")

            content_chunks = []
            downloaded_bytes = 0
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    downloaded_bytes += len(chunk)
                    if downloaded_bytes > max_download_bytes:
                        raise DatasetTooLargeError(
                            f"Download terminated: file size exceeded {max_download_bytes // (1024*1024)} MB limit."
                        )
                    content_chunks.append(chunk)

            file_bytes = b"".join(content_chunks)
    except requests.exceptions.Timeout:
        raise HuggingFaceServiceError("Download timed out after 15 seconds.")
    except requests.exceptions.RequestException as e:
        raise HuggingFaceServiceError(f"Network error during dataset retrieval: {str(e)}")

    # Cache file temporarily
    safe_name = f"{_sanitize_string(repo_id)}_{_sanitize_string(chosen_file['filename'])}"
    cached_path = CACHE_DIR / safe_name
    try:
        cached_path.write_bytes(file_bytes)
    except Exception:
        pass  # Non-fatal if local cache fails

    metadata = {
        "repo_id": repo_id,
        "file_path": target_path,
        "filename": chosen_file["filename"],
        "size_bytes": len(file_bytes),
        "source_url": download_url,
    }

    return file_bytes, chosen_file["filename"], metadata
