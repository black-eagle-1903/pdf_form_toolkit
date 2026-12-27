# pdf_form_toolkit

A lightweight Python toolkit with both a **CLI** and a **PySide6 desktop GUI** to:
1. Inspect AcroForm fields and `/AP/N` appearance streams (flagging broken streams that match `/Off`).
2. Repair broken radio button appearance streams by cloning a working sibling stream.
3. Embed handwritten signatures into detected signature boxes while preserving existing form widget values.

## Installation

```bash
pip install -e .
```

For development and tests:
```bash
pip install -e ".[dev]"
pytest
```

## Desktop GUI (PySide6)

```bash
pdf-form-toolkit-gui
```
*(Or `python -m pdf_form_toolkit.gui` if your Python `Scripts` folder is not on `PATH`.)*

### GUI Highlights
- File dialogs for input/output PDFs and signature images
- **Populate from PDF** button in the Repair tab to discover radio groups and state keys automatically
- **Preview Signature Box** button in the Sign tab to inspect the detected placement before saving
- Background worker thread (`QThread`) so the UI remains responsive
- Live timestamped **Activity Log** panel

## CLI Usage

```bash
# Inspect AcroForm fields and radio streams
pdf-form-toolkit inspect input.pdf --radios-only

# Repair a broken radio button appearance stream
pdf-form-toolkit repair input.pdf output_fixed.pdf --group "Radio Button 7" --target /0 --donor /1 --set-need-appearances

# Sign a PDF form
pdf-form-toolkit sign output_fixed.pdf signature.jpg output_signed.pdf --label "İMZA"
```

## Known Limitations
- **XFA forms** are not supported (AcroForm only).
- **Encrypted / password-protected PDFs** must be unlocked before processing.
- **Flattening** (`--flatten`) is irreversible; verify all filled fields in a PDF viewer before flattening.
- Overwriting the source PDF in place (`src_pdf == dst_pdf`) is blocked by default to protect original files.
