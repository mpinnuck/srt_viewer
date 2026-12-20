import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import srt_viewer
from gui import GUI


class ExternalOpenTests(unittest.TestCase):
    def test_command_line_accepts_paths_and_macos_process_id(self):
        self.assertEqual(
            srt_viewer._initial_srt_paths(
                ['srt_viewer.py', '-psn_0_123', '/tmp/flight log.SRT']
            ),
            ['/tmp/flight log.SRT'],
        )
        self.assertEqual(srt_viewer._initial_srt_paths(['srt_viewer.py']), [])

    def test_startup_schedules_file_after_gui_is_created(self):
        root = Mock()
        gui = Mock()
        with patch.object(srt_viewer.sys, 'argv', ['srt_viewer.py', '/tmp/flight.SRT']), \
             patch.object(srt_viewer, 'Config'), \
             patch.object(srt_viewer, 'Controller'), \
             patch.object(srt_viewer, 'TkinterDnD', None), \
             patch.object(srt_viewer.tk, 'Tk', return_value=root), \
             patch.object(srt_viewer, 'GUI', return_value=gui):
            srt_viewer.main()

        delay, callback = root.after.call_args.args
        self.assertEqual(delay, 0)
        callback()
        gui.open_external_files.assert_called_once_with('/tmp/flight.SRT')
        root.mainloop.assert_called_once_with()

    def test_finder_open_uses_first_existing_srt(self):
        gui = GUI.__new__(GUI)
        gui._queue_open_file = Mock()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'flight log.SRT')
            with open(path, 'w'):
                pass
            gui._on_mac_open_document(os.path.join(directory, 'missing.srt'), path)
        gui._queue_open_file.assert_called_once_with(path)

    def test_macos_registers_open_document_callback(self):
        gui = GUI.__new__(GUI)
        gui.root = Mock()
        with patch('gui.sys.platform', 'darwin'):
            gui._setup_mac_open_document()
        gui.root.createcommand.assert_called_once_with(
            '::tk::mac::OpenDocument', gui._on_mac_open_document
        )

    def test_invalid_external_file_is_reported(self):
        gui = GUI.__new__(GUI)
        gui._queue_open_file = Mock()
        with patch('gui.messagebox.showerror') as showerror:
            gui.open_external_files('/missing/flight.srt')
        gui._queue_open_file.assert_not_called()
        showerror.assert_called_once()
        self.assertIn('/missing/flight.srt', showerror.call_args.args[1])


if __name__ == '__main__':
    unittest.main()
