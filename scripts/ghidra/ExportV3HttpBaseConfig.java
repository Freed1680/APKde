// Targeted direct decompilation of V3 RAGE HTTP base request configuration and its callsites.
// Usage: -postScript ExportV3HttpBaseConfig.java <output-directory>
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

public class ExportV3HttpBaseConfig extends GhidraScript {
    private DecompInterface decompiler;
    private BufferedWriter pseudocode;
    private BufferedWriter refsOut;
    private BufferedWriter insnsOut;
    private Map<String, Function> owners = new LinkedHashMap<>();
    private Map<String, Boolean> done = new LinkedHashMap<>();

    private String clean(String s) {
        return s.replace("\t", " ").replace("\r", " ").replace("\n", " ");
    }

    private Function resolve(String text) throws Exception {
        Address address = toAddr(text);
        Function f = currentProgram.getFunctionManager().getFunctionAt(address);
        if (f == null) f = currentProgram.getFunctionManager().getFunctionContaining(address);
        return f;
    }

    private void decompile(Function f, String reason) throws Exception {
        if (f == null) return;
        String entry = f.getEntryPoint().toString();
        if (done.containsKey(entry)) return;
        done.put(entry, Boolean.TRUE);
        DecompileResults result = decompiler.decompileFunction(f, 60, monitor);
        if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
            pseudocode.write("\n/* " + reason + " " + entry + " " + clean(f.getName()) + " */\n");
            pseudocode.write(result.getDecompiledFunction().getC());
            pseudocode.write("\n");
            println("V3_HTTP_CONFIG_DECOMPILE_OK " + entry + " " + f.getName());
        } else {
            String error = result == null ? "null" : result.getErrorMessage();
            pseudocode.write("\n/* DECOMPILE_FAILED " + reason + " " + entry + " " + clean(f.getName()) + " " + clean(error) + " */\n");
            println("V3_HTTP_CONFIG_DECOMPILE_FAILED " + entry + " " + clean(error));
        }
    }

    private void instructionWindow(Address center, String label) throws Exception {
        Address start = center.subtract(0x40);
        Address end = center.add(0x40);
        InstructionIterator it = currentProgram.getListing().getInstructions(start, true);
        int count = 0;
        while (it.hasNext() && !monitor.isCancelled()) {
            Instruction ins = it.next();
            Address a = ins.getAddress();
            if (a.compareTo(end) > 0) break;
            insnsOut.write(currentProgram.getName() + "\t" + label + "\t" + a + "\t" +
                ins.toString().replace("\t", " ").replace("\n", " ") + "\n");
            count++;
        }
        println("V3_HTTP_CONFIG_INSN_WINDOW " + label + " center=" + center + " count=" + count);
    }

    private void refsTo(String targetText, String label) throws Exception {
        Address target = toAddr(targetText);
        ReferenceIterator it = currentProgram.getReferenceManager().getReferencesTo(target);
        int count = 0;
        while (it.hasNext() && !monitor.isCancelled()) {
            Reference ref = it.next();
            Address from = ref.getFromAddress();
            Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
            String entry = owner == null ? "<no_function>" : owner.getEntryPoint().toString();
            String name = owner == null ? "<no_function>" : owner.getName();
            refsOut.write(currentProgram.getName() + "\t" + label + "\t" + target + "\t" +
                from + "\t" + entry + "\t" + clean(name) + "\t" +
                ref.getReferenceType().getName() + "\n");
            count++;
            instructionWindow(from, label + "_REF");
            if (owner != null) owners.put(owner.getEntryPoint().toString(), owner);
        }
        println("V3_HTTP_CONFIG_XREFS " + label + " target=" + target + " count=" + count);
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output directory");
        File out = new File(args[0]);
        if (!out.exists() && !out.mkdirs()) throw new Exception("Cannot create " + out);
        decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (BufferedWriter p = new BufferedWriter(new FileWriter(new File(out, "http-base-config-functions.c"), StandardCharsets.UTF_8));
             BufferedWriter r = new BufferedWriter(new FileWriter(new File(out, "http-base-config-xrefs.tsv"), StandardCharsets.UTF_8));
             BufferedWriter i = new BufferedWriter(new FileWriter(new File(out, "http-base-config-instructions.tsv"), StandardCharsets.UTF_8))) {
            pseudocode = p;
            refsOut = r;
            insnsOut = i;
            refsOut.write("program\ttarget_label\ttarget\tref_from\tfunction_entry\tfunction_name\tref_type\n");
            insnsOut.write("program\tlabel\taddress\tinstruction\n");
            pseudocode.write("/* Targeted Ghidra pseudocode for V3 HTTP base configuration. */\n");

            String[] direct = {
                "02e8d414", // rlHttpTask::Configure(&config)
                "02788494", // GameTransactionBaseHttpTask common configure
                "0277decc", // NULLGameTransactionHttpTask callsite
                "02794394", // NULL GameTransaction header helper
                "02789ed0", // second application/text helper
                "027ae83c", // GetCatalog task configuration
                "02795128", // GameTransactionHttpTask configure wrapper
                "0279540c", // GetBalance task configure wrapper
                "02794b14", // related task configure wrapper
                "027898e0", // transaction task configure wrapper
                "02783c60"  // transaction task configure wrapper
            };
            for (String addr : direct) {
                Function f = resolve(addr);
                if (f == null) {
                    println("V3_HTTP_CONFIG_DIRECT_MISSING " + addr);
                    continue;
                }
                decompile(f, "DIRECT_" + addr);
            }

            refsTo("02e8d414", "HTTP_BASE_CONFIG");
            refsTo("02788494", "GAME_TX_BASE_CONFIG");
            refsTo("02794394", "NULL_GAME_TX_CONTENT_TYPE_HELPER");
            refsTo("02789ed0", "SECOND_CONTENT_TYPE_HELPER");

            for (Map.Entry<String, Function> entry : owners.entrySet()) {
                if (monitor.isCancelled()) break;
                decompile(entry.getValue(), "XREF_OWNER");
            }
            p.flush();
            r.flush();
            i.flush();
            try (BufferedWriter summary = new BufferedWriter(new FileWriter(new File(out, "summary.txt"), StandardCharsets.UTF_8))) {
                summary.write("program=" + currentProgram.getName() + "\n");
                summary.write("direct_targets=" + direct.length + "\n");
                summary.write("unique_xref_owners=" + owners.size() + "\n");
                summary.write("unique_functions_exported=" + done.size() + "\n");
            }
            println("V3_HTTP_BASE_CONFIG_EXPORT_COMPLETE functions=" + done.size() + " xref_owners=" + owners.size());
        } finally {
            decompiler.dispose();
        }
    }
}