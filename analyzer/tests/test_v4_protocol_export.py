import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class V4ProtocolGapExportTests(unittest.TestCase):
    def test_targeted_export_script_contains_v2_gap_markers(self):
        source = (ROOT / "scripts/ghidra/ExportV4ProtocolGapXrefs.java").read_text(encoding="utf-8")
        for marker in (
            "GameTransactionBaseHttpTask",
            "GameTransactions.asmx",
            "GamePlayServices",
            "RSACCESS token=",
            "GSTOKEN token=",
            "TransactionNonce",
            "catalogVersion",
            "catalogCrc",
            "ResponseCode",
            "timeIntervalSec",
            "RsonWriter",
            "GetCatalog",
            "Conductor.asmx/Route",
            "auth.asmx/CreateTicketSc3",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertIn("getReferencesTo(address)", source)
        self.assertIn("decompileFunction(function, 60, monitor)", source)
        self.assertIn("string-xrefs.tsv", source)
        self.assertIn("referencing-functions.c", source)

    def test_workflow_targets_v4_full_libgtav_without_v2_payload_assumptions(self):
        workflow = (ROOT / ".github/workflows/export-launcher-v4-protocol-gap-xrefs.yml").read_text(encoding="utf-8")
        self.assertIn("launcher.V4/lib/arm64-v8a/libgtav.so", workflow)
        self.assertIn("ExportV4ProtocolGapXrefs.java", workflow)
        self.assertIn("LauncherV4ProtocolGapXrefs", workflow)
        self.assertIn("50786630732", workflow)
        self.assertNotIn("e161.bin", workflow)
        self.assertNotIn("e173.bin", workflow)

    def test_ssl_context_comparison_traces_http_bridge_into_v2(self):
        source = (ROOT / "scripts/compare_v2_v4_ssl_context.py").read_text(encoding="utf-8")
        for marker in (
            "GameTransactionBaseHttpTask9Configure",
            "fiCloudHandle3Get",
            "fiCloudHandle4Post",
            "rlHttpTask9Configure",
            "netHttpRequest4Init",
            "netHttpRequest7Connect",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertIn("HTTP_BRIDGE_MARKERS", source)
        self.assertIn("extra_function_specs=extra_specs", source)
        self.assertIn("http_ssl_bridge_function_comparisons", source)
        self.assertIn("http-ssl-bridge-comparisons.json", source)

    def test_ssl_context_comparison_includes_tls_flag_and_certificate_consumers(self):
        source = (ROOT / "scripts/compare_v2_v4_ssl_context.py").read_text(encoding="utf-8")
        for marker in (
            "ProcessBuffer",
            "InitSSL_Ctx",
            "InitSSL",
            "DoVerifyCallback",
            "ProcessPeerCerts",
            "wolfSSL_check_domain_name",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertIn("TLS_CORE_MARKERS", source)
        self.assertIn("context_field_function_comparisons", source)

    def test_ssl_comparison_exports_v2_v4_tls_core_function_hashes(self):
        source = (ROOT / "scripts/compare_v2_v4_ssl_context.py").read_text(encoding="utf-8")
        self.assertIn("(*HTTP_BRIDGE_MARKERS, *TLS_CORE_MARKERS, *TLS_CALLER_MARKERS)", source)
        self.assertIn("tls_core_function_comparisons", source)
        self.assertIn("tls-core-function-comparisons.json", source)
        self.assertIn("tls_caller_function_comparisons", source)
        self.assertIn("tls-caller-function-comparisons.json", source)

    def test_ssl_comparison_scans_direct_wolfssl_call_sites(self):
        source = (ROOT / "scripts/compare_v2_v4_ssl_context.py").read_text(encoding="utf-8")
        for marker in (
            "select_tls_api_xref_targets",
            "scan_direct_bl_xrefs",
            "struct.iter_unpack",
            "0xFC000000",
            "0x94000000",
            "tls_direct_call_xrefs",
            "tls-direct-call-xrefs.json",
            "direct_bl_site_count",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertIn("v2_tls_direct_xrefs", source)
        self.assertIn("v4_tls_direct_xrefs", source)
        self.assertIn("TLS_CALLER_MARKERS", source)
        self.assertIn("GetCreateEndpoint", source)
        self.assertIn("DoHandShakeMsgType", source)


if __name__ == "__main__":
    unittest.main()
