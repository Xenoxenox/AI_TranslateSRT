"""GUI control-layer behavior for output formats and the batch queue."""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

try:
    import tkinter  # noqa: F401
except ModuleNotFoundError:
    tk = types.ModuleType("tkinter")
    ttk = types.ModuleType("tkinter.ttk")
    simpledialog = types.ModuleType("tkinter.simpledialog")
    filedialog = types.ModuleType("tkinter.filedialog")
    scrolledtext = types.ModuleType("tkinter.scrolledtext")
    messagebox = types.ModuleType("tkinter.messagebox")
    font = types.ModuleType("tkinter.font")

    class _Frame:
        pass

    class _Toplevel:
        pass

    class _Dialog:
        pass

    ttk.Frame = _Frame
    tk.Toplevel = _Toplevel
    simpledialog.Dialog = _Dialog
    tk.ttk = ttk
    tk.filedialog = filedialog
    tk.scrolledtext = scrolledtext
    tk.messagebox = messagebox
    tk.simpledialog = simpledialog
    tk.font = font
    tk.DISABLED = "disabled"
    tk.NORMAL = "normal"
    tk.LEFT = "left"
    tk.TOP = "top"
    tk.X = "x"
    tk.BOTH = "both"
    tk.END = "end"
    sys.modules.update({
        "tkinter": tk,
        "tkinter.ttk": ttk,
        "tkinter.simpledialog": simpledialog,
        "tkinter.filedialog": filedialog,
        "tkinter.scrolledtext": scrolledtext,
        "tkinter.messagebox": messagebox,
        "tkinter.font": font,
    })

gui = importlib.import_module("transcribe_pro_gui_v2_93")


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value
    def set(self, value):
        self.value = value




class _Widget:
    def __init__(self):
        self.packed = False
        self.state = None

    def pack(self, **kwargs):
        self.packed = True

    def pack_forget(self):
        self.packed = False

    def configure(self, **kwargs):
        self.state = kwargs.get("state", self.state)
class GuiQueueAndSettingsTests(unittest.TestCase):
    def test_legacy_settings_default_to_canonical_srt_and_derived_only_is_allowed(self):
        self.assertEqual(gui.export_formats_from_settings({}), ["srt"])
        self.assertEqual(
            gui.export_formats_from_settings({"export_srt": False, "export_lrc": True, "export_vtt": False}),
            ["lrc"],
        )
        self.assertEqual(
            gui.export_formats_from_settings({"export_srt": False, "export_lrc": False, "export_vtt": False}),
            ["srt"],
        )
        self.assertEqual(gui.ensure_export_format_selection([]), ["srt"])
        self.assertEqual(
            gui.batch_settings_from_settings({}),
            {"batch_recursive": False, "batch_resume": "恢復任務"},
        )
        self.assertEqual(
            gui.batch_settings_from_settings({"app_mode": "batch", "batch_recursive": True, "batch_resume": "重新開始"}),
            {"batch_recursive": True, "batch_resume": "重新開始"},
        )

    def test_format_settings_round_trip_boolean_choices(self):
        settings = gui.export_format_settings({
            "srt": _Var(False), "lrc": _Var(True), "vtt": _Var(True),
        })
        self.assertEqual(settings, {"export_srt": False, "export_lrc": True, "export_vtt": True})
        self.assertEqual(gui.export_formats_from_settings(settings), ["lrc", "vtt"])

    def test_batch_queue_deduplicates_reorders_and_marks_unstarted_items_aborted(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, name) for name in ("a.mp3", "b.mp3", "c.mp3")]
            queue = gui.BatchQueueModel(paths + [paths[0]])
            self.assertEqual(queue.add_paths([paths[0]]), 0)
            self.assertEqual(queue.paths(), paths)
            self.assertEqual(queue.move_down(0), 1)
            self.assertEqual(queue.paths(), [paths[1], paths[0], paths[2]])
            self.assertTrue(queue.set_state(0, "completed"))
            self.assertTrue(queue.set_state(1, "transcribing"))
            self.assertEqual(queue.abort_pending(), 1)
            self.assertEqual([entry["state"] for entry in queue.entries], ["completed", "processing", "aborted"])

    def test_normalize_sources_filters_orders_deduplicates_and_derives_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            nested = os.path.join(tmp, "nested")
            os.mkdir(nested)
            media = os.path.join(tmp, "clip.MP4")
            another = os.path.join(tmp, "another.flv")
            nested_media = os.path.join(nested, "audio.wav")
            subtitle = os.path.join(nested, "caption.SRT")
            ignored = os.path.join(tmp, "notes.txt")
            for path in (media, another, nested_media, subtitle, ignored):
                with open(path, "w", encoding="utf-8"):
                    pass
            for entries, recursive, expected, kind in (
                ([], False, [], "empty"),
                ([ignored, os.path.join(tmp, "missing.wav")], False, [], "empty"),
                ([media, media], False, [media], "single"),
                ([media, another], False, [media, another], "batch"),
                ([nested], False, [nested_media], "batch"),
                ([tmp], False, [another, media], "batch"),
                ([media, tmp, another], True, [media, another, nested_media], "batch"),
            ):
                with self.subTest(entries=entries, recursive=recursive):
                    sources = gui.normalize_sources(entries, recursive=recursive)
                    self.assertEqual(sources.paths, expected)
                    self.assertEqual(sources.kind, kind)
            self.assertEqual(gui.collect_srt_files([tmp], recursive=True), [subtitle])

    def test_same_stems_are_reported_only_for_a_shared_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, folder, "audio.mp3") for folder in ("one", "two")]
            self.assertEqual(gui.find_output_stem_collisions(paths, ""), {})
            collisions = gui.find_output_stem_collisions(paths, os.path.join(tmp, "out"))
            self.assertEqual(collisions["audio"], paths)

    def test_backend_status_contract_updates_known_queue_item(self):
        status = gui.parse_batch_status_line("[BATCH_STATUS] index=2 total=3 state=transcribing file=/tmp/audio 2.mp3")
        self.assertEqual(status, {
            "index": 2, "total": 3, "path": os.path.normpath("/tmp/audio 2.mp3"), "state": "processing",
        })
        self.assertIsNone(gui.parse_batch_status_line("ordinary log line"))
        summary = gui.parse_batch_summary_line("[BATCH_SUMMARY] total=3 succeeded=2 failed=1 elapsed_seconds=4.50")
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["elapsed_seconds"], 4.5)
    def test_last_output_format_cannot_be_unchecked(self):
        app = object.__new__(gui.TranscriptionApp)
        app._updating_export_formats = False
        app.export_format_vars = {fmt: _Var(False) for fmt in gui.EXPORT_FORMATS}
        with mock.patch.object(gui.messagebox, "showinfo", create=True):
            gui.TranscriptionApp._on_export_format_toggled(app, "lrc")
        self.assertTrue(app.export_format_vars["lrc"].get())

    def test_source_pickers_share_selection_and_support_recursive_folders(self):
        app = object.__new__(gui.TranscriptionApp)
        app.batch_model = gui.BatchQueueModel()
        app.batch_recursive_var = _Var(True)
        app.batch_frame = _Widget()
        app.merge_button = _Widget()
        app.partial_transcribe_button = _Widget()
        app.file_path_var = _Var("")
        app.status_var = _Var("")
        app.full_file_path = ""
        app.is_running = False
        app.segment_tree = mock.Mock()
        app.segment_tree.get_children.return_value = ()
        app._refresh_batch_view = mock.Mock()
        app._set_default_full_segment_from_file = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "影音.flv")
            folder = os.path.join(tmp, "folder")
            nested = os.path.join(folder, "nested")
            os.makedirs(nested)
            nested_media = os.path.join(nested, "音訊.alac")
            for path in (media, nested_media):
                with open(path, "wb"):
                    pass
            with mock.patch.object(gui.filedialog, "askopenfilenames", return_value=(media,), create=True) as picker:
                app._select_source_files()
            self.assertEqual(app.full_file_path, media)
            self.assertEqual(app.merge_button.state, gui.tk.NORMAL)
            patterns = picker.call_args.kwargs["filetypes"][0][1]
            self.assertEqual({pattern[1:].lower() for pattern in patterns}, gui.backend_task.SUPPORTED_MEDIA_EXTENSIONS)
            with mock.patch.object(gui.filedialog, "askdirectory", return_value=folder, create=True):
                app._select_source_folder()
            self.assertEqual(app.batch_model.paths(), [media, nested_media])
            self.assertEqual(gui.backend_task.collect_batch_input_files(app.batch_model.paths()), [media, nested_media])
            self.assertEqual(app.full_file_path, "")
            self.assertTrue(app.batch_frame.packed)
            self.assertEqual(app.merge_button.state, gui.tk.DISABLED)
            app.batch_tree = mock.Mock()
            app.batch_tree.selection.return_value = ("1",)
            app._batch_remove_selected()
            self.assertEqual(app.full_file_path, media)
            self.assertEqual(app.merge_button.state, gui.tk.NORMAL)
            app._batch_clear()
            self.assertFalse(app.batch_frame.packed)
            self.assertEqual(app.batch_model.paths(), [])



class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.process = self.enterContext(mock.patch.object(gui.multiprocessing, "Process"))
        self.thread = self.enterContext(mock.patch.object(gui.threading, "Thread"))
        self.list_models = self.enterContext(mock.patch.object(gui.backend_task, "list_available_models"))
        self.info = self.enterContext(mock.patch.object(gui.messagebox, "showinfo", create=True))
        for dialog in ("showerror", "showwarning", "askyesno"):
            self.enterContext(mock.patch.object(gui.messagebox, dialog, create=True,
                                                side_effect=AssertionError(f"unexpected {dialog}")))
        self.outline = self.enterContext(mock.patch.object(gui.tk, "Frame", create=True))

    def _app(self):
        app = object.__new__(gui.TranscriptionApp)
        app.batch_resume_var = _Var("恢復任務")
        app.full_file_path = __file__
        app.batch_model = gui.BatchQueueModel([__file__])
        app.is_running = False
        app.is_closing = False
        app.ffmpeg_path = "ffmpeg"
        app.api_key_var = _Var("test-key-123")
        app.model_name_var = _Var("gemini-2.5-pro")
        app.use_custom_endpoint_var = _Var(False)
        app.custom_base_url_var = _Var("")
        app.language_var = _Var("繁體中文")
        app._model_catalogue = (("test-key-123", None), ["models/gemini-2.5-pro"])
        app._model_fetch_seq = 1
        app._model_source_url = None
        app._loading_settings = False
        app._model_fetch_after_id = "after#1"
        app._preflight_feedback = None
        app._preflight_anchors = {}
        for field in ("api_key", "model_name", "base_url", "language"):
            widget, label = mock.Mock(), mock.Mock()
            app._preflight_anchors[field] = (widget, label)
        app.model_name_entry = app._preflight_anchors["model_name"][0]
        app.master = mock.Mock()
        app.settings_window = mock.Mock()
        app.start_button = _Widget()
        app.start_button.configure(state=gui.tk.NORMAL)
        app.log, app.refresh_models_button, app.status_var = mock.Mock(), mock.Mock(), mock.Mock()
        return app

    def _assert_no_requests(self):
        self.process.assert_not_called()
        self.thread.assert_not_called()
        self.list_models.assert_not_called()

    def test_preflight_returns_field_reason_and_action_without_widgets(self):
        valid = dict(kind="transcribe", is_running=False, source_available=True,
                     api_key="test-key-123", base_url=None, model_name=" gemini-2.5-pro ",
                     available_models=["models/gemini-2.5-pro"], language="繁體中文")
        check = object.__new__(gui.TranscriptionApp)._validate_preflight
        self.assertIsNone(check(**valid))
        self.assertIsNone(check(**(valid | {"api_key": " AQ.fake-Google_key123 "})))
        for overrides, field, reason, action in (
            ({"api_key": " \t"}, "api_key", "缺少 API Key", "請輸入 API Key。"),
            ({"api_key": "abc"}, "api_key", "API Key 格式錯誤", "請確認金鑰完整且沒有空白。"),
            ({"api_key": "abc def ghi"}, "api_key", "API Key 格式錯誤", "請確認金鑰完整且沒有空白。"),
            ({"api_key": "AQ.fake Google_key123"}, "api_key", "API Key 格式錯誤", "請確認金鑰完整且沒有空白。"),
            ({"base_url": " "}, "base_url", "缺少 Base URL", "請填寫自訂端點的 Base URL。"),
            ({"model_name": "gemini-2.5-por"}, "model_name", "模型不在清單內", "請從下拉清單選擇模型。"),
            ({"available_models": None}, "model_name", "尚無可用模型清單", "請按「刷新」取得清單。"),
            ({"language": " \t"}, "language", "缺少目標語言", "請選擇或輸入目標語言。"),
        ):
            with self.subTest(field=field, reason=reason):
                issue = check(**(valid | overrides))
                self.assertEqual((issue.field, issue.reason, issue.action), (field, reason, action))
        self._assert_no_requests()

    def test_start_anchors_each_invalid_field_without_making_requests(self):
        for field, changes, action in (
            ("api_key", {"api_key_var": " "}, "請輸入 API Key。"),
            ("model_name", {"model_name_var": "gemini-2.5-por"}, "請從下拉清單選擇模型。"),
            ("base_url", {"use_custom_endpoint_var": True}, "請填寫自訂端點的 Base URL。"),
            ("language", {"language_var": " "}, "請選擇或輸入目標語言。"),
        ):
            with self.subTest(field=field):
                app = self._app()
                for name, value in changes.items():
                    getattr(app, name).set(value)
                # 即使環境中有金鑰，GUI 留空仍須錨定到 API Key 欄位。
                with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-environment-key"}):
                    app._start_transcription()
                widget, label = app._preflight_anchors[field]
                widget.focus_set.assert_called_once()
                self.assertIn(action, label.configure.call_args.kwargs["text"])
                label.grid.assert_called_once()
                if field == "base_url":
                    app.settings_window.deiconify.assert_called_once()
                else:
                    app.settings_window.deiconify.assert_not_called()
                self.assertEqual(self.outline.call_args.kwargs["background"], "#b00020")
                self.assertIs(self.outline.return_value.place.call_args.kwargs["in_"], widget)
                self.assertEqual(app.start_button.state, gui.tk.NORMAL)
                app.master.after_cancel.assert_called_once_with("after#1")
                self.assertFalse(app.is_running)
                app._start_transcription()
                self.assertEqual(widget.focus_set.call_count, 2)
        self.info.assert_not_called()
        self._assert_no_requests()

    def test_old_catalogue_cannot_validate_a_different_service_source(self):
        for changes in ({"api_key_var": "another-test-key"},
                        {"use_custom_endpoint_var": True, "custom_base_url_var": "https://example.invalid"}):
            with self.subTest(changes=changes):
                app = self._app()
                for name, value in changes.items():
                    getattr(app, name).set(value)
                # 舊請求即使比新防抖先完成，回應也不能覆蓋目前模型清單。
                app._on_models_fetched(1, ("test-key-123", None), ["models/gemini-2.5-pro"], None, False)
                app._start_transcription()
                widget, label = app._preflight_anchors["model_name"]
                widget.focus_set.assert_called_once()
                self.assertIn("尚無可用模型清單", label.configure.call_args.kwargs["text"])
        self.info.assert_not_called()
        self._assert_no_requests()

    def test_switching_service_sources_clears_selection_until_the_new_catalogue_arrives(self):
        app = self._app()
        custom_url = "https://example.invalid"
        for custom, url, current_model, next_model in (
            (True, custom_url, "gemini-2.5-pro", "models/custom-transcribe"),
            (True, custom_url + "/another", "models/custom-transcribe", "models/another-transcribe"),
            (False, None, "models/another-transcribe", "models/gemini-2.5-pro"),
        ):
            with self.subTest(url=url):
                old_connection = app._connection_settings()
                self.assertEqual(app.model_name_var.get(), current_model)
                app.use_custom_endpoint_var.set(custom)
                if url is not None:
                    app.custom_base_url_var.set(url)
                app._schedule_auto_fetch_models()
                self.assertEqual(app.model_name_var.get(), "")
                app.model_name_entry.configure.assert_called_with(values=())
                app._on_models_fetched(1, old_connection, [current_model], None, False)
                self.assertEqual(app.model_name_var.get(), "")
                app._on_models_fetched(1, ("test-key-123", url), [next_model], None, False)
                self.assertEqual(app.model_name_var.get(), next_model)
        self._assert_no_requests()

    def test_changing_credentials_at_the_same_source_keeps_model_pending_revalidation(self):
        app = self._app()
        app.api_key_var.set("another-test-key")
        app._schedule_auto_fetch_models()
        self.assertEqual(app.model_name_var.get(), "gemini-2.5-pro")
        app._start_transcription()
        widget, label = app._preflight_anchors["model_name"]
        widget.focus_set.assert_called_once()
        self.assertIn("尚無可用模型清單", label.configure.call_args.kwargs["text"])
        self._assert_no_requests()

    def test_all_launch_paths_reject_an_active_task_before_route_specific_work(self):
        for launch, kwargs, batch in (
            ("_start_transcription", {}, False), ("_start_transcription", {}, True),
            ("_start_selected_segment_partial_transcription", {}, False),
            ("_start_partial_transcription", {}, False), ("_start_multi_partial_transcription", {}, False),
            ("_check_and_start_merge", {}, False), ("_start_transcription", {"summarize_only": True}, False),
        ):
            with self.subTest(launch=launch, kwargs=kwargs, batch=batch):
                self.info.reset_mock()
                app = self._app()
                app.is_running = True
                app.api_key_var.set("")
                if batch:
                    app.batch_model.add_paths(["another.wav"])
                getattr(app, launch)(**kwargs)
                self.assertEqual(self.info.call_args.args[0], "執行中")
                self.assertIn("已有任務在執行", self.info.call_args.args[1])
                self.assertTrue(app.is_running)
        self._assert_no_requests()

    def test_batch_and_partial_launch_paths_reject_missing_credentials(self):
        for launch in ("_start_transcription", "_start_selected_segment_partial_transcription", "_start_partial_transcription",
                       "_start_multi_partial_transcription"):
            with self.subTest(launch=launch):
                app = self._app()
                if launch == "_start_transcription":
                    app.batch_model.add_paths(["another.wav"])
                app.api_key_var.set("")
                getattr(app, launch)()
                app._preflight_anchors["api_key"][0].focus_set.assert_called_once()
        self.info.assert_not_called()
        self._assert_no_requests()

    def test_start_uses_normalized_sources_for_the_single_and_batch_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            direct = os.path.join(tmp, "direct.flv")
            directory = os.path.join(tmp, "folder")
            os.mkdir(directory)
            queued = os.path.join(directory, "queued.wav")
            for path in (direct, queued):
                with open(path, "wb"):
                    pass
            for raw, expected, queued_task in (
                ([direct], [direct], False), ([direct, queued], [direct, queued], True),
                ([directory], [queued], True), ([direct, directory, queued], [direct, queued], True),
            ):
                with self.subTest(raw=raw):
                    app = self._app()
                    app.batch_model.clear()
                    app.output_dir_var = _Var("")
                    app.batch_recursive_var = _Var(False)
                    app.batch_frame = _Widget()
                    app.merge_button = _Widget()
                    app.partial_transcribe_button = _Widget()
                    app.file_path_var = _Var("")
                    app.segment_tree = mock.Mock()
                    app.segment_tree.get_children.return_value = ()
                    app._set_default_full_segment_from_file = mock.Mock()
                    app._refresh_batch_view = mock.Mock()
                    app._get_multi_segments = mock.Mock(return_value=[mock.sentinel.segment])
                    app._confirm_overlap_if_any = mock.Mock(return_value=True)
                    app._check_for_segment_resume = mock.Mock(return_value="new_task")
                    app._set_ui_state = mock.Mock()
                    app._selected_export_formats = mock.Mock(return_value=["srt"])
                    app._build_config_object = mock.Mock(return_value=types.SimpleNamespace())
                    app._build_multi_config_object = mock.Mock(side_effect=lambda *_, **__: types.SimpleNamespace(
                        input_file=app.full_file_path))
                    app._run_process = mock.Mock()
                    app._add_sources(raw)
                    app._start_transcription()
                    self.assertEqual(app._run_process.call_count, 1)
                    call = app._run_process.call_args
                    if queued_task:
                        self.assertEqual(call.kwargs, {"is_batch_task": True})
                        self.assertEqual(call.args[0].input_files, expected)
                    else:
                        self.assertEqual(call.kwargs, {"is_multi_task": True})
                        self.assertEqual(call.args[0].input_file, expected[0])
        self._assert_no_requests()

    def test_missing_ffmpeg_blocks_transcription_without_closing_the_gui(self):
        app = self._app()
        app.ffmpeg_path = None
        with mock.patch.object(gui, "get_ffmpeg_path", return_value=None), \
                mock.patch.object(gui.messagebox, "showerror", create=True) as error:
            app._start_transcription()
        self.assertIn("找不到 FFmpeg", error.call_args.args[1])
        self.assertFalse(app.is_running)
        app.master.after.assert_not_called()
        app.master.destroy.assert_not_called()
        self._assert_no_requests()

    def test_merge_skips_connection_checks_and_summary_skips_source_and_language(self):
        app = self._app()
        app._get_multi_segments = mock.Mock(return_value=[{"start_time": "00:00:00,000", "end_time": "00:00:01,000"}])
        app._confirm_overlap_if_any = mock.Mock(return_value=True)
        app._set_ui_state = mock.Mock()
        app._build_multi_config_object = mock.Mock(return_value=mock.sentinel.merge_config)
        app._build_config_object = mock.Mock(return_value=mock.sentinel.summary_config)
        app._run_process = mock.Mock()
        app.api_key_var.set("")
        app.use_custom_endpoint_var.set(True)
        app.language_var.set("")
        app._check_and_start_merge()
        app._run_process.assert_called_once_with(mock.sentinel.merge_config, is_multi_task=True)
        app._run_process.reset_mock()
        app.is_running = False
        app.full_file_path = ""
        app._start_transcription(summarize_only=True, log_file_to_summarize="report.log")
        app._preflight_anchors["api_key"][0].focus_set.assert_called_once()
        app._run_process.assert_not_called()
        app.api_key_var.set("test-key-123")
        app.use_custom_endpoint_var.set(False)
        app._start_transcription(summarize_only=True, log_file_to_summarize="report.log")
        app._run_process.assert_called_once_with(mock.sentinel.summary_config, is_summary_task=True)
        self.info.assert_not_called()


class PromptSettingsTests(unittest.TestCase):
    def _app(self):
        app = object.__new__(gui.TranscriptionApp)
        for field in (
            "api_key", "model_name", "use_custom_endpoint", "custom_base_url", "chunk_duration",
            "temp_dir", "output_dir", "correction_threshold", "overlap_tolerance", "truncation_threshold",
            "workers", "rpm", "empty_abort_threshold", "language", "max_chars", "enable_report", "keep_prompt",
            "keep_partial_audio", "app_mode", "batch_recursive", "batch_resume", "lookup_chunk_duration",
        ):
            setattr(app, f"{field}_var", _Var(""))
        app.export_format_vars = {fmt: _Var(False) for fmt in gui.EXPORT_FORMATS}
        app.main_rules_text = mock.Mock()
        app.main_rules_text.get.side_effect = lambda *_: app.main_rules_text.insert.call_args.args[1]
        app.terms_tree = mock.Mock()
        app.terms_tree.get_children.return_value = ()
        app._last_task_snapshot = None
        app._save_config_after_id = None
        app._loading_settings = False
        app.settings_changed = False
        app.is_closing = False
        app.master = mock.Mock()
        app.settings_window = mock.Mock()
        app.log = mock.Mock()
        app.file_path_var = _Var("")
        app.segment_tree = mock.Mock()
        app.segment_tree.get_children.return_value = ()
        app.batch_model = gui.BatchQueueModel()
        app.batch_frame = _Widget()
        app.merge_button = _Widget()
        app.partial_transcribe_button = _Widget()
        app._refresh_batch_view = mock.Mock()
        app.is_running = False
        app.status_var = _Var("")
        app._set_ui_state = mock.Mock()
        app._schedule_auto_fetch_models = mock.Mock()
        return app

    def test_legacy_scene_key_is_ignored_at_startup_and_import_and_dropped_on_save(self):
        custom_prompt = "譯成 {language}，每行最多 {max_chars} 字。\n{fifth_priority}\n{seventh_priority}\n{final_instruction}"
        legacy = {"scene_preset": "ASMR日译中", "main_rules": custom_prompt, "language": "日本語", "max_chars": "23"}
        for startup in (True, False):
            with self.subTest(startup=startup), tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "config.json")
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(legacy, handle)
                app = self._app()
                with mock.patch.object(gui, "CONFIG_FILE", path), \
                        mock.patch.object(gui.filedialog, "askopenfilename", return_value=path, create=True), \
                        mock.patch.object(gui.messagebox, "askyesno", create=True,
                                          side_effect=AssertionError("unexpected settings confirmation")), \
                        mock.patch.object(gui.messagebox, "showerror", create=True,
                                          side_effect=AssertionError("unexpected settings error")):
                    if startup:
                        app._load_settings_on_startup()
                        self.assertTrue(app._save_config_file(silent=True))
                    else:
                        app._import_settings()
                with open(path, encoding="utf-8") as handle:
                    saved = json.load(handle)
                self.assertNotIn("scene_preset", saved)
                self.assertEqual(saved["main_rules"], custom_prompt)
                full_prompt = app._build_full_prompt()
                self.assertIn("譯成 日本語，每行最多 23 字。", full_prompt)
                self.assertIn("第五優先：只記錄無可爭議的人類語音", full_prompt)
                self.assertIn("第七優先：專注轉錄內容", full_prompt)
                self.assertIn("開始進行轉錄並生成符合規範的日本語 SRT 檔案", full_prompt)
                self.assertNotIn("Unicode U+3040-U+30FF", full_prompt)
                self.assertFalse(any("失敗" in call.args[0] for call in app.log.call_args_list))

    def test_restore_default_prompt_respects_confirmation_and_keeps_other_settings(self):
        app = self._app()
        app.language_var.set("日本語")
        app.max_chars_var.set("23")
        app.main_rules_text.insert(gui.tk.END, "自訂文案")
        with mock.patch.object(gui.messagebox, "askyesno", create=True, side_effect=(False, True)):
            app._restore_default_prompt()
            self.assertEqual(app.main_rules_text.get(), "自訂文案")
            app._restore_default_prompt()
        self.assertEqual(app.main_rules_text.get(), gui.DEFAULT_PROMPT_TEMPLATE.strip())
        self.assertEqual((app.language_var.get(), app.max_chars_var.get()), ("日本語", "23"))
        self.assertTrue(app.settings_changed)

    def test_first_startup_silently_creates_default_settings_and_keeps_ui_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            app = self._app()
            app.language_var.set("繁體中文")
            app.main_rules_text.insert(gui.tk.END, gui.DEFAULT_PROMPT_TEMPLATE.strip())
            with mock.patch.object(gui, "CONFIG_FILE", path), \
                    mock.patch.object(gui.messagebox, "askyesno", create=True) as confirm, \
                    mock.patch.object(gui.messagebox, "showerror", create=True) as error, \
                    mock.patch.object(gui.messagebox, "showwarning", create=True) as warning:
                app._load_settings_on_startup()
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved["main_rules"], gui.DEFAULT_PROMPT_TEMPLATE.strip())
            self.assertEqual(saved["language"], "繁體中文")
            self.assertEqual(saved["api_key"], "")
            app._set_ui_state.assert_called_once_with(gui.tk.NORMAL)
            confirm.assert_not_called()
            error.assert_not_called()
            warning.assert_not_called()

    def test_startup_reports_disk_failures_without_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            for exists, message in ((False, "無法寫入設定檔"), (True, "自動載入設定檔失敗")):
                with self.subTest(existing=exists):
                    if exists:
                        os.mkdir(path)
                    app = self._app()
                    app.main_rules_text.insert(gui.tk.END, "內置提示語")
                    with mock.patch.object(gui, "CONFIG_FILE", path), \
                            mock.patch.object(gui.os, "replace", side_effect=PermissionError("寫入遭拒")), \
                            mock.patch.object(gui.messagebox, "askyesno", create=True) as confirm, \
                            mock.patch.object(gui.messagebox, "showwarning", create=True) as warning:
                        app._load_settings_on_startup()
                    self.assertIn(message, app.log.call_args.args[0])
                    self.assertEqual(app.main_rules_text.get(), "內置提示語")
                    app._set_ui_state.assert_called_once_with(gui.tk.NORMAL)
                    confirm.assert_not_called()
                    warning.assert_called_once()
                    warning.reset_mock()

    def test_startup_restores_global_preferences_and_snapshot_sources_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            media = os.path.join(tmp, "來源.wav")
            app = self._app()
            app.api_key_var.set("previous-test-key")
            app.model_name_var.set("models/old-provider-model")
            app.language_var.set("日本語")
            app.custom_base_url_var.set("https://old.example.invalid")
            app.main_rules_text.insert(gui.tk.END, "舊任務提示語")
            segments = [{"start_time": "00:00:00,000", "end_time": "00:00:01,000", "label": "選段"}]
            config = types.SimpleNamespace(temp_dir=tmp, input_file=media, multi_segments=segments)
            app._save_task_snapshot(config, is_partial_task=False)
            with open(app._last_task_snapshot, encoding="utf-8") as handle:
                snapshot = json.load(handle)
            self.assertFalse(set(gui.TASK_SNAPSHOT_CONNECTION_FIELDS) & snapshot["settings"].keys())
            # 舊快照即使殘留連線欄位，也一律以本機設定檔為準。
            snapshot["settings"].update(api_key="old-test-key", use_custom_endpoint=False,
                                        custom_base_url="https://old.example.invalid")
            with open(app._last_task_snapshot, "w", encoding="utf-8") as handle:
                json.dump(snapshot, handle)
            app.api_key_var.set("current-test-key")
            app.model_name_var.set("models/current-provider-model")
            app.use_custom_endpoint_var.set(True)
            app.custom_base_url_var.set("https://current.example.invalid")
            app.language_var.set("繁體中文")
            app.output_dir_var.set(tmp)
            app.main_rules_text.insert(gui.tk.END, "本機自訂提示語")
            with mock.patch.object(gui, "CONFIG_FILE", path), \
                    mock.patch.object(gui.messagebox, "askyesno", create=True) as confirm, \
                    mock.patch.object(gui.multiprocessing, "Process") as process:
                self.assertTrue(app._save_config_file(silent=True))
                restored = self._app()
                restored._load_settings_on_startup()
            self.assertEqual(restored._connection_settings(), ("current-test-key", "https://current.example.invalid"))
            self.assertEqual(restored.model_name_var.get(), "models/current-provider-model")
            self.assertEqual(restored.language_var.get(), "繁體中文")
            self.assertEqual(restored.output_dir_var.get(), tmp)
            self.assertEqual(restored.main_rules_text.get(), "本機自訂提示語")
            self.assertEqual(restored.full_file_path, media)
            restored.segment_tree.insert.assert_called_once_with("", gui.tk.END, values=(
                "00:00:00,000", "00:00:01,000", "選段",
            ))
            confirm.assert_not_called()
            process.assert_not_called()

    def test_restoring_batch_sources_keeps_the_snapshot_resume_strategy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            media = os.path.join(tmp, "來源.wav")
            with open(media, "wb"):
                pass
            app = self._app()
            app.batch_resume_var.set("重新開始")
            app.main_rules_text.insert(gui.tk.END, "本機自訂提示語")
            config = types.SimpleNamespace(temp_dir=tmp, input_file=None, input_files=[media], recreate=True)
            app._save_task_snapshot(config, is_partial_task=False)
            with mock.patch.object(gui, "CONFIG_FILE", path), \
                    mock.patch.object(gui.messagebox, "askyesno", create=True) as confirm:
                self.assertTrue(app._save_config_file(silent=True))
                restored = self._app()
                restored._load_settings_on_startup()
            self.assertEqual(restored.batch_model.paths(), [media])
            self.assertEqual(restored.batch_model.selection().kind, "batch")
            self.assertEqual(restored.batch_resume_var.get(), "恢復任務")
            confirm.assert_not_called()


class TaskSnapshotTests(unittest.TestCase):
    def test_startup_restores_snapshot_sources_and_latest_preferences_in_tk(self):
        try:
            root = gui.tk.Tk()
        except (AttributeError, getattr(gui.tk, "TclError", RuntimeError)):
            self.skipTest("需要可用的 Tk 顯示環境")
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = os.path.join(tmp, "config.json")
            media = os.path.join(tmp, "測試.wav")
            with open(media, "wb"):
                pass
            with mock.patch.object(gui, "CONFIG_FILE", settings_path), \
                    mock.patch.object(gui, "get_ffmpeg_path", return_value="ffmpeg"), \
                    mock.patch.object(gui.TranscriptionApp, "_schedule_auto_fetch_models"), \
                    mock.patch.object(gui.multiprocessing, "Process"), \
                    mock.patch.object(gui.threading, "Thread"), \
                    mock.patch.object(gui.messagebox, "showinfo", side_effect=AssertionError("unexpected info dialog")), \
                    mock.patch.object(gui.messagebox, "showerror", side_effect=AssertionError("unexpected error dialog")), \
                    mock.patch.object(gui.messagebox, "askyesno", side_effect=AssertionError("unexpected confirmation")):
                app = gui.TranscriptionApp(root)
                app.batch_model.add_paths([media])
                app._refresh_source_view()
                app.temp_dir_var.set(os.path.join(tmp, "舊暫存"))
                app.api_key_var.set("task-key")
                app.language_var.set("日本語")
                app._on_models_fetched(0, ("task-key", None), ["models/gemini-4-hydrogen"], None, False)
                app.chunk_duration_var.set("120")
                app.segment_tree.insert("", "end", values=("00:00:04,000", "00:00:06,000", "選段"))
                app._start_transcription()

                app.language_var.set("English")
                app.temp_dir_var.set(os.path.join(tmp, "新暫存"))
                app.api_key_var.set("current-key")
                app.on_closing(ask_confirm=False, save_only=True)

                second_root = gui.tk.Toplevel(root)
                second_root.withdraw()
                restored = gui.TranscriptionApp(second_root)
                self.assertEqual(restored.language_var.get(), "English")
                self.assertEqual(restored.chunk_duration_var.get(), "120")
                self.assertEqual(restored.full_file_path, media)
                self.assertEqual(restored.temp_dir_var.get(), os.path.join(tmp, "新暫存"))
                self.assertEqual(restored._get_multi_segments(), [
                    {"start_time": "00:00:04,000", "end_time": "00:00:06,000", "label": "選段"}
                ])
                self.assertEqual(restored.api_key_var.get(), "current-key")
                with open(os.path.join(tmp, "舊暫存", "last_task.json"), encoding="utf-8") as handle:
                    snapshot = handle.read()
                self.assertNotIn("task-key", snapshot)
                self.assertNotIn("current-key", snapshot)
                self.assertNotIn("api_key", json.loads(snapshot)["settings"])


if __name__ == "__main__":
    unittest.main()
