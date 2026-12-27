"""PySide6 desktop GUI for pdf_form_toolkit."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
from typing import Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .inspector import RadioGroupInfo, discover_radio_groups, inspect_pdf_fields
from .repair import repair_radio_appearance
from .signer import render_signature_preview_png, sign_pdf

NL = chr(10)


class WorkerThread(QThread):
    """Run PDF operations off the main UI thread."""

    finished_signal = Signal(bool, str)

    def __init__(self, task_fn: Callable[[], str]) -> None:
        super().__init__()
        self._task_fn = task_fn

    def run(self) -> None:
        try:
            message = self._task_fn()
            self.finished_signal.emit(True, message)
        except Exception as exc:
            self.finished_signal.emit(False, str(exc))


class PathPicker(QWidget):
    """Reusable line-edit + browse button widget."""

    def __init__(self, mode: str, file_filter: str, placeholder: str = "") -> None:
        super().__init__()
        self._mode = mode
        self._file_filter = file_filter

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.line_edit = QLineEdit()
        self.line_edit.setPlaceholderText(placeholder)
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.clicked.connect(self._browse)

        layout.addWidget(self.line_edit, stretch=1)
        layout.addWidget(self.browse_btn)

    def _browse(self) -> None:
        if self._mode == "open":
            path, _ = QFileDialog.getOpenFileName(self, "Select File", "", self._file_filter)
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Save File As", "", self._file_filter)
        if path:
            self.line_edit.setText(path)

    def text(self) -> str:
        return self.line_edit.text().strip()


class PreviewDialog(QDialog):
    """Modal preview showing the detected signature box and placed signature."""

    def __init__(self, png_bytes: bytes, rect_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Signature Placement Preview")
        self.resize(640, 420)

        layout = QVBoxLayout(self)
        info_label = QLabel(f"Detected signature box: {rect_text}")
        layout.addWidget(info_label)

        img_label = QLabel()
        img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap()
        pixmap.loadFromData(png_bytes, "PNG")
        img_label.setPixmap(pixmap.scaled(580, 320, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(img_label, stretch=1)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)


class MainWindow(QMainWindow):
    """Main PySide6 window for pdf_form_toolkit."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PDF Form Toolkit")
        self.resize(880, 680)
        self._worker: WorkerThread | None = None
        self._action_buttons: list[QPushButton] = []
        self._discovered_groups: list[RadioGroupInfo] = []

        self._build_ui()
        self.append_log("Ready. Select an input PDF and choose an operation.")

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        io_group = QGroupBox("Input PDF")
        io_form = QFormLayout(io_group)
        self.input_pdf_picker = PathPicker("open", "PDF Files (*.pdf)", "Select source PDF form...")
        io_form.addRow("Source PDF:", self.input_pdf_picker)
        main_layout.addWidget(io_group)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_inspect_tab(), "Inspect Fields")
        self.tabs.addTab(self._build_repair_tab(), "Repair Radio Button")
        self.tabs.addTab(self._build_sign_tab(), "Sign PDF")
        main_layout.addWidget(self.tabs)

        log_group = QGroupBox("Activity Log")
        log_layout = QVBoxLayout(log_group)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 9))
        log_layout.addWidget(self.log_view)

        log_btn_row = QHBoxLayout()
        log_btn_row.addStretch()
        clear_btn = QPushButton("Clear Log")
        clear_btn.clicked.connect(self.log_view.clear)
        log_btn_row.addWidget(clear_btn)
        log_layout.addLayout(log_btn_row)

        main_layout.addWidget(log_group, stretch=1)

    def _build_inspect_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.radios_only_cb = QCheckBox("Show only button / radio fields (/Btn)")
        self.radios_only_cb.setChecked(True)
        layout.addWidget(self.radios_only_cb)

        btn_inspect = QPushButton("Run Inspect")
        btn_inspect.clicked.connect(self._on_inspect)
        self._action_buttons.append(btn_inspect)
        layout.addWidget(btn_inspect, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        return widget

    def _build_repair_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        form = QFormLayout()

        self.repair_dst_picker = PathPicker("save", "PDF Files (*.pdf)", "Select output repaired PDF...")

        group_row = QHBoxLayout()
        self.group_combo = QComboBox()
        self.group_combo.setEditable(True)
        self.group_combo.setEditText("Radio Button 7")
        self.group_combo.currentTextChanged.connect(self._on_group_changed)
        populate_btn = QPushButton("Populate from PDF")
        populate_btn.clicked.connect(self._on_populate_groups)
        group_row.addWidget(self.group_combo, stretch=1)
        group_row.addWidget(populate_btn)

        self.target_key_edit = QLineEdit("/0")
        self.donor_key_edit = QLineEdit("/1")
        self.need_appearances_cb = QCheckBox("Set /NeedAppearances = true on output PDF")

        form.addRow("Output PDF:", self.repair_dst_picker)
        form.addRow("Group Name:", group_row)
        form.addRow("Broken State Key:", self.target_key_edit)
        form.addRow("Donor State Key:", self.donor_key_edit)
        form.addRow("", self.need_appearances_cb)
        layout.addLayout(form)

        btn_repair = QPushButton("Run Repair")
        btn_repair.clicked.connect(self._on_repair)
        self._action_buttons.append(btn_repair)
        layout.addWidget(btn_repair, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        return widget

    def _build_sign_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        form = QFormLayout()

        self.sig_image_picker = PathPicker("open", "Images (*.jpg *.jpeg *.png)", "Select signature image...")
        self.sign_dst_picker = PathPicker("save", "PDF Files (*.pdf)", "Select output signed PDF...")
        self.label_edit = QLineEdit("İMZA")

        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(0, 255)
        self.threshold_spin.setValue(235)

        self.page_spin = QSpinBox()
        self.page_spin.setRange(-100, 1000)
        self.page_spin.setValue(-1)
        self.page_spin.setToolTip("-1 means the last page.")

        self.flatten_cb = QCheckBox("Flatten annotations after signing (doc.bake widgets=False)")

        form.addRow("Signature Image:", self.sig_image_picker)
        form.addRow("Output PDF:", self.sign_dst_picker)
        form.addRow("Anchor Label:", self.label_edit)
        form.addRow("White Threshold:", self.threshold_spin)
        form.addRow("Page Index:", self.page_spin)
        form.addRow("", self.flatten_cb)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_preview = QPushButton("Preview Signature Box")
        btn_preview.clicked.connect(self._on_preview_sign)
        btn_sign = QPushButton("Run Sign")
        btn_sign.clicked.connect(self._on_sign)
        self._action_buttons.extend([btn_preview, btn_sign])
        btn_row.addWidget(btn_preview)
        btn_row.addWidget(btn_sign)
        btn_row.addStretch()
        layout.addLayout(btn_row)
        layout.addStretch()
        return widget

    def append_log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{ts}] {message}")

    def _set_busy(self, busy: bool) -> None:
        for btn in self._action_buttons:
            btn.setEnabled(not busy)

    def _require_input_pdf(self) -> Path | None:
        raw = self.input_pdf_picker.text()
        if not raw:
            QMessageBox.warning(self, "Missing Input", "Please select a source PDF file first.")
            return None
        p = Path(raw)
        if not p.exists():
            QMessageBox.warning(self, "File Not Found", f"Source PDF does not exist:{NL}{p}")
            return None
        return p

    def _start_worker(self, task_fn: Callable[[], str]) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._set_busy(True)
        self._worker = WorkerThread(task_fn)
        self._worker.finished_signal.connect(self._on_worker_finished)
        self._worker.start()

    def _on_worker_finished(self, ok: bool, message: str) -> None:
        self._set_busy(False)
        prefix = "SUCCESS:" if ok else "ERROR:"
        self.append_log(f"{prefix} {message}")
        if not ok:
            QMessageBox.critical(self, "Operation Failed", message)

    def _on_populate_groups(self) -> None:
        src = self._require_input_pdf()
        if src is None:
            return
        try:
            groups = discover_radio_groups(src)
        except Exception as exc:
            QMessageBox.critical(self, "Discovery Failed", str(exc))
            self.append_log(f"ERROR: Failed to discover radio groups: {exc}")
            return

        self._discovered_groups = groups
        self.group_combo.clear()
        if not groups:
            self.append_log("No /Btn radio groups with /Kids found in PDF.")
            return
        for g in groups:
            self.group_combo.addItem(g.name)
        self.append_log(f"Discovered {len(groups)} radio group(s): " + ", ".join(g.name for g in groups))
        self._on_group_changed(self.group_combo.currentText())

    def _on_group_changed(self, name: str) -> None:
        for g in self._discovered_groups:
            if g.name == name:
                if g.broken_keys:
                    self.target_key_edit.setText(g.broken_keys[0])
                donor = next((k for k in g.state_keys if k not in g.broken_keys), "")
                if donor:
                    self.donor_key_edit.setText(donor)
                break

    def _on_inspect(self) -> None:
        src = self._require_input_pdf()
        if src is None:
            return
        radios_only = self.radios_only_cb.isChecked()
        self.append_log(f"Inspecting {src} (radios_only={radios_only})...")

        def task() -> str:
            fields = inspect_pdf_fields(src, radios_only=radios_only)
            lines = [f"Found {len(fields)} field(s):"]
            for info in fields:
                lines.append(
                    f"=== {info.path} (FT={info.field_type}, V={info.value}, AS={info.appearance_state}) ==="
                )
                for st in info.streams:
                    flag = " [SAME AS /Off]" if st.matches_off else ""
                    lines.append(f"  {st.key}: stream={st.is_stream} bytes={st.num_bytes} bbox={st.bbox}{flag}")
            return NL.join(lines)

        self._start_worker(task)

    def _on_repair(self) -> None:
        src = self._require_input_pdf()
        if src is None:
            return
        dst_raw = self.repair_dst_picker.text()
        if not dst_raw:
            QMessageBox.warning(self, "Missing Output", "Please select an output PDF path.")
            return
        dst = Path(dst_raw)
        if src.resolve() == dst.resolve():
            QMessageBox.warning(self, "Invalid Output", "Output PDF must be different from the source PDF.")
            return
        group_name = self.group_combo.currentText().strip()
        target_key = self.target_key_edit.text().strip() or "/0"
        donor_key = self.donor_key_edit.text().strip() or None
        need_app = self.need_appearances_cb.isChecked()
        self.append_log(f"Repairing '{group_name}' ({target_key} <- {donor_key or 'auto'})...")

        def task() -> str:
            num_bytes = repair_radio_appearance(
                src_pdf=src,
                dst_pdf=dst,
                group_name=group_name,
                target_key=target_key,
                donor_key=donor_key,
                set_need_appearances=need_app,
            )
            return f"Saved repaired PDF to {dst} (donor stream bytes={num_bytes})"

        self._start_worker(task)

    def _on_preview_sign(self) -> None:
        src = self._require_input_pdf()
        if src is None:
            return
        sig_raw = self.sig_image_picker.text()
        if not sig_raw or not Path(sig_raw).exists():
            QMessageBox.warning(self, "Missing Signature", "Please select a valid signature image file.")
            return
        try:
            png_bytes, rect = render_signature_preview_png(
                src_pdf=src,
                sig_image=Path(sig_raw),
                label_text=self.label_edit.text().strip() or "İMZA",
                threshold=self.threshold_spin.value(),
                page_index=self.page_spin.value(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Preview Failed", str(exc))
            self.append_log(f"ERROR: Preview failed: {exc}")
            return

        self.append_log(f"Preview generated for signature box {rect}.")
        PreviewDialog(png_bytes, str(rect), self).exec()

    def _on_sign(self) -> None:
        src = self._require_input_pdf()
        if src is None:
            return
        sig_raw = self.sig_image_picker.text()
        dst_raw = self.sign_dst_picker.text()
        if not sig_raw or not Path(sig_raw).exists():
            QMessageBox.warning(self, "Missing Signature", "Please select a valid signature image file.")
            return
        if not dst_raw:
            QMessageBox.warning(self, "Missing Output", "Please select an output signed PDF path.")
            return

        sig_path = Path(sig_raw)
        dst = Path(dst_raw)
        if src.resolve() == dst.resolve():
            QMessageBox.warning(self, "Invalid Output", "Output PDF must be different from the source PDF.")
            return
        label = self.label_edit.text().strip() or "İMZA"
        threshold = self.threshold_spin.value()
        page_index = self.page_spin.value()
        flatten = self.flatten_cb.isChecked()
        self.append_log(f"Signing {src} with {sig_path.name} -> {dst}...")

        def task() -> str:
            rect = sign_pdf(
                src_pdf=src,
                sig_image=sig_path,
                dst_pdf=dst,
                label_text=label,
                threshold=threshold,
                flatten=flatten,
                page_index=page_index,
            )
            return f"Saved signed PDF to {dst} (signature rect={rect})"

        self._start_worker(task)


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
