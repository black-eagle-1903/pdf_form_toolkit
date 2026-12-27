"""Smoke and synthetic AcroForm tests for pdf_form_toolkit."""

from pathlib import Path
import pikepdf
import pytest

from pdf_form_toolkit.cli import build_parser
from pdf_form_toolkit.inspector import discover_radio_groups, inspect_pdf_fields
from pdf_form_toolkit.repair import repair_radio_appearance


def _create_synthetic_radio_pdf(pdf_path: Path) -> None:
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(300, 300))

    off_stream = pdf.make_stream(b"q 0 0 10 10 re S Q")
    checked_stream = pdf.make_stream(b"q 0 0 10 10 re S 2 2 6 6 re f Q")

    parent = pdf.make_indirect(
        pikepdf.Dictionary(
            FT=pikepdf.Name("/Btn"),
            Ff=1 << 15,  # Radio button flag
            T="Radio Group 1",
            Kids=pikepdf.Array(),
        )
    )
    kid0 = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/Annot"),
            Subtype=pikepdf.Name("/Widget"),
            Rect=[20, 200, 32, 212],
            Parent=parent,
            AS=pikepdf.Name("/Off"),
            AP=pikepdf.Dictionary(N=pikepdf.Dictionary({"/0": off_stream, "/Off": off_stream})),
        )
    )
    kid1 = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/Annot"),
            Subtype=pikepdf.Name("/Widget"),
            Rect=[20, 180, 32, 192],
            Parent=parent,
            AS=pikepdf.Name("/Off"),
            AP=pikepdf.Dictionary(N=pikepdf.Dictionary({"/1": checked_stream, "/Off": off_stream})),
        )
    )
    parent["/Kids"].extend([kid0, kid1])
    page["/Annots"] = pikepdf.Array([kid0, kid1])
    pdf.Root["/AcroForm"] = pikepdf.Dictionary(Fields=pikepdf.Array([parent]))
    pdf.save(pdf_path)


def test_cli_subcommands():
    parser = build_parser()
    args = parser.parse_args(["repair", "in.pdf", "out.pdf", "--group", "G1", "--set-need-appearances"])
    assert args.command == "repair"
    assert args.set_need_appearances is True


def test_inspect_discover_and_repair(tmp_path: Path):
    src = tmp_path / "synthetic.pdf"
    dst = tmp_path / "repaired.pdf"
    _create_synthetic_radio_pdf(src)

    fields = inspect_pdf_fields(src, radios_only=True)
    assert len(fields) == 2

    groups = discover_radio_groups(src)
    assert len(groups) == 1
    assert groups[0].name == "Radio Group 1"
    assert "/0" in groups[0].broken_keys

    copied_bytes = repair_radio_appearance(
        src_pdf=src,
        dst_pdf=dst,
        group_name="Radio Group 1",
        target_key="/0",
        donor_key="/1",
        set_need_appearances=True,
    )
    assert copied_bytes > 0

    repaired_groups = discover_radio_groups(dst)
    assert repaired_groups[0].broken_keys == []


def test_repair_blocks_overwrite(tmp_path: Path):
    src = tmp_path / "synthetic.pdf"
    _create_synthetic_radio_pdf(src)
    with pytest.raises(ValueError):
        repair_radio_appearance(src, src, group_name="Radio Group 1")
