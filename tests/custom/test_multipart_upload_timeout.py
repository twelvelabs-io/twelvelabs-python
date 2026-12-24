from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from twelvelabs.wrapper.multipart_upload_client_wrapper import (
    AsyncMultipartUploadClientWrapper,
    MultipartUploadClientWrapper,
    UploadError,
)


def _make_sync_wrapper() -> MultipartUploadClientWrapper:
    return MultipartUploadClientWrapper.__new__(MultipartUploadClientWrapper)


def _make_async_wrapper() -> AsyncMultipartUploadClientWrapper:
    return AsyncMultipartUploadClientWrapper.__new__(AsyncMultipartUploadClientWrapper)


class _AsyncChunkIter:
    def __init__(self, chunks):
        self._iter = iter(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


def test_sync_wait_for_upload_completion_times_out_when_get_status_fails() -> None:
    wrapper = _make_sync_wrapper()
    err = RuntimeError("503 service unavailable")
    wrapper.get_status = MagicMock(side_effect=err)

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[0.0, 0.4, 1.1],
    ):
        with patch("twelvelabs.wrapper.multipart_upload_client_wrapper.time.sleep") as mock_sleep:
            with pytest.raises(UploadError, match="timed out after 1.0 seconds") as exc_info:
                wrapper.wait_for_upload_completion(
                    "upload-123",
                    sleep_interval=5.0,
                    max_wait_time=1.0,
                )

    assert exc_info.value.__cause__ is err
    assert wrapper.get_status.call_count == 2
    mock_sleep.assert_called_once_with(pytest.approx(0.6))


def test_sync_wait_for_upload_completion_recovers_after_transient_error() -> None:
    wrapper = _make_sync_wrapper()
    done_chunk = MagicMock(status="completed", index=1)
    wrapper.get_status = MagicMock(side_effect=[RuntimeError("transient"), [done_chunk]])

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[0.0, 0.2],
    ):
        with patch("twelvelabs.wrapper.multipart_upload_client_wrapper.time.sleep") as mock_sleep:
            result = wrapper.wait_for_upload_completion(
                "upload-123",
                sleep_interval=0.5,
                max_wait_time=5.0,
            )

    assert result.status == "completed"
    assert result.completed_chunks == 1
    mock_sleep.assert_called_once_with(pytest.approx(0.5))


def test_sync_wait_for_upload_completion_times_out_while_in_progress() -> None:
    wrapper = _make_sync_wrapper()
    pending_chunk = MagicMock(status="pending", index=1)
    wrapper.get_status = MagicMock(return_value=[pending_chunk])

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[0.0, 0.5, 1.0],
    ):
        with patch("twelvelabs.wrapper.multipart_upload_client_wrapper.time.sleep") as mock_sleep:
            with pytest.raises(UploadError, match="timed out after 1.0 seconds") as exc_info:
                wrapper.wait_for_upload_completion(
                    "upload-123",
                    sleep_interval=2.0,
                    max_wait_time=1.0,
                )

    assert exc_info.value.__cause__ is None
    assert wrapper.get_status.call_count == 2
    mock_sleep.assert_called_once_with(pytest.approx(0.5))


def test_sync_wait_for_upload_completion_validates_max_wait_time() -> None:
    wrapper = _make_sync_wrapper()
    with pytest.raises(ValueError, match="max_wait_time must be non-negative"):
        wrapper.wait_for_upload_completion("upload-123", max_wait_time=-1.0)


def test_sync_wait_for_upload_completion_zero_max_wait_time_raises_immediately() -> None:
    wrapper = _make_sync_wrapper()
    wrapper.get_status = MagicMock(side_effect=RuntimeError("500"))

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[10.0, 10.0],
    ):
        with patch("twelvelabs.wrapper.multipart_upload_client_wrapper.time.sleep") as mock_sleep:
            with pytest.raises(UploadError, match="timed out after 0.0 seconds"):
                wrapper.wait_for_upload_completion("upload-123", max_wait_time=0.0)

    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_async_wait_for_upload_completion_times_out_when_get_status_fails() -> None:
    wrapper = _make_async_wrapper()
    err = RuntimeError("network down")
    wrapper.get_status = AsyncMock(side_effect=err)

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[0.0, 0.3, 1.2],
    ):
        with patch(
            "twelvelabs.wrapper.multipart_upload_client_wrapper.asyncio.sleep",
            new_callable=AsyncMock,
        ) as mock_sleep:
            with pytest.raises(UploadError, match="timed out after 1.0 seconds") as exc_info:
                await wrapper.wait_for_upload_completion(
                    "upload-456",
                    sleep_interval=5.0,
                    max_wait_time=1.0,
                )

    assert exc_info.value.__cause__ is err
    assert wrapper.get_status.await_count == 2
    mock_sleep.assert_awaited_once_with(pytest.approx(0.7))


@pytest.mark.asyncio
async def test_async_wait_for_upload_completion_recovers_after_transient_error() -> None:
    wrapper = _make_async_wrapper()
    done_chunk = MagicMock(status="completed", index=1)
    wrapper.get_status = AsyncMock(
        side_effect=[RuntimeError("transient"), _AsyncChunkIter([done_chunk])]
    )

    with patch(
        "twelvelabs.wrapper.multipart_upload_client_wrapper.time.monotonic",
        side_effect=[0.0, 0.2],
    ):
        with patch(
            "twelvelabs.wrapper.multipart_upload_client_wrapper.asyncio.sleep",
            new_callable=AsyncMock,
        ) as mock_sleep:
            result = await wrapper.wait_for_upload_completion(
                "upload-456",
                sleep_interval=0.5,
                max_wait_time=5.0,
            )

    assert result.status == "completed"
    assert result.completed_chunks == 1
    mock_sleep.assert_awaited_once_with(pytest.approx(0.5))


@pytest.mark.asyncio
async def test_async_wait_for_upload_completion_validates_max_wait_time() -> None:
    wrapper = _make_async_wrapper()
    with pytest.raises(ValueError, match="max_wait_time must be non-negative"):
        await wrapper.wait_for_upload_completion("upload-456", max_wait_time=-1.0)
