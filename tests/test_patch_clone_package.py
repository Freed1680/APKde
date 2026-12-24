import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/patch_clone_package.py"
spec = importlib.util.spec_from_file_location("patch_clone_package", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PackagePatchTests(unittest.TestCase):
    def make_project(self, base: Path, root_rel: Path, exit_name: str):
        root = base / root_rel
        (root / "smali/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes5/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes2/com/openiv/gtavloader").mkdir(parents=True)
        (root / "smali_classes4").mkdir(parents=True)
        (root / "lib/arm64-v8a").mkdir(parents=True)
        (root / "assets").mkdir()
        (root / "AndroidManifest.xml").write_text(
            '<manifest package="com.thegwchr.fuzzy"/>', encoding="utf-8"
        )
        (root / "apktool.yml").write_text(
            "resourcesInfo:\n  packageId: 127\n  packageName: com.thegwchr.fuzzy.bootstrap\n",
            encoding="utf-8",
        )
        (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").write_bytes(
            b'    const-string v1, "drawable"\n\n'
            b'    invoke-virtual {p0}, Landroid/content/Context;->getPackageName()Ljava/lang/String;\n\n'
            b'    move-result-object v2\n\n'
            b'    const-string v3, "preload_check"'
        )
        (root / "smali_classes5/com/thegwchr/fuzzy" / exit_name).write_bytes(
            f'    const-string v2, "{mod.OLD}:game"\n'.encode()
        )
        paths = "\n".join(
            f'"/sdcard/Android/data/{mod.OLD}/files/x{i}"' for i in range(4)
        )
        (root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").write_text(
            paths, encoding="utf-8"
        )
        config = (
            "SERVER_NAME=Example Server\n"
            "SERVER_HOST=server.example.invalid\n"
            "WEB_URL=https://server.example.invalid/\n"
            "SELF_SIGNED_CERT=1\n"
        ).encode()
        (root / "assets/gwsc.properties").write_bytes(config)

        # Preserve intentional Java namespace references and existing signature code.
        (root / "smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali").write_text(
            f'    const-string v0, "{mod.OLD}"\n', encoding="utf-8"
        )
        signature = root / "smali_classes5/com/thegwchr/fuzzy/CleanSignature.smali"
        signature.write_text(
            ".class Lcom/thegwchr/fuzzy/CleanSignature;\n", encoding="utf-8"
        )

        for rel, count in mod.NATIVE_COUNTS.items():
            (root / rel).write_bytes(b"\x7fELF" + mod.OLD.encode() * count)
        return root, config, signature

    def assert_package_result(self, root: Path, config: bytes, signature: Path,
                              exit_name: str, report: dict):
        self.assertEqual(
            (root / "AndroidManifest.xml").read_text().count(f'package="{mod.NEW}"'),
            1,
        )
        self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config)
        self.assertEqual(report["custom_server_config"]["sha256"], mod.sha256(config))
        self.assertTrue(report["custom_server_config"]["preserved"])
        self.assertEqual(report["application_id"], mod.NEW)
        self.assertEqual(report["external_storage_paths_patched"], 4)
        self.assertEqual(
            report["game_exit_class"],
            f"smali_classes5/com/thegwchr/fuzzy/{exit_name}",
        )
        self.assertIn(
            mod.RESOURCE_NAMESPACE,
            (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_text(),
        )
        exit_text = (root / "smali_classes5/com/thegwchr/fuzzy" / exit_name).read_text()
        self.assertIn(f'"{mod.NEW}:game"', exit_text)
        self.assertNotIn(f'"{mod.OLD}:game"', exit_text)

        service_text = (
            root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali"
        ).read_text()
        self.assertNotIn(f"/Android/data/{mod.OLD}/", service_text)
        self.assertEqual(service_text.count(f"/Android/data/{mod.NEW}/"), 4)

        # Do not rewrite JNI/class namespace or signature-related files.
        self.assertIn(
            f'const-string v0, "{mod.OLD}"',
            (root / "smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali").read_text(),
        )
        self.assertEqual(
            signature.read_text(encoding="utf-8"),
            ".class Lcom/thegwchr/fuzzy/CleanSignature;\n",
        )
        self.assertEqual(report["signature_files_checked_unchanged"], 1)
        self.assertFalse(report["clean_signature_copied_or_invoked"])

        # All four native libraries retain their original size and have no old path string.
        for rel, count in mod.NATIVE_COUNTS.items():
            data = (root / rel).read_bytes()
            self.assertNotIn(mod.OLD.encode(), data)
            self.assertEqual(len(data), 4 + len(mod.NEW) * count)
            self.assertEqual(report["native_library_paths"][rel]["replaced"], count)

    def test_patch_legacy_launcher_keeps_namespace_and_custom_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, config, signature = self.make_project(
                base, root_rel, "NSExitGameClick.smali"
            )
            report = mod.patch(base, root_rel)
            self.assert_package_result(root, config, signature, "NSExitGameClick.smali", report)

    def test_patch_v2_launcher_keeps_namespace_and_custom_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcherV2")
            root, config, signature = self.make_project(
                base, root_rel, "CleanExitGameClick.smali"
            )
            report = mod.patch(base, root_rel)
            self.assert_package_result(
                root, config, signature, "CleanExitGameClick.smali", report
            )

    def test_preflight_fails_without_partial_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, config, signature = self.make_project(
                base, root_rel, "NSExitGameClick.smali"
            )
            manifest_before = (root / "AndroidManifest.xml").read_bytes()
            update_before = (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_bytes()
            exit_before = (
                root / "smali_classes5/com/thegwchr/fuzzy/NSExitGameClick.smali"
            ).read_bytes()
            config_before = (root / "assets/gwsc.properties").read_bytes()
            signature_before = signature.read_bytes()
            (root / "lib/arm64-v8a/libshv.so").write_bytes(
                b"\x7fELF" + mod.OLD.encode()
            )
            with self.assertRaises(ValueError):
                mod.patch(base, root_rel)
            self.assertEqual((root / "AndroidManifest.xml").read_bytes(), manifest_before)
            self.assertEqual(
                (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_bytes(),
                update_before,
            )
            self.assertEqual(
                (root / "smali_classes5/com/thegwchr/fuzzy/NSExitGameClick.smali").read_bytes(),
                exit_before,
            )
            self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config_before)
            self.assertEqual(signature.read_bytes(), signature_before)

    def test_preflight_requires_exactly_one_exit_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, _, _ = self.make_project(base, root_rel, "NSExitGameClick.smali")
            (root / "smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali").write_text(
                f'    const-string v2, "{mod.OLD}:game"\n', encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                mod.patch(base, root_rel)


class GhidraExportWorkflowTests(unittest.TestCase):
    def test_analyze_single_ghidra_cache_is_scoped_to_exact_apk_sha(self):
        repo = Path(__file__).resolve().parents[1]
        workflow = (repo / ".github/workflows/analyze-single.yml").read_text(
            encoding="utf-8"
        )
        source_step = workflow.split("      - name: Get source APK", 1)[1].split(
            "      - name: Prepare APK or split bundle", 1
        )[0]
        self.assertIn("id: source_apk", source_step)
        self.assertIn('echo "sha256=$source_sha" >> "$GITHUB_OUTPUT"', source_step)

        cache_step = workflow.split("      - name: Restore incremental Ghidra project", 1)[1].split(
            "      - name: Ghidra headless analysis", 1
        )[0]
        expected_key = "ghidra-engine-${{ steps.source_apk.outputs.sha256 }}-v12.2-"
        self.assertIn("key: " + expected_key + "${{ github.run_id }}", cache_step)
        self.assertIn(expected_key, cache_step)
        self.assertNotIn("15812b0cc50b9d89e69caa744f9d881fdea812d1d66c08ef1f35fe9eae19bb80", cache_step)
    def test_service_index_caller_export_restores_main_function_writer(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(
            encoding="utf-8"
        )
        start = source.index("File serviceIndexCallersOutput")
        restore = source.index("functionWriter = funcs;", start)
        caller_block = source[start : restore + len("functionWriter = funcs;")]
        self.assertIn("functionWriter = callerFunctions;", caller_block)
        self.assertIn("functionWriter = funcs;", caller_block)
        self.assertGreater(
            caller_block.index("functionWriter = funcs;"),
            caller_block.rfind("            }\n"),
        )

    def test_ghidra_workflow_reports_helper_export_logs_on_failure(self):
        repo = Path(__file__).resolve().parents[1]
        workflow = (repo / ".github/workflows/export-ros-option-xrefs.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("if ! timeout 5m", workflow)
        self.assertIn("tail -n 160 \"$log\"", workflow)
        required_lines = [
            line for line in workflow.splitlines()
            if '"$out/ros-service-index-vtable-context.tsv"' in line
        ]
        self.assertEqual(len(required_lines), 1)
        self.assertTrue(required_lines[0].endswith("\\"))
        self.assertFalse(required_lines[0].endswith("\\\\"))
        for output in (
            "ros-http-method-table.tsv",
            "ros-service-index-callers.tsv",
            "ros-service-index-vtable-context.tsv",
            "ros-service-task-vtable-xrefs.tsv",
            "ros-transaction-task-owner-functions.c",
            "ros-transaction-specific-functions.c",
            "ros-access-info-vtable-functions.c",
        ):
            self.assertIn(output, workflow)

    def test_service_index_vtable_context_export_scans_data_references(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(
            encoding="utf-8"
        )
        self.assertIn('new File(parent, "ros-service-index-vtable-context.tsv")', source)
        self.assertIn("ref.getReferenceType().isData()", source)
        self.assertIn("for (long delta = -0x80; delta <= 0x180; delta += 8)", source)
        self.assertIn('"02d74cec", "02d72028"', source)


    def test_service_task_vtable_owner_export_traces_code_xrefs(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(
            encoding="utf-8"
        )
        self.assertIn('new File(parent, "ros-service-task-vtable-xrefs.tsv")', source)
        self.assertIn("getReferencesTo(target)", source)
        self.assertIn('"SERVICE_TASK_VTABLE_OWNER"', source)
        self.assertIn('"TRANSACTION_TASK_VTABLE_OWNER"', source)
        self.assertIn('new File(parent, "ros-transaction-task-owner-functions.c")', source)
        self.assertIn('decompile(owner, "TRANSACTION_TASK_VTABLE_OWNER",', source)
        self.assertIn('taskName.endsWith("GameTransactionHttpTask")', source)
        self.assertIn('owner.getCalledFunctions(monitor)', source)
        self.assertIn('callee.getName().contains("Configure")', source)
        self.assertIn('"TRANSACTION_TASK_CONFIGURE_CALLEE"', source)
        self.assertIn('vtable_address_point', source)
        self.assertIn('{"HeartBeatGameTransactionHttpTask", "03276fe0", "03276ff0"}', source)
        self.assertIn('{"GetBalanceGameTransactionHttpTask", "03299750", "03299760"}', source)
        self.assertIn('{"manager_access_info_task", "0329cfc8", "0329cfc8"}', source)
        self.assertIn('{"per_service_refresh_task", "032c1f88", "032c1f88"}', source)
        self.assertIn('taskName.equals("per_service_refresh_task")', source)
        self.assertIn('calleeName.contains("rlHttpTask")', source)
        self.assertIn('"SERVICE_TASK_DIRECT_CALLEE"', source)
        self.assertIn('nested.getName().equals("FUN_02d1c704")', source)
        self.assertIn('nested.getName().equals("FUN_02cfb51c")', source)
        self.assertIn('nested.getName().equals("FUN_02d1c338")', source)
        self.assertIn('"SERVICE_TASK_BUILDER_CONSTRUCTOR"', source)


    def test_rlinit_callers_and_rsonwriter_helpers_are_exported(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(encoding="utf-8")
        workflow = (repo / ".github/workflows/export-ros-option-xrefs.yml").read_text(encoding="utf-8")
        for address in ('"02d43ac4"', '"02d648e0"', '"028ab134"', '"028ab7c4"', '"028abc4c"', '"028c9270"', '"028c9900"', '"028c9d88"'):
            self.assertIn(address, source)
        self.assertIn("getReferenceType().isCall()", source)
        self.assertIn('new File(parent, "ros-rlinit-callers.tsv")', source)
        self.assertIn('new File(parent, "ros-rsonwriter-helper-functions.c")', source)
        for output in ("ros-rlinit-callers.tsv", "ros-rlinit-callers.c", "ros-rsonwriter-helper-functions.c"):
            self.assertIn(output, workflow)
    def test_http_header_helpers_are_exported_for_both_engines(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(encoding="utf-8")
        workflow = (repo / ".github/workflows/export-ros-option-xrefs.yml").read_text(encoding="utf-8")
        for address in ('"02cfc5ec"', '"02cfc6b8"', '"02cfca04"', '"02d1d408"', '"02d1d4d4"', '"02d1d820"'):
            self.assertIn(address, source)
        self.assertIn('new File(parent, "ros-http-header-helper-functions.c")', source)
        self.assertIn("ros-http-header-helper-functions.c", workflow)
        self.assertIn("HTTP_HEADER_HELPER_", source)


    def test_http_base_secondary_vtable_is_exported(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(
            encoding="utf-8"
        )
        workflow = (repo / ".github/workflows/export-ros-option-xrefs.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('"0329d0b0" : "032bf208"', source)
        self.assertIn('new File(parent, "ros-http-task-base-vtable.tsv")', source)
        self.assertIn('new File(parent, "ros-http-task-base-vtable-functions.c")', source)
        self.assertIn("for (int slot = -2; slot < 40; slot++)", source)
        self.assertIn('"HTTP_BASE_VTABLE_SLOT_" + slot', source)
        self.assertIn("ros-http-task-base-vtable.tsv", workflow)
        self.assertIn("ros-http-task-base-vtable-functions.c", workflow)
        for address in (
            '"027b3bac"', '"027b3c38"', '"027d1cc4"', '"027d1d50"',
            '"02cfc1f0"', '"02cfb8e8"', '"02cfe304"',
            '"02cff1c4"', '"02cffac4"', '"02cfedec"', '"02cff88c"',
            '"02d01c4c"', '"02d02b08"', '"02d0033c"', '"02d00540"', '"02d00054"',
            '"02d1d00c"', '"02d1c704"', '"02d1f120"',
            '"02d1ffe0"', '"02d208e0"', '"02d1fc08"', '"02d206a8"',
            '"02d22a68"', '"02d23924"', '"02d21158"', '"02d2135c"', '"02d20e70"',
            '"02d0239c"', '"02d231b8"', '"02cfbc9c"', '"02d1cab8"',
            '"02d21650"', '"02d4246c"',
            '"02d214f0"', '"02d4230c"',
            '"02d22084"', '"02d42ea0"',
            '"02d02518"', '"02d23334"', '"02d01a10"', '"02d2282c"',
            '"00b8a150"', '"00b9037c"',
            '"02e8ba98"', '"02eadb50"', '"02e8bdc8"', '"02eade80"',
            '"02e80194"', '"02ea224c"', '"02e82d58"', '"02ea4e10"',
            '"02e7bbd0"', '"02e9dc88"', '"02e7d008"', '"02e9f0c0"',
            '"02e7f000"', '"02ea10b8"', '"02e7f44c"', '"02ea1504"',
            '"02d22228"', '"02d222a8"', '"02d2215c"',
            '"02d43044"', '"02d430c4"', '"02d42f78"',
            '"02d06ab4"', '"02d06af0"', '"02d06bbc"',
            '"02d278d0"', '"02d2790c"', '"02d279d8"',
            '"007e9dec"', '"007f000c"', '"007f9274"', '"007ff494"',
        ):
            self.assertIn(address, source)
        self.assertIn("HTTP_TASK_START", source)
        self.assertIn("HTTP_TASK_UPDATE", source)
        self.assertIn("RSON_STRING_FORMAT_WRAPPER", source)
        self.assertIn("RL_INIT_CALLER_DECOMPILE_SKIPPED", source)
        self.assertIn("RL_INIT_INSTRUCTION_WINDOW", source)
        self.assertIn("exportFunctionInstructionRange", source)
        self.assertIn("RL_INIT_CALLER_FULL_INSTRUCTION_RANGE", source)
        self.assertIn("ros-rlinit-caller-full-instruction-ranges.tsv", source)
        self.assertIn('getInstructions(start, true)', source)
        self.assertIn("HTTP_TCP_WORKER_CALLBACK_ENTRY", source)
        self.assertIn("HTTP_SECURE_TRANSPORT_WRITE", source)
        self.assertIn("HTTP_SECURE_TRANSPORT_READ", source)
        self.assertIn("HTTP_TLS_WRITE_FEED", source)
        self.assertIn("HTTP_TLS_WRITE_FLUSH", source)
        self.assertIn("HTTP_TLS_READ_DECODE", source)
        self.assertIn("HTTP_TLS_CONNECTION_OBJECT_INIT", source)
        self.assertIn("HTTP_TLS_CONNECTION_OBJECT_CLEANUP", source)
        self.assertIn("HTTP_TLS_CONTEXT_FACTORY", source)
        self.assertIn("HTTP_TLS_CONTEXT_PROFILE_DATA_LOAD", source)
        self.assertIn("HTTP_TLS_CALLBACK_DEFAULT", source)
        self.assertIn("HTTP_TLS_CALLBACK_ALTERNATE", source)
        self.assertIn("HTTP_TLS_CALLBACK_SLOT", source)
        self.assertIn("HTTP_CHUNK_END_PREFIX", source)
        self.assertIn("exportCStringBytes", source)
        self.assertIn("HTTP_BODY_SEGMENT_DISPATCH", source)
        self.assertIn("HTTP_BODY_CHUNK_FINALIZE", source)
        self.assertIn('new File(parent, "ros-http-chunk-dispatch-instructions.tsv")', source)
        self.assertIn('exportFunctionInstructionRange("02d02518", "02d02660", "HTTP_CHUNK_DISPATCH_E161"', source)
        self.assertIn('exportFunctionInstructionRange("02d23334", "02d2347c", "HTTP_CHUNK_DISPATCH_E173"', source)
        self.assertIn('new File(parent, "ros-rson-string-instructions.tsv")', source)
        self.assertIn('exportFunctionInstructionRange("028aba08", "028abc38", "RSON_STRING_HELPER_E161"', source)
        self.assertIn('exportFunctionInstructionRange("007f9274", "007f92c0", "RSON_STRING_FORMAT_WRAPPER_E161"', source)
        self.assertIn('exportFunctionInstructionRange("028c9b44", "028c9d6c", "RSON_STRING_HELPER_E173"', source)
        self.assertIn('exportFunctionInstructionRange("007ff494", "007ff540", "RSON_STRING_FORMAT_WRAPPER_E173"', source)
        self.assertIn("ros-http-chunk-dispatch-instructions.tsv", workflow)
        self.assertIn("ros-rson-string-instructions.tsv", workflow)
        self.assertIn('targetFunction.getName().startsWith("_INIT_")', source)
        self.assertIn("FOCUSED_TARGET_REFERENCE_ONLY", source)
        self.assertIn("RsonWriter_WriteNamedValueString", source)
        self.assertIn('{"0292868c", "GETCATALOG_ASYNC_CATALOG_QUEUE_SUBMIT"}', source)
        self.assertIn('{"029467c8", "GETCATALOG_ASYNC_CATALOG_QUEUE_SUBMIT"}', source)
        self.assertIn('{"0291c00c", "RSON_VFORMATF_N_CORE"}', source)
        self.assertIn('{"0293a148", "RSON_VFORMATF_N_CORE"}', source)
        self.assertIn("HTTP_RESPONSE_ERROR_CODE_MAPPER", source)
        self.assertIn("GetTransactionEventErrorCode", source)
        self.assertIn("HTTP_RESPONSE_ERROR_CODE_MAPPER_NOT_FOUND", source)
        self.assertIn("RsonWriter_ContainerStart", source)
        self.assertIn('new File(parent, "ros-http-pending-op-xrefs.tsv")', source)
        self.assertIn('new File(parent, "ros-http-pending-op-xref-functions.c")', source)
        self.assertIn('getAllSymbols(true)', source)
        self.assertIn("sm_PendingOpList", source)
        self.assertIn("s_CsPendingOpsList", source)
        self.assertIn('"0478f970"', source)
        self.assertIn('"047c4d70"', source)
        self.assertIn('"0338c068"', source)
        self.assertIn('"033ae9a8"', source)
        self.assertIn('"0465f7c0"', source)
        self.assertIn('"04694bc0"', source)
        self.assertIn("HTTP_WORKER_THREAD_HANDLE_GLOBAL", source)
        self.assertIn("HTTP_ASYNC_SUBSYSTEM_INITIALIZED_FLAG", source)
        self.assertIn("ros-rlinit-caller-full-instruction-ranges.tsv", workflow)
        self.assertIn("ros-http-pending-op-xrefs.tsv", workflow)
        self.assertIn("ros-http-pending-op-xref-functions.c", workflow)
        self.assertIn("ros-getcatalog-queue-xrefs.tsv", source)
        self.assertIn("ros-getcatalog-queue-xref-functions.c", source)
        self.assertIn("GETCATALOG_QUEUE_XREF_", source)
        self.assertIn("GETCATALOG_UPDATE_COMPLETION_HELPER", source)
        self.assertIn("RL_TITLE_ID_INPUT_STRUCT_BUILDER", source)
        self.assertIn("Static initializers can install the queue worker callback", source)
        for address in (
            '"03eec238"', '"03eeb190"', '"03eeb198"', '"03eeb1b8"', '"03eeb1c0"',
            '"03f17930"', '"03f16860"', '"03f16868"', '"03f16888"', '"03f16890"',
            '"027a0bf8"', '"027bebb4"', '"02d8cc70"', '"02dada8c"',
        ):
            self.assertIn(address, source)
        self.assertIn("ros-getcatalog-queue-xrefs.tsv", workflow)
        self.assertIn("ros-getcatalog-queue-xref-functions.c", workflow)
        self.assertIn("ros-getcatalog-queue-init-instructions.tsv", source)
        self.assertIn("ros-getcatalog-queue-init-instructions.tsv", workflow)
        self.assertIn("GETCATALOG_QUEUE_STATIC_INIT", source)
        self.assertIn('exportInstructionWindow("027ca6c4", "GETCATALOG_QUEUE_STATIC_INIT", catalogInitInstructions)', source)
        self.assertIn('exportInstructionWindow("027e8804", "GETCATALOG_QUEUE_STATIC_INIT", catalogInitInstructions)', source)
        for payload in ("e161", "e173"):
            self.assertIn(
                f"analysis/ghidra/launcherV2/assets/engine/{payload}.bin/ros-getcatalog-queue-init-instructions.tsv",
                workflow,
            )
        self.assertIn('programName.contains("e161") ? "03275dd0" : "03297f28"', source)
        self.assertIn("ros-getcatalog-work-item-vtable.tsv", source)
        self.assertIn("ros-getcatalog-work-item-vtable-functions.c", source)
        self.assertIn(r'tableWriter.write("program\tvtable_address_point', source)
        self.assertIn("for (int slot = -2; slot < 17; slot++)", source)
        for payload in ("e161", "e173"):
            self.assertIn(
                f"analysis/ghidra/launcherV2/assets/engine/{payload}.bin/ros-getcatalog-work-item-vtable.tsv",
                workflow,
            )
            self.assertIn(
                f"analysis/ghidra/launcherV2/assets/engine/{payload}.bin/ros-getcatalog-work-item-vtable-functions.c",
                workflow,
            )
        required_lines = workflow.splitlines()
        init_line = next(
            line for line in required_lines
            if "ros-getcatalog-queue-init-instructions.tsv" in line
            and line.strip().startswith('"$out/')
        )
        self.assertTrue(init_line.endswith("\\"))
        self.assertFalse(init_line.endswith("\\\\"))
        vtable_line = next(
            line for line in required_lines
            if "ros-getcatalog-work-item-vtable.tsv" in line
            and line.strip().startswith('"$out/')
        )
        self.assertTrue(vtable_line.endswith("\\"))
        self.assertFalse(vtable_line.endswith("\\\\"))
    def test_transaction_specific_export_targets_endpoint_and_serializer_bodies(self):
        repo = Path(__file__).resolve().parents[1]
        source = (repo / "scripts/ghidra/ExportRosHostResultXrefs.java").read_text(
            encoding="utf-8"
        )
        workflow = (repo / ".github/workflows/export-ros-option-xrefs.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('new File(parent, "ros-transaction-specific-functions.c")', source)
        for address in (
            '"027d4a04"', '"027d4ef4"', '"027d5044"', '"027d50ec"',
            '"027b68ec"', '"027b6ddc"', '"027b6f2c"', '"027b6fd4"',
        ):
            self.assertIn(address, source)
        for address in ('"0081dae0"', '"00823d00"', '"027b30b0"', '"027d11c8"'):
            self.assertIn(address, source)
        self.assertIn("TRANSACTION_SERIALIZER_LITERAL", source)
        self.assertIn('"00167c06"', source)
        self.assertIn('"00167e39"', source)
        self.assertIn('"GameTransactionItems::Serialize"', source)
        self.assertIn('"SessionStartTransaction::Serialize"', source)
        self.assertIn('"TRANSACTION_SERIALIZER"', source)
        self.assertIn("SymbolIterator", source)
        self.assertIn("TRANSACTION_SERIALIZER_SYMBOL", source)
        self.assertIn('ApplyServiceTokenHeader', source)
        self.assertIn('vtable byte offset +0x110', source)
        self.assertIn('ApplyServiceTokenHeader at +0xe8', source)
        for address in (
            '"03277100"', '"03277458"', '"032775b8"', '"03277718"',
            '"03299258"', '"032995b0"', '"03299710"', '"03299870"',
        ):
            self.assertIn(address, source)
        self.assertIn('"TRANSACTION_TOKEN_PREDICATE_"', source)
        self.assertIn("ros-transaction-specific-functions.c", workflow)


if __name__ == "__main__":
    unittest.main()
