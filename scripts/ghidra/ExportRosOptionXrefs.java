// Ghidra headless post-script: export incoming references to ROS option globals only.
// Usage: -postScript ExportRosOptionXrefs.java <output-tsv>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;

public class ExportRosOptionXrefs extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) {
            printerr("Missing output TSV path");
            return;
        }
        String programName = currentProgram.getName();
        if (!programName.contains("e161")) {
            throw new Exception("No independently verified ROS option-global addresses for " + programName);
        }
        String[] targets = {"047b0048", "047b0050", "047b0060", "0479c3c8", "0479c3d0", "03f763b0"};
        File output = new File(args[0]);
        File functionOutput = new File(output.getParentFile(), "option-xref-functions.c");
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        java.util.Set<String> emitted = new java.util.LinkedHashSet<>();
        File parent = output.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new Exception("Cannot create output directory: " + parent);
        }
        Function registryConsumer = currentProgram.getFunctionManager().getFunctionAt(toAddr("02926054"));
        if (registryConsumer != null) {
            DecompileResults result = decompiler.decompileFunction(registryConsumer, 90, monitor);
            try (BufferedWriter functionWriter = new BufferedWriter(new FileWriter(functionOutput, StandardCharsets.UTF_8))) {
                functionWriter.write("/* Direct decompilation at 0x02926054: " + registryConsumer.getName() + " */\\n");
                if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    functionWriter.write(result.getDecompiledFunction().getC());
                    functionWriter.write("\\n");
                    println("DECOMPILE_OK 02926054 " + registryConsumer.getName());
                } else {
                    functionWriter.write("/* DECOMPILE_FAILED: " + (result == null ? "null_result" : result.getErrorMessage()) + " */\\n");
                    println("DECOMPILE_FAILED 02926054");
                }
            }
        }
        try (BufferedWriter writer
            writer.write("program\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
            try (BufferedWriter functionWriter = new BufferedWriter(new FileWriter(functionOutput, StandardCharsets.UTF_8))) {
            functionWriter.write("/* Targeted decompilation of functions referencing ROS option globals. */\n");
            for (String value : targets) {
                Address target;
                try {
                    target = toAddr(value);
                } catch (Exception ex) {
                    println("XREF_TARGET_UNRESOLVED " + programName + " " + value);
                    continue;
                }
                ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                int count = 0;
                while (refs.hasNext() && !monitor.isCancelled()) {
                    Reference ref = refs.next();
                    Address from = ref.getFromAddress();
                    Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                    String ownerName = owner == null ? "<no_function>" : owner.getName();
                    writer.write(programName + "\t" + target + "\t" + from + "\t" +
                        ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                        ref.getReferenceType().getName() + "\n");
                    count++;
                    boolean parserFunction = "03f763b0".equals(value) && owner != null &&
                        "02926054".equals(owner.getEntryPoint().toString());
                    boolean optionValueReader = ("047b0050".equals(value) || "0479c3d0".equals(value)) &&
                        owner != null;
                    if ((parserFunction || optionValueReader) &&
                        emitted.add(owner.getEntryPoint().toString())) {
                        println("DECOMPILE_TARGET " + owner.getEntryPoint() + " " + owner.getName());
                        DecompileResults result = decompiler.decompileFunction(owner, 60, monitor);
                        if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                            functionWriter.write("\n/* " + owner.getEntryPoint() + " " + owner.getName() + " */\n");
                            functionWriter.write(result.getDecompiledFunction().getC());
                            functionWriter.write("\n");
                            println("DECOMPILE_OK " + owner.getEntryPoint());
                        } else {
                            println("DECOMPILE_FAILED " + owner.getEntryPoint() + " " +
                                (result == null ? "null_result" : result.getErrorMessage()));
                        }
                    }
                }
                println("XREF_TARGET " + programName + " " + target + " references=" + count);
            }
            }
        }
    }
}
