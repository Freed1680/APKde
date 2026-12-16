// Discover V2 ROS option descriptors from their string data, without assuming e161 globals relocate by a fixed delta.
// Usage: -postScript ExportRosOptionXrefsE173.java <output-tsv>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.data.DataType;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashSet;
import java.util.Set;

public class ExportRosOptionXrefsE173 extends GhidraScript {
    private BufferedWriter writer;
    private BufferedWriter functionWriter;
    private DecompInterface decompiler;
    private Set<String> emitted = new LinkedHashSet<>();

    private void emit(String kind, Address target, Reference ref) throws Exception {
        Address from = ref.getFromAddress();
        Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
        String ownerName = owner == null ? "<no_function>" : owner.getName();
        writer.write(kind + "\t" + target + "\t" + from + "\t" +
            ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
            ref.getReferenceType().getName() + "\n");
        boolean runtimeConsumer = kind.startsWith("VALUE_SLOT_") || kind.equals("LIST_HEAD_CONSUMER") ||
            kind.equals("VERIFIED_GLOBAL_047e5450") || kind.equals("VERIFIED_GLOBAL_047d17d0") ||
            kind.equals("VERIFIED_GLOBAL_03fa5ab0");
        boolean initializer = owner != null &&
            (owner.getName().startsWith("_INIT_") || owner.getName().startsWith("_GLOBAL__sub_I"));
        if (runtimeConsumer && owner != null && !initializer &&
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

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output TSV path");
        if (!currentProgram.getName().contains("e173")) {
            throw new Exception("This dynamic descriptor scan is intended for e173 only");
        }
        File output = new File(args[0]);
        File parent = output.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new Exception("Cannot create output directory: " + parent);
        }
        File functionOutput = new File(parent, "option-xref-functions.c");
        decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (BufferedWriter out = new BufferedWriter(new FileWriter(output, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(functionOutput, StandardCharsets.UTF_8))) {
            writer = out;
            functionWriter = funcs;
            writer.write("kind\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
            functionWriter.write("/* Dynamic e173 ROS option descriptor and consumer decompilation. */\n");
            DataIterator dataIterator = currentProgram.getListing().getDefinedData(true);
            int stringsFound = 0;
            while (dataIterator.hasNext() && !monitor.isCancelled()) {
                Data data = dataIterator.next();
                Object value = data.getValue();
                if (value == null) continue;
                String text = value.toString();
                if (!"rosHost".equals(text) && !"rlrosdomainenv".equals(text)) continue;
                stringsFound++;
                Address stringAddress = data.getAddress();
                println("ROS_OPTION_STRING " + text + " at " + stringAddress);
                ReferenceIterator stringRefs = currentProgram.getReferenceManager().getReferencesTo(stringAddress);
                while (stringRefs.hasNext() && !monitor.isCancelled()) {
                    Reference stringRef = stringRefs.next();
                    Address node = stringRef.getFromAddress();
                    emit("NAME_POINTER_" + text, stringAddress, stringRef);
                    Address valueSlot = node.add(8);
                    ReferenceIterator valueRefs = currentProgram.getReferenceManager().getReferencesTo(valueSlot);
                    while (valueRefs.hasNext() && !monitor.isCancelled()) {
                        emit("VALUE_SLOT_" + text, valueSlot, valueRefs.next());
                    }
                    ReferenceIterator nodeRefs = currentProgram.getReferenceManager().getReferencesTo(node);
                    while (nodeRefs.hasNext() && !monitor.isCancelled()) {
                        Reference nodeRef = nodeRefs.next();
                        emit("NODE_POINTER_" + text, node, nodeRef);
                        Address instruction = nodeRef.getFromAddress();
                        Reference[] outgoing = currentProgram.getReferenceManager().getReferencesFrom(instruction);
                        for (Reference other : outgoing) {
                            if (other.getReferenceType().getName().equals("WRITE")) {
                                Address candidateHead = other.getToAddress();
                                emit("POSSIBLE_LIST_HEAD", candidateHead, other);
                                ReferenceIterator headRefs = currentProgram.getReferenceManager().getReferencesTo(candidateHead);
                                while (headRefs.hasNext() && !monitor.isCancelled()) {
                                    emit("LIST_HEAD_CONSUMER", candidateHead, headRefs.next());
                                }
                            }
                        }
                    }
                }
            }
            println("ROS_OPTION_STRINGS_FOUND " + stringsFound);
            if (stringsFound != 2) throw new Exception("Expected both e173 ROS option strings; found " + stringsFound);

            // Exact e173 globals recovered from _INIT_126 pseudocode, not a relocated e161 offset.
            String[] targets = {
                "047e5448", "047e5450", "047e5460",
                "047d17c8", "047d17d0", "047d17e0",
                "03fa5ab0"
            };
            for (String value : targets) {
                Address target = toAddr(value);
                ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                int count = 0;
                while (refs.hasNext() && !monitor.isCancelled()) {
                    Reference ref = refs.next();
                    emit("VERIFIED_GLOBAL_" + value, target, ref);
                    count++;
                }
                println("XREF_TARGET e173.bin " + target + " references=" + count);
            }
        }
    }
}
