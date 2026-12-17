# -*- coding: utf-8 -*-
"""後端行為測試：標準主字幕導出、冪等覆蓋、離線轉換與串行批量佇列。

僅使用標準庫；不呼叫真實 Gemini API 或 FFmpeg。
"""
import os
import sys
import queue
import shutil
import tempfile
import unittest
import logging
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import transcribe_pro_v5_branch_04_branch_79 as backend


def _entry(start, text, end=None):
    return {
        "index": 1,
        "start": start,
        "end": end if end is not None else start + timedelta(seconds=2),
        "text": text,
    }


def _read(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


class CanonicalExportTests(unittest.TestCase):
    def test_lrc_minutes_do_not_wrap_and_centiseconds_round_up(self):
        entries = [
            _entry(timedelta(hours=1, minutes=2, seconds=3, milliseconds=456), "Line1\nLine2"),
            _entry(timedelta(seconds=1, milliseconds=995), "Rounded"),
            _entry(timedelta(minutes=59, seconds=59, milliseconds=995), "MinuteCarry"),
            _entry(timedelta(seconds=5), "   "),
        ]
        text = backend.serialize_lrc(entries)
        self.assertEqual(
            text,
            "[62:03.46]Line1 Line2\n[00:02.00]Rounded\n[60:00.00]MinuteCarry\n",
        )
        self.assertNotIn("[ar:", text)
        self.assertNotIn("[length:", text)

    def test_vtt_header_dot_timestamps_and_internal_newlines(self):
        entries = [
            _entry(timedelta(seconds=1, milliseconds=500), "First line\nSecond line"),
            _entry(timedelta(seconds=3), "   "),
            _entry(timedelta(seconds=4, milliseconds=25), "Last"),
        ]
        text = backend.serialize_vtt(entries)
        self.assertTrue(text.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:01.500 --> 00:00:03.500\nFirst line\nSecond line", text)
        self.assertIn("00:00:04.025 --> 00:00:06.025\nLast", text)
        self.assertNotIn("\ufeff", text)
        for line in text.splitlines():
            if "-->" in line:
                self.assertNotRegex(line, r"^\d+$")

    def test_export_is_utf8_without_bom_and_shares_stem(self):
        with tempfile.TemporaryDirectory() as tmp:
            canonical = "1\n00:00:01,000 --> 00:00:02,000\nHello\n\n"
            produced = backend.export_canonical_subtitle(canonical, tmp, "movie", ["srt", "lrc", "vtt"])
            self.assertEqual(set(produced), {"srt", "lrc", "vtt"})
            for fmt, path in produced.items():
                self.assertEqual(path, os.path.join(tmp, f"movie.{fmt}"))
                self.assertFalse(_read_bytes(path).startswith(b"\xef\xbb\xbf"))
            self.assertEqual(_read(produced["lrc"]), "[00:01.00]Hello\n")

    def test_repeated_export_overwrites_without_incrementing_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = backend.export_canonical_subtitle(
                "1\n00:00:01,000 --> 00:00:02,000\nOld\n\n", tmp, "movie", ["srt", "lrc"]
            )
            second = backend.export_canonical_subtitle(
                "1\n00:00:01,000 --> 00:00:02,000\nNew\n\n", tmp, "movie", ["srt", "lrc"]
            )
            self.assertEqual(first, second)
            self.assertEqual(
                sorted(os.listdir(tmp)), ["movie.lrc", "movie.srt"]
            )
            self.assertIn("New", _read(first["srt"]))
            self.assertNotIn("Old", _read(first["srt"]))

    def test_formats_must_be_non_empty_and_known(self):
        with self.assertRaises(ValueError):
            backend.normalize_export_formats([])
        with self.assertRaises(ValueError):
            backend.normalize_export_formats(["ass"])


class NamingAndOverwriteTests(unittest.TestCase):
    def _base_config(self, tmp, **overrides):
        config = SimpleNamespace(
            input_file=os.path.join(tmp, "media", "film.mp4"),
            temp_dir=os.path.join(tmp, "temp"),
            output_dir=os.path.join(tmp, "out"),
            log_dir=os.path.join(tmp, "logs"),
            chunk_duration=600,
            verbose=False,
            export_formats=["srt", "lrc", "vtt"],
            enable_report=False,
            keep_partial_audio=False,
            keep_prompt_file=False,
            media_duration_seconds=120,
        )
        for key, value in overrides.items():
            setattr(config, key, value)
        os.makedirs(config.temp_dir, exist_ok=True)
        os.makedirs(config.output_dir, exist_ok=True)
        return config

    def test_full_film_segment_set_uses_source_stem(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._base_config(
                tmp,
                multi_segments=[{"start_time": "00:00:00,000", "end_time": "00:02:00,000"}],
                merge_only=True,
            )
            parsed = backend._normalize_multi_segments_for_backend(config.multi_segments)
            self.assertTrue(backend.is_full_film_segment_set(config, parsed))
            self.assertEqual(backend.resolve_output_stem("film", True), "film")

            absolute_path = backend._multi_part_paths(
                config, "film", 1, 0, timedelta(0), timedelta(seconds=120), ""
            )[3]
            backend.write_text_atomically(
                absolute_path, "1\n00:00:01,000 --> 00:00:02,000\nFull film\n\n"
            )
            self.assertEqual(backend.run_multi_partial_transcription_task(config), 0)

            self.assertTrue(os.path.exists(os.path.join(config.output_dir, "film.srt")))
            self.assertTrue(os.path.exists(os.path.join(config.output_dir, "film.lrc")))
            self.assertTrue(os.path.exists(os.path.join(config.output_dir, "film.vtt")))
            self.assertFalse(os.path.exists(os.path.join(config.output_dir, "film_selected.srt")))

    def test_custom_segment_set_keeps_selected_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._base_config(
                tmp,
                multi_segments=[{"start_time": "00:00:00,000", "end_time": "00:01:00,000"}],
                merge_only=True,
            )
            parsed = backend._normalize_multi_segments_for_backend(config.multi_segments)
            self.assertFalse(backend.is_full_film_segment_set(config, parsed))
            self.assertEqual(backend.resolve_output_stem("film", False), "film_selected")

            absolute_path = backend._multi_part_paths(
                config, "film", 1, 0, timedelta(0), timedelta(seconds=60), ""
            )[3]
            backend.write_text_atomically(
                absolute_path, "1\n00:00:01,000 --> 00:00:02,000\nSegment\n\n"
            )
            self.assertEqual(backend.run_multi_partial_transcription_task(config), 0)
            self.assertTrue(os.path.exists(os.path.join(config.output_dir, "film_selected.srt")))
            self.assertFalse(os.path.exists(os.path.join(config.output_dir, "film.srt")))

    def test_merge_only_does_not_need_api_and_overwrites_same_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._base_config(tmp, merge_only=True)
            chunk_path = os.path.join(config.temp_dir, "film_600s_chunk_001.srt")
            backend.write_text_atomically(
                chunk_path, "1\n00:00:01,000 --> 00:00:02,000\nFirst\n\n"
            )
            for _ in range(2):
                self.assertEqual(backend.run_transcription_task(config), 0)
            self.assertEqual(
                sorted(os.listdir(config.output_dir)), ["film.lrc", "film.srt", "film.vtt"]
            )
            self.assertIn("First", _read(os.path.join(config.output_dir, "film.srt")))

    def test_task_closes_file_log_handler_before_returning(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._base_config(tmp, merge_only=True)
            backend.write_text_atomically(
                os.path.join(config.temp_dir, "film_600s_chunk_001.srt"),
                "1\n00:00:01,000 --> 00:00:02,000\nTest\n\n",
            )
            original_setup = backend.setup_logging
            handlers = []

            def capture_handlers(*args, **kwargs):
                original_setup(*args, **kwargs)
                handlers.extend(handler for handler in logging.root.handlers
                                if isinstance(handler, logging.FileHandler))

            with mock.patch.object(backend, "setup_logging", side_effect=capture_handlers):
                self.assertEqual(backend.run_transcription_task(config), 0)
            self.assertTrue(handlers)
            self.assertTrue(all(handler.stream is None or handler.stream.closed for handler in handlers))


class OfflineConversionTests(unittest.TestCase):
    def _make_tree(self, root):
        src = os.path.join(root, "src")
        sub = os.path.join(src, "sub")
        os.makedirs(sub)
        with open(os.path.join(src, "alpha.srt"), "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,000\nAlpha\n\n")
        with open(os.path.join(sub, "beta.srt"), "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:03,000 --> 00:00:04,000\nBeta\n\n")
        with open(os.path.join(src, "note.txt"), "w", encoding="utf-8") as handle:
            handle.write("not a subtitle")
        return src

    def test_convert_files_non_recursive_and_recursive(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._make_tree(tmp)
            out = os.path.join(tmp, "out")

            success, failures = backend.convert_srt_files([src], ["lrc", "vtt"], output_dir=out)
            self.assertEqual((success, failures), (1, []))
            self.assertEqual(sorted(os.listdir(out)), ["alpha.lrc", "alpha.vtt"])
            self.assertEqual(_read(os.path.join(out, "alpha.lrc")), "[00:01.00]Alpha\n")

            success, failures = backend.convert_srt_files(
                [src], ["lrc", "vtt"], output_dir=out, recursive=True
            )
            self.assertEqual((success, failures), (2, []))
            self.assertEqual(
                sorted(os.listdir(out)), ["alpha.lrc", "alpha.vtt", "beta.lrc", "beta.vtt"]
            )

    def test_convert_without_output_dir_writes_next_to_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._make_tree(tmp)
            success, failures = backend.convert_srt_files(
                [os.path.join(src, "alpha.srt")], ["vtt"]
            )
            self.assertEqual((success, failures), (1, []))
            self.assertTrue(os.path.exists(os.path.join(src, "alpha.vtt")))
            self.assertFalse(os.path.exists(os.path.join(src, "sub", "alpha.vtt")))

    def test_convert_reports_missing_and_non_srt_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.srt")
            note = os.path.join(tmp, "note.txt")
            with open(note, "w", encoding="utf-8") as handle:
                handle.write("x")
            success, failures = backend.convert_srt_files([missing, note], ["lrc"])
            self.assertEqual(success, 0)
            self.assertEqual([item[0] for item in failures], [missing, note])

    def test_cli_conversion_needs_no_api_key_or_ffmpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self._make_tree(tmp)
            out = os.path.join(tmp, "out")
            argv = [
                "prog", "--convert_srt", src, "--recursive",
                "--export_formats", "lrc,vtt", "--output_dir", out,
            ]
            with mock.patch.object(sys, "argv", argv):
                with self.assertRaises(SystemExit) as ctx:
                    backend.main_cli()
            self.assertEqual(ctx.exception.code, 0)
            self.assertTrue(os.path.exists(os.path.join(out, "alpha.lrc")))
            self.assertTrue(os.path.exists(os.path.join(out, "beta.vtt")))


class BatchQueueTests(unittest.TestCase):
    def _fake_api(self, split_records, fail_sources):
        def fake_split(input_file, temp_dir, chunk_duration_seconds, ffmpeg_executable, recreate=False):
            os.makedirs(temp_dir, exist_ok=True)
            split_records.append((input_file, temp_dir))
            fail_sources[temp_dir] = "bad" in input_file
            chunk_path = os.path.join(temp_dir, "chunk_001.mp3")
            with open(chunk_path, "wb") as handle:
                handle.write(b"0")
            return [chunk_path]

        def fake_transcribe(client, audio_path, prompt_text, model_name,
                            correction_threshold, overlap_tolerance, chunk_duration,
                            truncation_threshold, ffmpeg_executable, is_last_chunk=False,
                            max_retries=3, rate_limiter=None, retry_base=65, retry_cap=250,
                            use_inline=False):
            temp_dir = os.path.dirname(audio_path)
            srt_path = os.path.splitext(audio_path)[0] + ".srt"
            if fail_sources.get(temp_dir):
                return None, (5, 3, 2)
            backend.write_text_atomically(
                srt_path, "1\n00:00:00,000 --> 00:00:02,000\nHello\n\n"
            )
            return srt_path, (10, 6, 4)

        return fake_split, fake_transcribe

    def test_batch_is_serial_isolated_and_continues_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok_dir = os.path.join(tmp, "ok")
            bad_dir = os.path.join(tmp, "bad")
            os.makedirs(ok_dir)
            os.makedirs(bad_dir)
            ok_source = os.path.join(ok_dir, "dup.mp3")
            bad_source = os.path.join(bad_dir, "dup.mp3")
            for path in (ok_source, bad_source):
                with open(path, "wb") as handle:
                    handle.write(b"0")

            log_queue = queue.Queue()
            created_limiters = []

            class RecordingLimiter:
                def __init__(self, rpm):
                    self.rpm = rpm
                    created_limiters.append(self)

                def wait(self):
                    pass

            config = SimpleNamespace(
                input_files=[ok_source, bad_source],
                recursive=False,
                temp_dir=os.path.join(tmp, "temp"),
                output_dir=os.path.join(tmp, "out"),
                log_dir=os.path.join(tmp, "logs"),
                export_formats=["lrc", "vtt"],
                rpm=3,
                workers=1,
                verbose=False,
                prompt_text="",
                enable_report=False,
                keep_prompt_file=False,
                keep_partial_audio=False,
                chunk_duration=600,
                correction_threshold=6,
                overlap_tolerance=0.5,
                truncation_threshold=60,
                max_retries=1,
                retry_base=0,
                retry_cap=0,
                resume=False,
                recreate=False,
                merge_only=False,
                api_key="test",
                model_name="models/test",
                ffmpeg_path="ffmpeg",
                custom_base_url=None,
            )

            split_records = []
            fail_sources = {}
            fake_split, fake_transcribe = self._fake_api(split_records, fail_sources)
            with mock.patch.object(backend, "MinuteRateLimiter", RecordingLimiter), \
                    mock.patch.object(backend, "_make_client", lambda cfg: object()), \
                    mock.patch.object(backend, "split_audio", fake_split), \
                    mock.patch.object(backend, "transcribe_audio", fake_transcribe):
                exit_code = backend.run_batch_transcription_task(config, log_queue=log_queue)

            self.assertEqual(exit_code, 1)
            self.assertEqual([item[0] for item in split_records], [ok_source, bad_source])

            temp_dirs = [item[1] for item in split_records]
            self.assertEqual(len(temp_dirs), 2)
            self.assertNotEqual(temp_dirs[0], temp_dirs[1])
            for temp_dir in temp_dirs:
                self.assertTrue(os.path.isdir(temp_dir))
                self.assertTrue(os.path.abspath(temp_dir).startswith(
                    os.path.abspath(os.path.join(tmp, "temp")) + os.sep
                ))

            self.assertEqual(len(created_limiters), 1)
            self.assertTrue(os.path.exists(os.path.join(temp_dirs[0], "dup_canonical.srt")))
            self.assertFalse(os.path.exists(os.path.join(temp_dirs[1], "dup_canonical.srt")))

            self.assertEqual(
                sorted(os.listdir(config.output_dir)), ["dup.lrc", "dup.vtt"]
            )
            self.assertEqual(_read(os.path.join(config.output_dir, "dup.lrc")), "[00:00.00]Hello\n")

            messages = []
            while not log_queue.empty():
                messages.append(str(log_queue.get_nowait()))
            status_lines = [line for line in messages if "[BATCH_STATUS]" in line]
            self.assertEqual(len(status_lines), 4)
            self.assertTrue(any("state=transcribing" in line for line in status_lines))
            self.assertTrue(any("state=completed" in line for line in status_lines))
            self.assertTrue(any("state=failed" in line for line in status_lines))
            self.assertTrue(any("index=1 total=2" in line for line in status_lines))

            summary = [line for line in messages if "[BATCH_SUMMARY]" in line]
            self.assertEqual(len(summary), 1)
            self.assertIn("total=2 succeeded=1 failed=1", summary[0])
            self.assertIn("tokens_total=15", summary[0])

    def test_cli_batch_filters_and_dedupes_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "one.mp3")
            second = os.path.join(tmp, "two.wav")
            note = os.path.join(tmp, "note.txt")
            for path in (first, second, note):
                with open(path, "wb") as handle:
                    handle.write(b"0")

            captured = {}

            def fake_batch(config, log_queue=None):
                captured["files"] = list(config.input_files)
                return 0

            argv = ["prog", "--files", first, second, note, first]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(backend, "run_batch_transcription_task", fake_batch):
                with self.assertRaises(SystemExit) as ctx:
                    backend.main_cli()

            self.assertEqual(ctx.exception.code, 0)
            self.assertEqual(captured["files"], [first, second])

    def test_cli_batch_scans_directory_recursively(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = os.path.join(tmp, "sub")
            os.makedirs(sub)
            top = os.path.join(tmp, "top.m4a")
            nested = os.path.join(sub, "nested.mp4")
            skipped = os.path.join(sub, "skip.txt")
            for path in (top, nested, skipped):
                with open(path, "wb") as handle:
                    handle.write(b"0")

            captured = {}

            def fake_batch(config, log_queue=None):
                captured["files"] = list(config.input_files)
                return 0

            argv = ["prog", "--input_dir", tmp, "--recursive"]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(backend, "run_batch_transcription_task", fake_batch):
                with self.assertRaises(SystemExit) as ctx:
                    backend.main_cli()

            self.assertEqual(ctx.exception.code, 0)
            self.assertEqual(captured["files"], [top, nested])

    def test_cli_warns_before_same_stem_files_share_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            first_dir = os.path.join(tmp, "one")
            second_dir = os.path.join(tmp, "two")
            output_dir = os.path.join(tmp, "out")
            os.makedirs(first_dir)
            os.makedirs(second_dir)
            first = os.path.join(first_dir, "episode.mp3")
            second = os.path.join(second_dir, "episode.wav")
            for path in (first, second):
                with open(path, "wb") as handle:
                    handle.write(b"0")

            argv = ["prog", "--files", first, second, "--output_dir", output_dir]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(backend, "run_batch_transcription_task", return_value=0), \
                    self.assertLogs(level="WARNING") as captured:
                with self.assertRaises(SystemExit) as ctx:
                    backend.main_cli()

            self.assertEqual(ctx.exception.code, 0)
            self.assertTrue(any("[BATCH_OUTPUT_COLLISION]" in line for line in captured.output))


if __name__ == "__main__":
    unittest.main()
