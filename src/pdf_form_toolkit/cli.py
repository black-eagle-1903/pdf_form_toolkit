"""Command-line interface for pdf_form_toolkit."""

from __future__ import annotations

import argparse
from pathlib import Path

from .inspector import inspect_pdf_fields
from .repair import repair_radio_appearance
from .signer import sign_pdf


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf-form-toolkit",
        description="Inspect AcroForm fields, repair radio appearance streams, and sign PDFs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect AcroForm fields and appearance streams.")
    p_inspect.add_argument("pdf", type=Path, help="Input PDF path.")
    p_inspect.add_argument("--radios-only", action="store_true", help="Show only button/radio widgets.")

    p_repair = sub.add_parser("repair", help="Repair a broken radio button appearance stream.")
    p_repair.add_argument("src_pdf", type=Path, help="Input PDF path.")
    p_repair.add_argument("dst_pdf", type=Path, help="Output PDF path.")
    p_repair.add_argument("--group", required=True, help="Radio button group name (e.g. 'Radio Button 7').")
    p_repair.add_argument("--target", default="/0", help="Broken state key to replace (default: /0).")
    p_repair.add_argument("--donor", default=None, help="Optional donor state key (e.g. /1).")
    p_repair.add_argument(
        "--set-need-appearances",
        action="store_true",
        help="Set /AcroForm /NeedAppearances to true on output PDF.",
    )

    p_sign = sub.add_parser("sign", help="Embed a signature image into the detected signature box.")
    p_sign.add_argument("src_pdf", type=Path, help="Input PDF path.")
    p_sign.add_argument("signature", type=Path, help="Signature image path (JPEG/PNG).")
    p_sign.add_argument("dst_pdf", type=Path, help="Output PDF path.")
    p_sign.add_argument("--label", default="İMZA", help="Signature box label text (default: İMZA).")
    p_sign.add_argument("--threshold", type=int, default=235, help="White background threshold (0-255).")
    p_sign.add_argument("--page", type=int, default=-1, help="Page index to sign (default: -1, last page).")
    p_sign.add_argument("--flatten", action="store_true", help="Bake annotations after signing.")

    return parser


def main() -> None:
    args = build_parser().parse_args()

    if args.command == "inspect":
        fields = inspect_pdf_fields(args.pdf, radios_only=args.radios_only)
        for info in fields:
            print(f"=== {info.path} (FT={info.field_type}, V={info.value}, AS={info.appearance_state}) ===")
            for st in info.streams:
                flag = " [SAME AS /Off]" if st.matches_off else ""
                print(f"  {st.key}: stream={st.is_stream} bytes={st.num_bytes} bbox={st.bbox}{flag}")

    elif args.command == "repair":
        num_bytes = repair_radio_appearance(
            src_pdf=args.src_pdf,
            dst_pdf=args.dst_pdf,
            group_name=args.group,
            target_key=args.target,
            donor_key=args.donor,
            set_need_appearances=args.set_need_appearances,
        )
        print(f"Saved: {args.dst_pdf} (donor stream bytes={num_bytes})")

    elif args.command == "sign":
        rect = sign_pdf(
            src_pdf=args.src_pdf,
            sig_image=args.signature,
            dst_pdf=args.dst_pdf,
            label_text=args.label,
            threshold=args.threshold,
            flatten=args.flatten,
            page_index=args.page,
        )
        print(f"Saved: {args.dst_pdf} (signature rect={rect})")


if __name__ == "__main__":
    main()
