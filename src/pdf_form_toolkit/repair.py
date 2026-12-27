"""Repair utilities for broken AcroForm radio button appearance streams."""

from __future__ import annotations

from pathlib import Path
import pikepdf


def _ensure_distinct_paths(src_pdf: Path, dst_pdf: Path) -> None:
    if src_pdf.resolve() == dst_pdf.resolve():
        raise ValueError("Output PDF path must be different from the source PDF path to avoid overwriting the original.")


def _find_group(fields: pikepdf.Array, group_name: str) -> pikepdf.Dictionary | None:
    for field in fields:
        if str(field.get("/T", "")) == group_name and "/Kids" in field:
            return field
        if "/Kids" in field:
            found = _find_group(field["/Kids"], group_name)
            if found is not None:
                return found
    return None


def _clone_stream_same_pdf(pdf: pikepdf.Pdf, src_stream: pikepdf.Stream) -> pikepdf.Stream:
    new_stream = pdf.make_stream(src_stream.read_bytes())
    for key in ("/Resources", "/BBox", "/Matrix", "/Subtype"):
        if key in src_stream:
            new_stream[key] = src_stream[key]
    return new_stream


def repair_radio_appearance(
    src_pdf: Path,
    dst_pdf: Path,
    group_name: str,
    target_key: str = "/0",
    donor_key: str | None = None,
    set_need_appearances: bool = False,
) -> int:
    """Copy a working appearance stream into a broken radio button state.

    Returns the byte size of the cloned donor stream.
    """
    _ensure_distinct_paths(src_pdf, dst_pdf)

    if not target_key.startswith("/"):
        target_key = f"/{target_key}"
    if donor_key is not None and not donor_key.startswith("/"):
        donor_key = f"/{donor_key}"

    with pikepdf.open(src_pdf) as pdf:
        acro = pdf.Root.get("/AcroForm")
        if not isinstance(acro, pikepdf.Dictionary) or "/Fields" not in acro:
            raise RuntimeError("AcroForm fields not found in PDF.")

        group = _find_group(acro["/Fields"], group_name)
        if group is None:
            raise RuntimeError(f"Radio group not found: {group_name}")

        kids = list(group["/Kids"])
        donor_stream: pikepdf.Stream | None = None
        for kid in kids:
            ap_n = kid.get("/AP", {}).get("/N")
            if not isinstance(ap_n, pikepdf.Dictionary):
                continue
            for key, val in ap_n.items():
                key_str = str(key)
                if key_str == "/Off" or key_str == target_key:
                    continue
                if donor_key is not None and key_str != donor_key:
                    continue
                if isinstance(val, pikepdf.Stream):
                    donor_stream = val
                    break
            if donor_stream is not None:
                break

        if donor_stream is None:
            raise RuntimeError(f"No suitable donor stream found in group: {group_name}")

        updated = False
        for kid in kids:
            ap_n = kid.get("/AP", {}).get("/N")
            if isinstance(ap_n, pikepdf.Dictionary) and target_key in ap_n:
                ap_n[target_key] = _clone_stream_same_pdf(pdf, donor_stream)
                updated = True

        if not updated:
            raise RuntimeError(f"Target key {target_key} not found in group: {group_name}")

        if set_need_appearances:
            acro["/NeedAppearances"] = pikepdf.Boolean(True)

        pdf.save(dst_pdf)
        return len(donor_stream.read_bytes())
