// Ghidra headless post-script. Exports static function inventory and bounded decompiler output.
// Usage: -postScript ExportNativeReport.java <output-directory>
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.util.task.TaskMonitor;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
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
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        int total = 0;
        int decompiled = 0;
        int failed = 0;
        long written = 0;
        final long maxBytes = 20L * 1024L * 1024L;
        final int maxFunctions = 5000;
        try (BufferedWriter source = new BufferedWriter(new FileWriter(report, StandardCharsets.UTF_8));
             BufferedWriter listing = new BufferedWriter(new FileWriter(index, StandardCharsets.UTF_8))) {
            source.write("/* Ghidra static decompilation output for " + programName + "\n");
            source.write(" * Pseudocode is reconstructed output, not original C/C++ source. */\n\n");
            listing.write("entry\tname\tqualified_name\tbody_addresses\tdecompile_status\n");
            FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
            while (it.hasNext() && total < maxFunctions && written < maxBytes && !monitor.isCancelled()) {
                Function fn = it.next();
                total++;
                String name = fn.getName().replace("\t", " ").replace("\n", " ");
                String qualified = fn.getParentNamespace().getName(true).replace("\t", " ").replace("\n", " ");
                int bodyAddresses = (int) fn.getBody().getNumAddresses();
                DecompileResults result = decompiler.decompileFunction(fn, 45, monitor);
                boolean ok = result != null && result.decompileCompleted() && result.getDecompiledFunction() != null;
                listing.write(fn.getEntryPoint().toString() + "\t" + name + "\t" + qualified + "\t" + bodyAddresses + "\t" + (ok ? "ok" : "failed") + "\n");
                if (ok) {
                    String code = result.getDecompiledFunction().getC();
                    String block = "\n/* " + fn.getEntryPoint() + " " + qualified + "::" + name + " */\n" + code + "\n";
                    long bytes = block.getBytes(StandardCharsets.UTF_8).length;
                    if (written + bytes > maxBytes) break;
                    source.write(block);
                    written += bytes;
                    decompiled++;
                } else {
                    failed++;
                }
            }
        } finally {
            decompiler.dispose();
        }
        println("GHIDRA_EXPORT program=" + programName + " functions_seen=" + total +
            " decompiled=" + decompiled + " failed=" + failed + " pseudocode_bytes=" + written);
    }
}
