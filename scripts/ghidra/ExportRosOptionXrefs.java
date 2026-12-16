// Ghidra headless post-script: export incoming references to ROS option globals only.
// Usage: -postScript ExportRosOptionXrefs.java <output-tsv>
import ghidra.app.script.GhidraScript;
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
        boolean isE173 = programName.contains("e173");
        String[] targets = isE173
            ? new String[] {"047b6268", "047b6280", "047a25e8", "03f7c5d0"}
            : new String[] {"047b0048", "047b0060", "0479c3c8", "03f763b0"};
        File output = new File(args[0]);
        File parent = output.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new Exception("Cannot create output directory: " + parent);
        }
        try (BufferedWriter writer = new BufferedWriter(new FileWriter(output, StandardCharsets.UTF_8))) {
            writer.write("program\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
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
                }
                println("XREF_TARGET " + programName + " " + target + " references=" + count);
            }
        }
    }
}
