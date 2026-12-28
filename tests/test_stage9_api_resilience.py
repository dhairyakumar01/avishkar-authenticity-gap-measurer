"""Phase 9 Stage 9 deterministic tests for Hugging Face Hub retry/backoff and error isolation."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from authenticity_gap.web import huggingface_service as hfs


def _mock_resp(status: int, json_data=None, text: str = ""):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.json.return_value = json_data if json_data is not None else []
    r.close.return_value = None
    return r


def test_search_retries_transient_502_then_succeeds():
    calls = [_mock_resp(502, text="bad gateway"), _mock_resp(200, json_data=[{"id": "org/ds", "tags": []}])]
    with patch.object(hfs.requests, "get", side_effect=calls) as mock_get, patch.object(hfs.time, "sleep"):
        out = hfs.search_public_tabular_datasets("Banking", limit=5)
    assert mock_get.call_count == 2
    assert len(out) == 1
    assert out[0]["repo_id"] == "org/ds"


def test_search_raises_clean_error_on_persistent_502():
    calls = [_mock_resp(502, text="bad gateway")] * 3
    with patch.object(hfs.requests, "get", side_effect=calls) as mock_get, patch.object(hfs.time, "sleep"):
        with pytest.raises(hfs.HuggingFaceServiceError, match="502"):
            hfs.search_public_tabular_datasets("Banking", limit=5)
    assert mock_get.call_count == 3


def test_inspect_does_not_retry_404():
    with patch.object(hfs.requests, "get", return_value=_mock_resp(404)) as mock_get:
        with pytest.raises(hfs.DatasetNotAccessibleError):
            hfs.inspect_repository_files("missing/repo")
    assert mock_get.call_count == 1


def test_search_retries_timeout_and_raises_clear_error():
    with patch.object(hfs.requests, "get", side_effect=requests.exceptions.Timeout("boom")) as mock_get, patch.object(hfs.time, "sleep"):
        with pytest.raises(hfs.HuggingFaceServiceError, match="timed out"):
            hfs.search_public_tabular_datasets("Banking", limit=5)
    assert mock_get.call_count == 3
