"""Utilities for safely inspecting AcroForm fields and appearance streams."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pikepdf


@dataclass
class StreamInfo:
    key: str
    is_stream: bool
    num_bytes: int
    bbox: list[float] | None
    matches_off: bool = False


@dataclass
class FieldInfo:
    path: str
    field_type: str | None
    value: str | None
    appearance_state: str | None
    streams: list[StreamInfo]


@dataclass
class RadioGroupInfo:
    name: str
    state_keys: list[str]
    broken_keys: list[str]


def _safe_bbox(stream_obj: pikepdf.Stream) -> list[float] | None:
    bbox = stream_obj.get("/BBox")
    if isinstance(bbox, pikepdf.Array):
        try:
            return [float(x) for x in bbox]
        except Exception:
            return None
    return None


def _collect_fields(field: pikepdf.Object, path: str, results: list[FieldInfo], radios_only: bool) -> None:
    name = str(field.get("/T", ""))
    current_path = f"{path}.{name}".strip(".") if name else path

    if "/Kids" in field:
        for idx, kid in enumerate(field["/Kids"]):
            _collect_fields(kid, f"{current_path}[{idx}]", results, radios_only)
        return

    parent = field.get("/Parent")
    ft = field.get("/FT") or (parent.get("/FT") if isinstance(parent, pikepdf.Dictionary) else None)
    val = field.get("/V") or (parent.get("/V") if isinstance(parent, pikepdf.Dictionary) else None)
    as_state = field.get("/AS")

    if radios_only and str(ft) != "/Btn":
        return

    ap = field.get("/AP")
    ap_n = ap.get("/N") if isinstance(ap, pikepdf.Dictionary) else None
    streams: list[StreamInfo] = []
    off_bytes: bytes | None = None

    if isinstance(ap_n, pikepdf.Dictionary):
        off_obj = ap_n.get("/Off")
        if isinstance(off_obj, pikepdf.Stream):
            off_bytes = off_obj.read_bytes()

        for key, obj in ap_n.items():
            key_str = str(key)
            if isinstance(obj, pikepdf.Stream):
                raw = obj.read_bytes()
                streams.append(
                    StreamInfo(
                        key=key_str,
                        is_stream=True,
                        num_bytes=len(raw),
                        bbox=_safe_bbox(obj),
                        matches_off=(key_str != "/Off" and off_bytes is not None and raw == off_bytes),
                    )
                )
            else:
                streams.append(
                    StreamInfo(key=key_str, is_stream=False, num_bytes=0, bbox=None, matches_off=False)
                )

    results.append(
        FieldInfo(
            path=current_path,
            field_type=str(ft) if ft is not None else None,
            value=str(val) if val is not None else None,
            appearance_state=str(as_state) if as_state is not None else None,
            streams=streams,
        )
    )


def inspect_pdf_fields(pdf_path: Path, radios_only: bool = False) -> list[FieldInfo]:
    """Inspect AcroForm leaf fields and their normal appearance streams."""
    results: list[FieldInfo] = []
    with pikepdf.open(pdf_path) as pdf:
        acro = pdf.Root.get("/AcroForm")
        if not isinstance(acro, pikepdf.Dictionary) or "/Fields" not in acro:
            return results
        for field in acro["/Fields"]:
            _collect_fields(field, "", results, radios_only=radios_only)
    return results


def discover_radio_groups(pdf_path: Path) -> list[RadioGroupInfo]:
    """Discover button/radio groups with kids, their state keys, and potentially broken keys."""
    groups: list[RadioGroupInfo] = []

    def _walk(field: pikepdf.Object) -> None:
        if "/Kids" in field:
            ft = str(field.get("/FT", ""))
            name = str(field.get("/T", ""))
            if name and ft == "/Btn":
                state_keys: list[str] = []
                broken_keys: list[str] = []
                for kid in field["/Kids"]:
                    ap = kid.get("/AP")
                    ap_n = ap.get("/N") if isinstance(ap, pikepdf.Dictionary) else None
                    if not isinstance(ap_n, pikepdf.Dictionary):
                        continue
                    off_obj = ap_n.get("/Off")
                    off_bytes = off_obj.read_bytes() if isinstance(off_obj, pikepdf.Stream) else None
                    for key, obj in ap_n.items():
                        key_str = str(key)
                        if key_str == "/Off":
                            continue
                        if key_str not in state_keys:
                            state_keys.append(key_str)
                        if isinstance(obj, pikepdf.Stream) and off_bytes is not None:
                            if obj.read_bytes() == off_bytes and key_str not in broken_keys:
                                broken_keys.append(key_str)
                if state_keys:
                    groups.append(RadioGroupInfo(name=name, state_keys=state_keys, broken_keys=broken_keys))
            for kid in field["/Kids"]:
                _walk(kid)

    with pikepdf.open(pdf_path) as pdf:
        acro = pdf.Root.get("/AcroForm")
        if isinstance(acro, pikepdf.Dictionary) and "/Fields" in acro:
            for f in acro["/Fields"]:
                _walk(f)
    return groups
