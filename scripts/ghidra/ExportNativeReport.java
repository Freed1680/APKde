// Ghidra headless post-script. Exports a complete function inventory and bounded pseudocode.
// Usage: -postScript ExportNativeReport.java <output-directory>
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.address.Address;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.util.HashSet;
import java.util.Set;
import java.nio.charset.StandardCharsets;

public class ExportNativeReport extends ghidra.app.script.GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) {
            printerr("Missing output directory argument");
            return;
        }
        File outDir = new File(args[0]);
        if (!outDir.exists() && !outDir.mkdirs()) {
            throw new Exception("Cannot create output directory: " + outDir);
        }
        String programName = currentProgram.getName();
        File report = new File(outDir, "functions-and-pseudocode.c");
        File index = new File(outDir, "function-index.tsv");
        File xrefs = new File(outDir, "option-xrefs.tsv");
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        int total = 0;
        int decompiled = 0;
        int failed = 0;
        int noBody = 0;
        int deferred = 0;
        long written = report.exists() ? report.length() : 0;
        Set<String> completedEntries = new HashSet<>();
        if (index.isFile() && report.isFile()) {
            try (BufferedReader prior = new BufferedReader(new FileReader(index, StandardCharsets.UTF_8))) {
                String row;
                boolean header = true;
                while ((row = prior.readLine()) != null) {
                    if (header) { header = false; continue; }
                    String[] columns = row.split("\\t", -1);
                    if (columns.length >= 5 && "ok".equals(columns[4])) completedEntries.add(columns[0]);
                }
            }
        }
        boolean appendReport = report.exists() && report.length() > 0;
        // The previous 20 MiB ceiling stopped both engine exports while most functions
        // were still decompilable. Raise the per-payload ceiling while keeping a hard cap.
        final long maxBytes = 512L * 1024L * 1024L;
        final long budgetNanos = 110L * 60L * 1_000_000_000L;
        final long started = System.nanoTime();
        boolean byteLimitReached = false;
        try (BufferedWriter source = new BufferedWriter(new FileWriter(report, StandardCharsets.UTF_8, appendReport));
             BufferedWriter listing = new BufferedWriter(new FileWriter(index, StandardCharsets.UTF_8))) {
            if (!appendReport) {
                source.write("/* Ghidra static decompilation output for " + programName + "\n");
                source.write(" * Pseudocode is reconstructed output, not original C/C++ source.\n");
                source.write(" * Function inventory is complete unless Ghidra analysis itself was cancelled.\n\n");
            }
            listing.write("entry\tname\tqualified_name\tbody_addresses\tdecompile_status\n");
            FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
            while (it.hasNext() && !monitor.isCancelled()) {
                Function fn = it.next();
                total++;
                String name = fn.getName().replace("\t", " ").replace("\n", " ");
                String qualified = fn.getParentNamespace().getName(true).replace("\t", " ").replace("\n", " ");
                int bodyAddresses = (int) fn.getBody().getNumAddresses();
                String status;
                if (completedEntries.contains(fn.getEntryPoint().toString())) {
                    status = "ok";
                } else if (bodyAddresses <= 1) {
                    status = "no_instruction_body";
                    noBody++;
                } else if (byteLimitReached) {
                    status = "deferred_byte_budget";
                    deferred++;
                } else if (System.nanoTime() - started >= budgetNanos) {
                    status = "deferred_time_budget";
                    deferred++;
                } else {
                    DecompileResults result = decompiler.decompileFunction(fn, 10, monitor);
                    boolean ok = result != null && result.decompileCompleted() && result.getDecompiledFunction() != null;
                    if (ok) {
                        String code = result.getDecompiledFunction().getC();
                        String block = "\n/* " + fn.getEntryPoint() + " " + qualified + "::" + name + " */\n" + code + "\n";
                        long bytes = block.getBytes(StandardCharsets.UTF_8).length;
                        if (written + bytes > maxBytes) {
                            status = "deferred_byte_budget";
                            deferred++;
                            byteLimitReached = true;
                        } else {
                            source.write(block);
                            written += bytes;
                            decompiled++;
                            status = "ok";
                        }
                    } else {
                        failed++;
                        status = "failed";
                    }
                }
                listing.write(fn.getEntryPoint().toString() + "\t" + name + "\t" + qualified + "\t" + bodyAddresses + "\t" + status + "\n");
                if (total % 25 == 0) {
                    source.flush();
                    listing.flush();
                }
            }
            source.flush();
            listing.flush();
        } finally {
            decompiler.dispose();
        }
        // These fixed ROS option-descriptor addresses are specific to the e161.bin build.
        // Never apply them to unrelated shared libraries or other engine revisions.
        if ("e161.bin".equals(programName)) {
            String[] optionAddresses = {"047b0048", "047b0060", "0479c3c8", "03f763b0"};
            try (BufferedWriter refsOut = new BufferedWriter(new FileWriter(xrefs, StandardCharsets.UTF_8))) {
                refsOut.write("program\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
                for (String value : optionAddresses) {
                    Address target;
                    try { target = toAddr(value); }
                    catch (Exception ex) { continue; }
                    ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                    while (refs.hasNext() && !monitor.isCancelled()) {
                        Reference ref = refs.next();
                        Address from = ref.getFromAddress();
                        Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                        String ownerName = owner == null ? "<no_function>" : owner.getName();
                        refsOut.write(programName + "\t" + target + "\t" + from + "\t" +
                            ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                            ref.getReferenceType().getName() + "\n");
                    }
                }
            }
        }
        println("GHIDRA_EXPORT program=" + programName + " functions_seen=" + total +
            " decompiled=" + decompiled + " failed=" + failed + " no_instruction_body=" + noBody +
            " deferred=" + deferred + " pseudocode_bytes=" + written);
    }
}