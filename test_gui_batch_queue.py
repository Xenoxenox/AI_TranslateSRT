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
    tk.TOP = "top"
    tk.X = "x"
    tk.BOTH = "both"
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
            {"app_mode": "single", "batch_recursive": False, "batch_resume": "恢復任務"},
        )
        self.assertEqual(
            gui.batch_settings_from_settings({"app_mode": "batch", "batch_recursive": True, "batch_resume": "重新開始"}),
            {"app_mode": "batch", "batch_recursive": True, "batch_resume": "重新開始"},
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

    def test_media_and_srt_scans_filter_extensions_and_support_recursion(self):
        with tempfile.TemporaryDirectory() as tmp:
            nested = os.path.join(tmp, "nested")
            os.mkdir(nested)
            media = os.path.join(tmp, "clip.MP4")
            nested_media = os.path.join(nested, "audio.wav")
            subtitle = os.path.join(nested, "caption.SRT")
            ignored = os.path.join(tmp, "notes.txt")
            for path in (media, nested_media, subtitle, ignored):
                with open(path, "w", encoding="utf-8"):
                    pass
            self.assertEqual(gui.collect_media_files([tmp]), [media])
            self.assertEqual(gui.collect_media_files([tmp], recursive=True), [media, nested_media])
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

    def test_mode_switch_shows_selected_source_workflow(self):
        app = object.__new__(gui.TranscriptionApp)
        app.app_mode_var = _Var("batch")
        app.single_file_row = _Widget()
        app.batch_frame = _Widget()
        app.merge_button = _Widget()
        app.is_running = False
        app._refresh_batch_view = lambda: None
        gui.TranscriptionApp._on_mode_changed(app)
        self.assertFalse(app.single_file_row.packed)
        self.assertTrue(app.batch_frame.packed)
        self.assertEqual(app.merge_button.state, gui.tk.DISABLED)

        app.app_mode_var.set("single")
        gui.TranscriptionApp._on_mode_changed(app)
        self.assertTrue(app.single_file_row.packed)
        self.assertFalse(app.batch_frame.packed)
        self.assertEqual(app.merge_button.state, gui.tk.NORMAL)



class TaskSnapshotTests(unittest.TestCase):
    def test_confirming_startup_restores_last_task_instead_of_later_preferences(self):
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
                    mock.patch.object(gui.TranscriptionApp, "_check_dependencies"), \
                    mock.patch.object(gui.TranscriptionApp, "_schedule_auto_fetch_models"), \
                    mock.patch.object(gui.multiprocessing, "Process"), \
                    mock.patch.object(gui.threading, "Thread"), \
                    mock.patch.object(gui.messagebox, "showinfo", side_effect=AssertionError("unexpected info dialog")), \
                    mock.patch.object(gui.messagebox, "showerror", side_effect=AssertionError("unexpected error dialog")), \
                    mock.patch.object(gui.messagebox, "askyesno", return_value=True):
                app = gui.TranscriptionApp(root)
                app.ffmpeg_path = "ffmpeg"
                app.full_file_path = media
                app.temp_dir_var.set(os.path.join(tmp, "舊暫存"))
                app.api_key_var.set("task-key")
                app.language_var.set("日本語")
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
                self.assertEqual(restored.language_var.get(), "日本語")
                self.assertEqual(restored.chunk_duration_var.get(), "120")
                self.assertEqual(restored.full_file_path, media)
                self.assertEqual(restored.temp_dir_var.get(), os.path.join(tmp, "舊暫存"))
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
