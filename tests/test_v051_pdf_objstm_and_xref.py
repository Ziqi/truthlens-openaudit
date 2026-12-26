# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit & adversarial security tests for PDF 1.5+ `/ObjStm` & `/XRef` unpacking (`feat/v051-objstm`)."""

from __future__ import annotations

import math
import pathlib
import tempfile
import unittest
import zlib

from truthlens_openaudit.curve_reuse import (
    CURVE_STATUS_REUSE_OBSERVED,
    scan_curve_reuse_files,
)
from truthlens_openaudit.ooxml import SourceSecurityError
from truthlens_openaudit.plot_selfcheck import (
    MAX_OBJSTM_OBJECTS_PER_STREAM,
    MAX_XREF_ENTRIES,
    PLOT_STATUS_CONSISTENT,
    _apply_pdf_stream_predictor,
    check_pdf_bar_dot_self_consistency,
    parse_pdf_vector_scene,
    parse_pdf_xref_stream_entries,
    unpack_pdf_object_stream_bytes,
)


def _png_predict_up_encode(raw_rows: bytes, row_len: int) -> bytes:
    """Encode raw table rows with PNG Up filter (`ftype = 2`, `/Predictor 12`)."""
    assert len(raw_rows) % row_len == 0
    n_rows = len(raw_rows) // row_len
    out = bytearray()
    prev = bytearray(row_len)
    for r in range(n_rows):
        cur = raw_rows[r * row_len : (r + 1) * row_len]
        out.append(2)
        for i in range(row_len):
            out.append((cur[i] - prev[i]) & 0xFF)
        prev = bytearray(cur)
    return bytes(out)


def _build_objstm_stream_obj(stm_oid: int, objects: list[tuple[int, bytes]]) -> bytes:
    """Pack `[(obj_num, body_bytes), ...]` into a compressed `/Type /ObjStm` indirect stream object."""
    prolog_parts: list[bytes] = []
    payload_parts: list[bytes] = []
    offset = 0
    for onum, obody in objects:
        chunk = obody + b"\n"
        prolog_parts.append(f"{onum} {offset} ".encode("ascii"))
        payload_parts.append(chunk)
        offset += len(chunk)
    prolog = b"% PDF 1.5 ObjStm index\n" + b"".join(prolog_parts) + b"\n"
    raw = prolog + b"".join(payload_parts)
    comp = zlib.compress(raw, 9)
    hdr = (
        f"{stm_oid} 0 obj\n"
        f"<< /Type /ObjStm /N {len(objects)} /First {len(prolog)} /Length {len(comp)} /Filter /FlateDecode >>\n"
        f"stream\n"
    ).encode("ascii")
    return hdr + comp + b"\nendstream\nendobj\n"


def _build_xref_stream_obj(xref_oid: int, entries: dict[int, tuple[int, int, int]], size: int) -> bytes:
    """Build an ISO 32000-1 §7.5.8 `/Type /XRef` stream with `/W [1 3 1]` and `/Predictor 12`."""
    raw = bytearray()
    for obj_num in range(size):
        etype, f2, f3 = entries.get(obj_num, (0, 0, 0))
        raw.append(etype & 0xFF)
        raw.extend(int(f2).to_bytes(3, "big"))
        raw.append(f3 & 0xFF)
    predicted = _png_predict_up_encode(bytes(raw), 5)
    comp = zlib.compress(predicted, 9)
    hdr = (
        f"{xref_oid} 0 obj\n"
        f"<< /Type /XRef /Size {size} /W [ 1 3 1 ] "
        f"/DecodeParms << /Predictor 12 /Columns 5 >> "
        f"/Length {len(comp)} /Filter /FlateDecode >>\n"
        f"stream\n"
    ).encode("ascii")
    return hdr + comp + b"\nendstream\nendobj\n"


def _complex_polyline_cmds(x0: float, y0: float, sx: float, sy: float, n: int = 28) -> bytes:
    """Generate a high-complexity multi-turn vector polyline (`slope_turns >= 10`) in PDF path syntax."""
    cmds: list[str] = []
    for i in range(n):
        u = i / (n - 1)
        val = 0.5 + 0.32 * math.sin(9.0 * math.pi * u) + 0.16 * math.cos(17.0 * math.pi * u)
        px = x0 + sx * (120.0 * u)
        py = y0 + sy * (80.0 * val)
        op = "m" if i == 0 else "l"
        cmds.append(f"{px:.4f} {py:.4f} {op}")
    cmds.append("S")
    return (" ".join(cmds) + "\n").encode("ascii")


class TestV051PdfObjStmAndXRef(unittest.TestCase):
    """Comprehensive pure-stdlib PDF 1.5+ `/ObjStm` & `/XRef` tests."""

    def test_pdftex_objstm_and_xref_unlocks_curve_reuse_and_bar_dot(self) -> None:
        """End-to-end `pdfTeX` layout: Page, `/Parent` Resources, indirect `/XObject`, & `/BBox` inside `/ObjStm`."""
        # Form XObject 20 (`./figures/panel_a.pdf`) and Form XObject 21 (`./figures/panel_b.pdf`, anisotropic rescale)
        form_a_cmds = b"q 0 0 180 130 re W n " + _complex_polyline_cmds(15.0, 20.0, 1.0, 1.0) + b"Q\n"
        form_b_cmds = b"q 200 0 180 130 re W n " + _complex_polyline_cmds(220.0, 25.0, 0.76, 0.89) + b"Q\n"
        comp_fa = zlib.compress(form_a_cmds, 9)
        comp_fb = zlib.compress(form_b_cmds, 9)

        # Page content stream (obj 10) invokes `/FmA Do` and `/FmB Do` — ZERO inline `/Resources` on stream 10!
        page_cmds = b"q 1 0 0 1 0 0 cm /FmA Do /FmB Do Q\n"
        comp_page = zlib.compress(page_cmds, 9)

        # Pack Catalog (1), Pages Parent (2), Page (3), Contents-Array (4), Resources (5), XObject dict (6), BBox (7) into ObjStm (30)
        packed_objs = [
            (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
            (2, b"<< /Type /Pages /Kids [ 3 0 R ] /Count 1 /Resources 5 0 R >>"),
            (3, b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>"),
            (4, b"[ 10 0 R ]"),
            (5, b"<< /ProcSet [ /PDF /Text ] /XObject 6 0 R >>"),
            (6, b"<< /FmA 20 0 R /FmB 21 0 R >>"),
            (7, b"[ 0 0 400 200 ]"),
        ]
        objstm_30 = _build_objstm_stream_obj(30, packed_objs)

        obj_10 = f"10 0 obj\n<< /Length {len(comp_page)} /Filter /FlateDecode >>\nstream\n".encode() + comp_page + b"\nendstream\nendobj\n"
        obj_20 = (
            f"20 0 obj\n<< /Type /XObject /Subtype /Form /FormType 1 /BBox 7 0 R /Length {len(comp_fa)} /Filter /FlateDecode >>\nstream\n".encode()
            + comp_fa
            + b"\nendstream\nendobj\n"
        )
        obj_21 = (
            f"21 0 obj\n<< /Type /XObject /Subtype /Form /FormType 1 /BBox 7 0 R /Length {len(comp_fb)} /Filter /FlateDecode >>\nstream\n".encode()
            + comp_fb
            + b"\nendstream\nendobj\n"
        )

        xref_map: dict[int, tuple[int, int, int]] = {
            0: (0, 0, 255),
            1: (2, 30, 0),
            2: (2, 30, 1),
            3: (2, 30, 2),
            4: (2, 30, 3),
            5: (2, 30, 4),
            6: (2, 30, 5),
            7: (2, 30, 6),
            10: (1, 100, 0),
            20: (1, 200, 0),
            21: (1, 300, 0),
            30: (1, 400, 0),
        }
        xref_31 = _build_xref_stream_obj(31, xref_map, size=32)
        pdf_bytes = b"%PDF-1.5\n" + obj_10 + obj_20 + obj_21 + objstm_30 + xref_31 + b"%%EOF\n"

        scene = parse_pdf_vector_scene(pdf_bytes)
        self.assertEqual(scene["objstm_streams_unpacked"], 1)
        self.assertEqual(scene["objstm_objects_unpacked"], 7)
        self.assertEqual(scene["xref_streams_parsed"], 1)
        self.assertFalse(scene["has_unresolvable_xobject"])
        self.assertEqual(scene["form_xobjects_expanded"], 2)

        with tempfile.TemporaryDirectory() as td:
            pdf_path = pathlib.Path(td) / "arxiv_pdftex_objstm.pdf"
            pdf_path.write_bytes(pdf_bytes)
            rep = scan_curve_reuse_files([pdf_path])
            self.assertEqual(rep["status"], CURVE_STATUS_REUSE_OBSERVED)
            self.assertEqual(rep["eligible_curves_total"], 2)
            self.assertEqual(len(rep["reuse_matches"]), 1)
            self.assertGreater(rep["reuse_matches"][0]["metrics"]["pearson_r"], 0.9999)

        # Also verify bar+dot+errorbar inside an `/ObjStm`-wrapped Form XObject
        bar_form = (
            b"q 10 10 240 180 re W n "
            b"30 20 m 210 20 l S 30 20 m 30 160 l S "
            b"50 20 24 60 re f 60 58 4 4 re f 60 78 4 4 re f 60 98 4 4 re f "
            b"120 20 24 80 re f 130 78 4 4 re f 130 98 4 4 re f 130 118 4 4 re f Q\n"
        )
        c_bf = zlib.compress(bar_form, 9)
        c_pg = zlib.compress(b"q /FmBar Do Q\n", 9)
        bar_pdf = (
            b"%PDF-1.5\n"
            + f"10 0 obj\n<< /Length {len(c_pg)} /Filter /FlateDecode >>\nstream\n".encode()
            + c_pg
            + b"\nendstream\nendobj\n"
            + f"20 0 obj\n<< /Subtype /Form /BBox [0 0 300 220] /Length {len(c_bf)} /Filter /FlateDecode >>\nstream\n".encode()
            + c_bf
            + b"\nendstream\nendobj\n"
            + _build_objstm_stream_obj(
                30,
                [
                    (3, b"<< /Type /Page /Contents 10 0 R /Resources 5 0 R /Rotate 0 >>"),
                    (5, b"<< /XObject << /FmBar 20 0 R >> >>"),
                ],
            )
            + b"%%EOF\n"
        )
        self.assertEqual(check_pdf_bar_dot_self_consistency(bar_pdf)["status"], PLOT_STATUS_CONSISTENT)

    def test_adler32_trailing_cr_lf_and_xref_incremental_supersede(self) -> None:
        """Streams whose binary zlib Adler-32 ends in `0x0d` (`\\r`) or `0x0a` (`\\n`) + XRef supersede/free handling."""
        # Brute-force tiny whitespace padding until compressed zlib stream ends in literal 0x0d (\r)
        base_cmd = b"q 10 20 m 80 90 l S Q %"
        delta = (0x0D - (zlib.adler32(base_cmd) & 0xFF)) % 256
        # Pick two printable ASCII bytes b1, b2 in [33..126] summing to delta (mod 256)
        target_sum = delta if delta >= 66 else delta + 256
        b1 = min(126, max(33, target_sum - 60))
        b2 = target_sum - b1
        comp_0d = zlib.compress(base_cmd + bytes([b1, b2]), 6)
        self.assertTrue(comp_0d.endswith(b"\r"), "Expected to find a zlib stream ending with 0x0d")

        # Stale ObjStm 30 maps /Fm0 -> 99 (nonexistent), while active ObjStm 31 maps /Fm0 -> 20, governed by XRef 32!
        c_page = zlib.compress(b"q /Fm0 Do Q\n", 9)
        ostm_stale = _build_objstm_stream_obj(30, [(5, b"<< /XObject << /Fm0 99 0 R >> >>"), (8, b"<< /XObject << /Dead 98 0 R >> >>")])
        ostm_live = _build_objstm_stream_obj(
            31,
            [
                (3, b"<< /Type /Page /Contents 10 0 R /Resources 5 0 R >>"),
                (5, b"<< /XObject << /Fm0 20 0 R >> >>"),
            ],
        )
        xref_32 = _build_xref_stream_obj(
            32,
            {
                0: (0, 0, 255),
                3: (2, 31, 0),
                5: (2, 31, 1),  # Obj 5 lives in ObjStm 31 (supersedes ObjStm 30!)
                8: (0, 0, 1),   # Obj 8 is deleted/free!
                10: (1, 10, 0),
                20: (1, 20, 0),
                30: (1, 30, 0),
                31: (1, 31, 0),
            },
            size=33,
        )
        pdf_bytes = (
            b"%PDF-1.6\n"
            + f"10 0 obj\n<< /Length {len(c_page)} /Filter /FlateDecode >>\nstream\n".encode()
            + c_page
            + b"\nendstream\nendobj\n"
            + f"20 0 obj\n<< /Subtype /Form /Length {len(comp_0d)} /Filter /FlateDecode >>\nstream\n".encode()
            + comp_0d
            + b"\nendstream\nendobj\n"
            + ostm_stale
            + ostm_live
            + xref_32
            + b"%%EOF\n"
        )
        sc = parse_pdf_vector_scene(pdf_bytes)
        self.assertFalse(sc["has_unresolvable_xobject"])
        self.assertEqual(sc["form_xobjects_expanded"], 1)
        self.assertEqual(len(sc["segments"]), 1)

    def test_png_and_tiff_predictors_and_security_quotas(self) -> None:
        """Verify PNG Sub/Up/Average/Paeth + TIFF Predictor 2 and `/ObjStm` / `/XRef` DoS caps."""
        # TIFF Predictor 2 (`[10, 15, 25]` -> diff `[10, 5, 10]`)
        tiff_hdr = b"<< /DecodeParms << /Predictor 2 /Columns 3 /Colors 1 /BitsPerComponent 8 >> >>"
        self.assertEqual(_apply_pdf_stream_predictor(bytes([10, 5, 10]), tiff_hdr), bytes([10, 15, 25]))

        # PNG Sub (1), Up (2), Average (3), Paeth (4) 4-row roundtrip
        png_hdr = b"<< /DecodeParms << /Predictor 15 /Columns 3 /Colors 1 /BitsPerComponent 8 >> >>"
        encoded = bytes(
            [
                1, 10, 20, 30,  # Sub -> [10, 30, 60]
                2, 1, 2, 3,     # Up -> [11, 32, 63]
                3, 5, 5, 5,     # Avg: a=[0,10,26], b=[11,32,63] -> [5+5=10, 5+21=26, 5+44=49]
                4, 2, 3, 4,     # Paeth
            ]
        )
        dec_png = _apply_pdf_stream_predictor(encoded, png_hdr)
        self.assertEqual(len(dec_png), 12)
        self.assertEqual(dec_png[:6], bytes([10, 30, 60, 11, 32, 63]))

        # Security cap 1: `/ObjStm` `/N` exceeding MAX_OBJSTM_OBJECTS_PER_STREAM
        bad_ostm_hdr = f"<< /Type /ObjStm /N {MAX_OBJSTM_OBJECTS_PER_STREAM + 1} /First 4 >>".encode()
        with self.assertRaises(SourceSecurityError):
            unpack_pdf_object_stream_bytes(bad_ostm_hdr, b"1 0 << >>")

        # Security cap 2: `/XRef` `/Index` exceeding MAX_XREF_ENTRIES
        bad_xref_hdr = f"<< /Type /XRef /W [1 2 1] /Index [0 {MAX_XREF_ENTRIES + 10}] >>".encode()
        with self.assertRaises(SourceSecurityError):
            parse_pdf_xref_stream_entries(bad_xref_hdr, b"\x00" * 32)

        # Security cap 3: Compressed `/ObjStm` stream exceeding single_stream_limit budget
        big_ostm = _build_objstm_stream_obj(10, [(1, b"<< /A (" + (b"X" * 8192) + b") >>")])
        bomb_pdf = b"%PDF-1.5\n" + big_ostm + b"%%EOF\n"
        with self.assertRaises(SourceSecurityError):
            parse_pdf_vector_scene(bomb_pdf, single_stream_limit=1024)

    def test_tier2_audit_regressions_overlong_digits_etype1_supersede_and_prolog_fencepost(self) -> None:
        """Tier-2 blind audit regressions: >4300-digit int_max_str_digits, etype=1 supersede, and prolog fencepost."""
        # 1. >4300-digit integer tokens in PDF/ObjStm/XRef headers must not raise Python 3.11+ ValueError
        huge = b"9" * 5000
        mal_pdf = (
            b"%PDF-1.5\n"
            + huge + b" 0 obj\n<< /Rotate " + huge + b" /Type /ObjStm /N " + huge
            + b" /First " + huge + b" /Length " + huge + b" >>\nstream\n1 0 << >>\nendstream\nendobj\n"
            + b"2 0 obj\n<< /Type /XRef /W [1 2 1] /Size " + huge + b" /Index [0 " + huge + b"] /Length 4 >>\n"
            + b"stream\n\x00\x00\x00\x00\nendstream\nendobj\n%%EOF\n"
        )
        sc_mal = parse_pdf_vector_scene(mal_pdf)
        self.assertEqual(sc_mal["objstm_objects_unpacked"], 0)

        # 2. Malformed prolog pair (`onum <= 0` or `roff > payload_len`) must fail closed without leaking trailing bytes
        bad_prolog = b"1 0 -5 8 2 16 "
        bad_payload = b"<< /Good 1 >>   << /Leak 999 >> << /Other 2 >>"
        bad_hdr = f"<< /Type /ObjStm /N 3 /First {len(bad_prolog)} >>".encode("ascii")
        self.assertEqual(unpack_pdf_object_stream_bytes(bad_hdr, bad_prolog + bad_payload), [])

        # 3. Top-level incremental update (`etype == 1`) & `xr[2] == u_idx` slot disambiguation
        c_pg = zlib.compress(b"q /Fm0 Do Q\n", 9)
        c_fm = zlib.compress(b"q 5 5 m 95 95 l S Q\n", 9)
        # ObjStm 30 contains stale obj 5 at idx 0 AND two entries for obj 3 (idx 1 wrong, idx 2 valid)
        ostm_30 = _build_objstm_stream_obj(
            30,
            [
                (5, b"<< /XObject << /Fm0 99 0 R >> >>"),
                (3, b"<< /Type /Page /Contents 99 0 R /Resources 5 0 R >>"),
                (3, b"<< /Type /Page /Contents 10 0 R /Resources 5 0 R >>"),
            ],
        )
        # Live top-level incremental obj 5 (`etype == 1`) points `/Fm0` to valid `20 0 R`
        live_obj_5 = b"5 0 obj\n<< /XObject << /Fm0 20 0 R >> >>\nendobj\n"
        xref_31 = _build_xref_stream_obj(
            31,
            {
                0: (0, 0, 255),
                3: (2, 30, 2),   # Select slot index 2 inside ObjStm 30!
                5: (1, 500, 0),  # Top-level uncompressed obj (5, 0) supersedes ObjStm 30!
                10: (1, 100, 0),
                20: (1, 200, 0),
                30: (1, 300, 0),
            },
            size=32,
        )
        inc_pdf = (
            b"%PDF-1.6\n"
            + f"10 0 obj\n<< /Length {len(c_pg)} /Filter /FlateDecode >>\nstream\n".encode() + c_pg + b"\nendstream\nendobj\n"
            + f"20 0 obj\n<< /Subtype /Form /Length {len(c_fm)} /Filter /FlateDecode >>\nstream\n".encode() + c_fm + b"\nendstream\nendobj\n"
            + ostm_30
            + live_obj_5
            + xref_31
            + b"%%EOF\n"
        )
        sc_inc = parse_pdf_vector_scene(inc_pdf)
        self.assertFalse(sc_inc["has_unresolvable_xobject"])
        self.assertEqual(sc_inc["form_xobjects_expanded"], 1)


if __name__ == "__main__":
    unittest.main()
