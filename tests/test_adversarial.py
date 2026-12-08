# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Adversarial security, boundary-limit & regression tests for truthlens-openaudit."""

from __future__ import annotations

import io
import math
import struct
import subprocess
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

from truthlens_openaudit import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_MISMATCH,
    SourceSecurityError,
    build_rfc3161_tsq,
    check_grim,
    check_grim_grimmer_sprite,
    check_grimmer,
    create_t0_snapshot,
    create_t0_snapshot_from_bytes,
    lint_source_path,
    parse_strict_int,
    parse_xlsx_bytes,
    safe_parse_xml_bytes,
    validate_ooxml_zip_safety,
    verify_rfc3161_response,
)
from truthlens_openaudit.ooxml import _safe_zip_read, is_percentage_numfmt_code
from truthlens_openaudit.t0_snapshot import (
    DEFAULT_TSA_URL,
    _OID_SHA256_BYTES,
    _der_tlv,
    _parse_der_tlv,
    _verify_rfc3161_openssl,
)


class TestOpenAuditAdversarial(unittest.TestCase):
    def test_strict_int_and_numeric_bounds_rejection(self) -> None:
        for bad in ("10.9", 10.9, True, False, "nan", "inf", "", "1" * 70, object(), float("inf"), Decimal("10.5")):
            with self.assertRaises(ValueError):
                parse_strict_int(bad, min_val=1, max_val=100_000)

        with self.assertRaises(ValueError):
            check_grim("3.00", 100_001)
        with self.assertRaises(ValueError):
            check_grim("3.00", 10, items_per_scale=1_001)
        with self.assertRaises(ValueError):
            check_grim("3." + "0" * 15, 10)
        with self.assertRaises(ValueError):
            check_grim(True, 10)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            check_grim(float("nan"), 10)
        with self.assertRaises(ValueError):
            check_grimmer("3.00", "-1.00", 10)
        with self.assertRaises(ValueError):
            check_grimmer("3.00", "1.00", 10, dispersion_kind="IQR")
        with self.assertRaises(ValueError):
            check_grim_grimmer_sprite(mean="3.00", n=5, dispersion="1.00", scale_min=5, scale_max=1)

    def test_p0_3_and_p0_4_zero_truncation_regressions(self) -> None:
        # P0-3: N=53 prime, target sum S=270 is 32nd candidate (outside [:20] preview!)
        n_p = 53
        sd_p = f"{math.sqrt((n_p * 1380 - 270 * 270) / (n_p * (n_p - 1))):.6f}"
        g = check_grim("5", n_p)
        self.assertGreaterEqual(g["feasible_sums_total_count"], 52)
        self.assertNotIn(270, g["feasible_sums_preview"])
        gm = check_grimmer("5", sd_p, n_p)
        self.assertEqual(gm["status"], GRIM_STATUS_CONSISTENT)

        # P0-4: N=60, bounds [0, 2], >15 infeasible Q pairs pruned before finding feasible witness
        sp = check_grim_grimmer_sprite(mean="0.50", n=60, dispersion="1", scale_min=0, scale_max=2)
        self.assertEqual(sp["status"], GRIM_STATUS_CONSISTENT)
        self.assertTrue(sp["sprite"]["feasible"])
        self.assertGreaterEqual(sp["sprite"]["pruned_pairs_count"], 15)

        # Domain & pair budgets MUST return INCONCLUSIVE_*, NEVER GRANULARITY_MISMATCH
        dom = check_grim_grimmer_sprite(mean="5", n=n_p, dispersion=sd_p, max_enumerated_sums=4)
        self.assertEqual(dom["status"], GRIM_STATUS_INCONCLUSIVE_DOMAIN)
        self.assertNotEqual(dom["status"], GRIM_STATUS_MISMATCH)

        bud = check_grim_grimmer_sprite(mean="0.50", n=60, dispersion="1", scale_min=0, scale_max=2, max_sprite_pairs=0)
        self.assertEqual(bud["sprite"]["status"], GRIM_STATUS_INCONCLUSIVE_BUDGET)
        self.assertNotEqual(bud["status"], GRIM_STATUS_MISMATCH)

    def test_zip_bomb_and_xxe_defenses(self) -> None:
        # 1. Compression ratio > 100:1
        b_ratio = io.BytesIO()
        with zipfile.ZipFile(b_ratio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/worksheets/sheet1.xml", b"0" * (1024 * 1024))
        with self.assertRaises(SourceSecurityError):
            validate_ooxml_zip_safety(b_ratio.getvalue())

        # 2. > 2,000 entries
        b_cnt = io.BytesIO()
        with zipfile.ZipFile(b_cnt, "w", compression=zipfile.ZIP_STORED) as zf:
            for i in range(2005):
                zf.writestr(f"e{i}.xml", b"a")
        with self.assertRaises(SourceSecurityError):
            validate_ooxml_zip_safety(b_cnt.getvalue())

        # 3. Missing workbook.xml / bad zip
        b_empty = io.BytesIO()
        with zipfile.ZipFile(b_empty, "w") as zf:
            zf.writestr("hello.txt", b"world")
        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(b_empty.getvalue())
        with self.assertRaises(SourceSecurityError):
            validate_ooxml_zip_safety(b"not-a-zip")

        # 4. XXE / DOCTYPE / ENTITY rejection (UTF-8, UTF-16LE/BE with & without BOM, UTF-32LE/BE, NUL bytes)
        xxe_str = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><workbook/>'
        for enc_payload in (
            b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><r/>',
            xxe_str.encode("utf-16"),          # UTF-16LE with BOM
            xxe_str.encode("utf-16-le"),       # UTF-16LE without BOM
            b"\xfe\xff" + xxe_str.encode("utf-16-be"),  # UTF-16BE with BOM
            xxe_str.encode("utf-16-be"),       # UTF-16BE without BOM
            xxe_str.encode("utf-32"),          # UTF-32LE with BOM
            b"\x00\x00\xfe\xff" + xxe_str.encode("utf-32-be"),  # UTF-32BE with BOM
            xxe_str.encode("utf-32-le"),       # UTF-32LE without BOM
            xxe_str.encode("utf-32-be"),       # UTF-32BE without BOM
            b"\xef\xbb\xbf<!doctype x><r/>",   # UTF-8-SIG lowercase
            b"<root>\x00</root>",              # Embedded NUL byte
            b"\x80\x81<root/>",                # Invalid UTF-8
        ):
            with self.assertRaises(SourceSecurityError):
                safe_parse_xml_bytes(enc_payload, member_name="x.xml")

        # Valid UTF-16LE clean XML parses cleanly without false blocking
        clean_u16 = '<?xml version="1.0" encoding="UTF-16"?><root>ok</root>'.encode("utf-16")
        el_u16 = safe_parse_xml_bytes(clean_u16, member_name="clean_u16.xml")
        self.assertEqual(el_u16.tag, "root")
        self.assertEqual(el_u16.text, "ok")

        # Full .xlsx carrying UTF-16LE XXE inside xl/workbook.xml is blocked end-to-end
        b_u16_xlsx = io.BytesIO()
        with zipfile.ZipFile(b_u16_xlsx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/workbook.xml", xxe_str.encode("utf-16"))
        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(b_u16_xlsx.getvalue())

    def test_spoofed_zip_header_aborted_mid_stream_and_budget_caps(self) -> None:
        """P0-A: Spoofed ZIP Central Directory file_size=10 with actual 200 KiB stream aborts mid-stream."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/workbook.xml", b"0" * (200 * 1024))
            zf.writestr("xl/_rels/workbook.xml.rels", b"<Relationships/>")
        raw = bytearray(buf.getvalue())

        # Patch uncompressed_size (4 bytes) to 10 in Local File Header (PK\x03\x04 +22) and Central Dir (PK\x01\x02 +24)
        lfh_pos = raw.index(b"PK\x03\x04")
        cdh_pos = raw.index(b"PK\x01\x02")
        struct.pack_into("<I", raw, lfh_pos + 22, 10)
        struct.pack_into("<I", raw, cdh_pos + 24, 10)
        spoofed = bytes(raw)

        # Declared Central Directory looks tiny (10 bytes), so header pre-check passes...
        validate_ooxml_zip_safety(spoofed)
        # ...but streaming _safe_zip_read() via zf.open() aborts immediately on live ratio > 100:1!
        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(spoofed)

        # Also verify explicit per-member and cumulative streaming caps in _safe_zip_read
        buf_small = io.BytesIO()
        with zipfile.ZipFile(buf_small, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("m.xml", b"A" * 1024)
        with zipfile.ZipFile(io.BytesIO(buf_small.getvalue())) as zf:
            with self.assertRaises(SourceSecurityError):
                _safe_zip_read(zf, "m.xml", max_member_bytes=512)
            with self.assertRaises(SourceSecurityError):
                _safe_zip_read(zf, "m.xml", budget={"total_bytes": 400}, max_total_bytes=1000)
            with self.assertRaises(SourceSecurityError):
                _safe_zip_read(zf, "does_not_exist.xml")

        # Spoofed compress_size > archive length is rejected by validate_ooxml_zip_safety
        raw_bad_csz = bytearray(buf_small.getvalue())
        cdh2 = raw_bad_csz.index(b"PK\x01\x02")
        struct.pack_into("<I", raw_bad_csz, cdh2 + 20, 99_999_999)
        with self.assertRaises(SourceSecurityError):
            validate_ooxml_zip_safety(bytes(raw_bad_csz))

    def test_percentage_numfmt_cells_skipped_in_grim_lint(self) -> None:
        """P0-A: Percentage-formatted cells (0.00%, built-in ID 9/10) set is_percentage_format=True and skip GRIM."""
        self.assertTrue(is_percentage_numfmt_code("0.00%"))
        self.assertTrue(is_percentage_numfmt_code("0%"))
        self.assertFalse(is_percentage_numfmt_code("0.00"))
        self.assertFalse(is_percentage_numfmt_code('"%"0.00'))
        self.assertFalse(is_percentage_numfmt_code(""))

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="PctTest" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
            )
            # s=0 General, s=1 custom "0.00%", s=2 built-in numFmtId=10 ("0.00%"), s=3 custom "0.00"
            zf.writestr(
                "xl/styles.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<numFmts count="2">'
                '<numFmt numFmtId="164" formatCode="0.00%"/>'
                '<numFmt numFmtId="165" formatCode="0.00"/>'
                "</numFmts>"
                '<cellXfs count="4">'
                '<xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="10"/><xf numFmtId="165"/>'
                "</cellXfs></styleSheet>",
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1">'
                '<c r="A1" t="inlineStr"><is><t>Group</t></is></c>'
                '<c r="B1" t="inlineStr"><is><t>Mean</t></is></c>'
                '<c r="C1" t="inlineStr"><is><t>N</t></is></c>'
                "</row>"
                '<row r="2">'
                '<c r="A2" t="inlineStr"><is><t>PctCustom</t></is></c>'
                '<c r="B2" s="1"><v>0.1234</v></c>'
                '<c r="C2"><v>5</v></c>'
                "</row>"
                '<row r="3">'
                '<c r="A3" t="inlineStr"><is><t>PctBuiltin</t></is></c>'
                '<c r="B3" s="2"><v>0.4321</v></c>'
                '<c r="C3"><v>5</v></c>'
                "</row>"
                '<row r="4">'
                '<c r="A4" t="inlineStr"><is><t>PlainMean</t></is></c>'
                '<c r="B4" s="3"><v>3</v></c>'
                '<c r="C4"><v>5</v></c>'
                "</row>"
                "</sheetData></worksheet>",
            )
        raw_xlsx = buf.getvalue()
        wb = parse_xlsx_bytes(raw_xlsx, filename="pct.xlsx")
        cells = wb["sheets"][0]["cells"]
        self.assertTrue(cells[(2, 2)]["is_percentage_format"])
        self.assertTrue(cells[(3, 2)]["is_percentage_format"])
        self.assertFalse(cells[(4, 2)]["is_percentage_format"])

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pct.xlsx"
            p.write_bytes(raw_xlsx)
            rep = lint_source_path(p)
            # Only PlainMean is evaluated by GRIM; both percentage rows are skipped cleanly!
            self.assertEqual(rep["summary"]["granularity_checked"], 1)
            self.assertEqual(rep["summary"]["granularity_mismatch"], 0)
            self.assertEqual(rep["granularity_checks"][0]["status"], GRIM_STATUS_CONSISTENT)

    def test_rfc3161_strict_der_and_openssl_verification_branches(self) -> None:
        """P0-B: HTTPS default, strict ASN.1 DER rejection of malformed/forged TSR, and OpenSSL verify paths."""
        self.assertTrue(DEFAULT_TSA_URL.startswith("https://"))
        digest_hex = "cd" * 32
        digest_bytes = bytes.fromhex(digest_hex)

        with self.assertRaises(ValueError):
            verify_rfc3161_response(b"\x30" * 20, "abcd")

        # Malformed DER cases all fail closed as TSA_INVALID_RESPONSE
        for bad_tsr in (
            b"",
            b"\x30\x00",
            b"\x30" + b"\x00" * 40,                        # fake 0x30 + zeros
            b"\x30\x80" + b"\x00" * 20,                    # indefinite length forbidden in DER
            b"\x30\x85\x00\x00\x00\x00\x01" + b"\x00" * 20,  # >4 length octets
            b"\x30\x20" + b"\x00" * 16,                    # truncated payload
            _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x00"))) + b"\x00",  # trailing byte / missing token
            _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x05, b"")) + _der_tlv(0x30, b"\x05\x00" * 8)),  # missing PKIStatus INT
            _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x00")) + _der_tlv(0x30, b"\x30\x05\x04\x01\x00\x00\x00" * 3)),
        ):
            r = verify_rfc3161_response(bad_tsr, digest_hex, verify_signature_with_openssl=False)
            self.assertEqual(r["status"], "TSA_INVALID_RESPONSE", f"Failed to reject malformed TSR: {bad_tsr!r}")
            self.assertFalse(r["verified"])
            self.assertFalse(r["imprint_matched"])

        # Direct _parse_der_tlv boundary errors
        with self.assertRaises(ValueError):
            _parse_der_tlv(b"", 0)
        with self.assertRaises(ValueError):
            _parse_der_tlv(b"\x30", 0)

        # Multi-byte DER length (>128 bytes) valid imprint without OpenSSL -> RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED
        alg_id = _der_tlv(0x30, _der_tlv(0x06, _OID_SHA256_BYTES) + _der_tlv(0x05, b""))
        msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_bytes))
        tst_large = _der_tlv(0x30, _der_tlv(0x02, b"\x01") + msg_imprint + _der_tlv(0x04, b"\x55" * 160))
        tsr_large = _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x01")) + _der_tlv(0x30, _der_tlv(0xA0, _der_tlv(0x04, tst_large))))
        r_large = verify_rfc3161_response(tsr_large, digest_hex, verify_signature_with_openssl=False)
        self.assertEqual(r_large["status"], "RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED")
        self.assertTrue(r_large["imprint_matched"])
        self.assertFalse(r_large["verified"])
        self.assertEqual(r_large["pki_status"], 1)

        # Exercise _verify_rfc3161_openssl branches cleanly via mocks
        tsq = build_rfc3161_tsq(digest_bytes)
        with tempfile.TemporaryDirectory() as td:
            fake_ca = Path(td) / "ca.pem"
            fake_ca.write_text("dummy", encoding="utf-8")

            with mock.patch("shutil.which", return_value=None):
                self.assertFalse(_verify_rfc3161_openssl(tsq, tsr_large, ca_file=str(fake_ca)))

            with mock.patch("shutil.which", return_value="/usr/bin/openssl"):
                self.assertFalse(_verify_rfc3161_openssl(tsq, tsr_large, ca_file=str(Path(td) / "missing.pem")))
                ok_proc = subprocess.CompletedProcess(["openssl"], 0, stdout="Verification: OK\n", stderr="")
                with mock.patch("subprocess.run", return_value=ok_proc):
                    self.assertTrue(_verify_rfc3161_openssl(tsq, tsr_large, ca_file=str(fake_ca)))
                bad_proc = subprocess.CompletedProcess(["openssl"], 1, stdout="", stderr="Verification: FAILED\n")
                with mock.patch("subprocess.run", return_value=bad_proc):
                    self.assertFalse(_verify_rfc3161_openssl(tsq, tsr_large, ca_file=str(fake_ca)))
                with mock.patch("subprocess.run", side_effect=OSError("exec_fail")):
                    self.assertFalse(_verify_rfc3161_openssl(tsq, tsr_large, ca_file=str(fake_ca)))

    def test_invalid_paths_and_empty_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_ext = root / "notes.txt"
            bad_ext.write_text("hello", encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                lint_source_path(root / "does_not_exist.xlsx")
            with self.assertRaises(ValueError):
                lint_source_path(bad_ext)
            with self.assertRaises(FileNotFoundError):
                create_t0_snapshot(root / "missing.xlsx")
            with self.assertRaises(ValueError):
                create_t0_snapshot(root)  # no .xlsx/.pdf in dir
            with self.assertRaises(ValueError):
                create_t0_snapshot_from_bytes([])


if __name__ == "__main__":
    unittest.main()
