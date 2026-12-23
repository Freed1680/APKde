// Retry only rows marked "failed" in the saved e173 function index.
// Usage: RetryFailedFunctions.java <failed.tsv> <outDir> <shardIndex> <shardCount> <timeoutSeconds>
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;

public class RetryFailedFunctions extends ghidra.app.script.GhidraScript {
    private static String clean(String value) {
        if (value == null) return "";
        return value.replace('\t', ' ').replace('\r', ' ').replace('\n', ' ').trim();
    }

    private DecompInterface openDecompiler() {
        DecompInterface d = new DecompInterface();
        d.openProgram(currentProgram);
        return d;
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 5) {
            throw new IllegalArgumentException(
                "usage: <failed.tsv> <outDir> <shardIndex> <shardCount> <timeoutSeconds>");
        }

        File input = new File(args[0]);
        File outDir = new File(args[1]);
        int shardIndex = Integer.parseInt(args[2]);
        int shardCount = Integer.parseInt(args[3]);
        int timeoutSeconds = Integer.parseInt(args[4]);
        if (shardCount < 1 || shardIndex < 0 || shardIndex >= shardCount || timeoutSeconds < 60) {
            throw new IllegalArgumentException("invalid retry shard or timeout");
        }
        if (!input.isFile()) throw new IllegalArgumentException("failed TSV not found: " + input);
        if (!outDir.exists() && !outDir.mkdirs()) {
            throw new IllegalStateException("cannot create output directory " + outDir);
        }

        String tag = "retry-shard-" + shardIndex;
        File codeFile = new File(outDir, tag + ".c");
        File indexFile = new File(outDir, tag + ".tsv");
        File doneFile = new File(outDir, tag + ".done");

        long ordinal = 0, selected = 0, attempted = 0, recovered = 0, stillFailed = 0, missing = 0;
        long chars = 0;
        DecompInterface decompiler = openDecompiler();

        try (BufferedReader in = new BufferedReader(
                    new FileReader(input, StandardCharsets.UTF_8));
             BufferedWriter code = new BufferedWriter(
                    new FileWriter(codeFile, StandardCharsets.UTF_8, false));
             BufferedWriter index = new BufferedWriter(
                    new FileWriter(indexFile, StandardCharsets.UTF_8, false))) {

            index.write("entry\tnamespace\tname\toriginal_body_addresses\toriginal_prototype\tretry_status\tretry_prototype\terror_message\n");
            String line;
            boolean header = true;
            while ((line = in.readLine()) != null && !monitor.isCancelled()) {
                if (header) { header = false; continue; }
                String[] cols = line.split("\\t", -1);
                if (cols.length < 6 || !"failed".equals(cols[4])) continue;

                long currentOrdinal = ordinal++;
                if ((currentOrdinal % shardCount) != shardIndex) continue;
                selected++;

                String entry = cols[0].trim();
                String namespace = cols[1];
                String name = cols[2];
                String bodyAddresses = cols[3];
                String originalPrototype = cols[5];
                String status = "missing_function";
                String retryPrototype = "";
                String error = "";

                try {
                    Function fn = currentProgram.getFunctionManager().getFunctionAt(toAddr(entry));
                    if (fn != null) {
                        attempted++;
                        status = "retry_exception";
                        retryPrototype = clean(fn.getPrototypeString(true, true));
                        DecompileResults result = decompiler.decompileFunction(fn, timeoutSeconds, monitor);
                        boolean ok = result != null && result.decompileCompleted() &&
                            result.getDecompiledFunction() != null;
                        if (ok) {
                            String sig = clean(result.getDecompiledFunction().getSignature());
                            if (!sig.isEmpty()) retryPrototype = sig;
                            String c = result.getDecompiledFunction().getC();
                            if (c == null) c = "";
                            code.write("//@@FUNC\t" + entry + "\t" + namespace + "\t" + name + "\n");
                            code.write(c);
                            code.write("\n");
                            chars += c.length() + entry.length() + namespace.length() + name.length() + 8;
                            status = "recovered";
                            recovered++;
                        } else {
                            status = "failed_again";
                            stillFailed++;
                            error = result == null ? "null_decompile_result" : result.getErrorMessage();
                            if (result == null) {
                                try { decompiler.dispose(); } catch (Exception ignored) {}
                                decompiler = openDecompiler();
                            }
                        }
                    } else {
                        missing++;
                        error = "function_entry_not_found_in_program";
                    }
                } catch (Exception ex) {
                    if ("missing_function".equals(status)) missing++;
                    else stillFailed++;
                    status = "retry_exception";
                    error = ex.getClass().getSimpleName() + ": " + ex.getMessage();
                }

                index.write(entry + "\t" + namespace + "\t" + name + "\t" +
                    bodyAddresses + "\t" + originalPrototype + "\t" + status + "\t" +
                    retryPrototype + "\t" + clean(error) + "\n");

                if (selected % 5 == 0) {
                    code.flush();
                    index.flush();
                    monitor.setMessage(tag + ": retried " + selected + " entries");
                }
            }
            code.flush();
            index.flush();
        } finally {
            try { decompiler.dispose(); } catch (Exception ignored) {}
        }

        if (selected == 0 && ordinal > 0) {
            // Empty matrix partition is valid only if another shard owns all rows.
        }
        String summary = "shard=" + shardIndex + "/" + shardCount +
            " payload=" + currentProgram.getName() +
            " selected=" + selected +
            " attempted=" + attempted +
            " recovered=" + recovered +
            " still_failed=" + stillFailed +
            " missing=" + missing +
            " timeout_seconds=" + timeoutSeconds +
            " pseudocode_chars=" + chars;
        try (BufferedWriter done = new BufferedWriter(
                new FileWriter(doneFile, StandardCharsets.UTF_8, false))) {
            done.write(summary + "\n");
        }
        println("RETRY_FAILED_FUNCTIONS " + summary);
    }
}
