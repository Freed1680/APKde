// Targeted xref/decompilation export for the Rockstar RAGE GameTransaction stack in V3 libgta5.so.
// Usage: -postScript ExportV3GameTransactionXrefs.java <output-directory>
// Scans readable, non-executable memory for ASCII strings, resolves incoming xrefs,
// and decompiles only the functions that reference selected HTTP/transaction markers.
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

public class ExportV3GameTransactionXrefs extends GhidraScript {
    private static final String[] NEEDLES = {
        "GameTransactionHttpTask",
        "GameTransactionBaseHttpTask",
        "HeartbeatGameTransactionHttpTask",
        "HeartBeatGameTransactionHttpTask",
        "GetBalanceGameTransactionHttpTask",
        "SessionRestartGameTransactionHttpTask",
        "SessionStartGameTransactionHttpTask",
        "GetCatalogVersionHttpTask",
        "netGameTransactionHostName",
        "netGameTransactionsNoToken",
        "ApplyServiceTokenHeader",
        "Authorization",
        "Content-Length",
        "Transfer-Encoding",
        "GamePlayServices",
        "GameTransactions.asmx",
        "RSACCESS",
        "GSTOKEN",
        "TransactionNonce",
        "RsonWriter",
        "application/text",
        "UpdateData",
        "GetCatalog",
        "SessionStart",
        "SessionRestart",
        "GetBalance"
    };

    private BufferedWriter matchesOut;
    private BufferedWriter xrefsOut;
    private BufferedWriter functionsOut;
    private DecompInterface decompiler;
    private Map<String, Function> owners = new LinkedHashMap<>();
    private Map<String, Integer> counts = new LinkedHashMap<>();

    private String clean(String value) {
        return value.replace("\\t", " ").replace("\\r", " ").replace("\\n", " ");
    }

    private boolean matches(String value) {
        String lower = value.toLowerCase();
        for (String needle : NEEDLES) {
            if (lower.contains(needle.toLowerCase())) return true;
        }
        return false;
    }

    private void recordString(Address address, String value) throws Exception {
        if (value.length() < 5 || !matches(value)) return;
        String safe = clean(value);
        matchesOut.write(currentProgram.getName() + "\\t" + address + "\\t" + safe + "\\n");
        for (String needle : NEEDLES) {
            if (safe.toLowerCase().contains(needle.toLowerCase())) {
                counts.put(needle, counts.getOrDefault(needle, 0) + 1);
            }
        }
        ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(address);
        int count = 0;
        while (refs.hasNext() && !monitor.isCancelled()) {
            Reference ref = refs.next();
            Address from = ref.getFromAddress();
            Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
            String ownerAddress = owner == null ? "<no_function>" : owner.getEntryPoint().toString();
            String ownerName = owner == null ? "<no_function>" : owner.getName();
            xrefsOut.write(currentProgram.getName() + "\\t" + address + "\\t" + safe + "\\t" +
                from + "\\t" + ownerAddress + "\\t" + clean(ownerName) + "\\t" +
                ref.getReferenceType().getName() + "\\n");
            count++;
            if (owner != null) owners.put(owner.getEntryPoint().toString(), owner);
        }
        println("V3_GAME_TX_STRING " + address + " xrefs=" + count + " " + safe);
    }

    private void scanBlock(MemoryBlock block) throws Exception {
        long blockSize = block.getSize();
        if (!block.isInitialized() || !block.isRead() || block.isExecute() ||
            blockSize <= 0 || blockSize > Integer.MAX_VALUE) return;
        byte[] bytes = new byte[(int)blockSize];
        block.getBytes(block.getStart(), bytes);
        StringBuilder value = new StringBuilder();
        Address start = block.getStart();
        for (int i = 0; i < bytes.length; i++) {
            int b = bytes[i] & 0xff;
            if (b >= 0x20 && b <= 0x7e) {
                if (value.length() == 0) start = block.getStart().add(i);
                if (value.length() < 4096) value.append((char)b);
            } else {
                if (value.length() >= 5) recordString(start, value.toString());
                value.setLength(0);
            }
        }
        if (value.length() >= 5) recordString(start, value.toString());
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output directory");
        File outDir = new File(args[0]);
        if (!outDir.exists() && !outDir.mkdirs()) throw new Exception("Cannot create " + outDir);
        File matchesFile = new File(outDir, "matched-strings.tsv");
        File xrefsFile = new File(outDir, "string-xrefs.tsv");
        File functionsFile = new File(outDir, "referencing-functions.c");
        decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (BufferedWriter m = new BufferedWriter(new FileWriter(matchesFile, StandardCharsets.UTF_8));
             BufferedWriter x = new BufferedWriter(new FileWriter(xrefsFile, StandardCharsets.UTF_8));
             BufferedWriter f = new BufferedWriter(new FileWriter(functionsFile, StandardCharsets.UTF_8))) {
            matchesOut = m;
            xrefsOut = x;
            functionsOut = f;
            matchesOut.write("program\\tstring_address\\tstring\\n");
            xrefsOut.write("program\\tstring_address\\tstring\\tref_from\\tfunction_entry\\tfunction_name\\tref_type\\n");
            functionsOut.write("/* Targeted Ghidra decompilation of functions referencing V3 GameTransaction/HTTP marker strings. */\\n");
            MemoryBlock[] blocks = currentProgram.getMemory().getBlocks();
            int scanned = 0;
            for (MemoryBlock block : blocks) {
                if (monitor.isCancelled()) break;
                scanBlock(block);
                scanned++;
            }
            println("V3_GAME_TX_BLOCKS_SCANNED " + scanned + " matching_strings_written; unique_xref_functions=" + owners.size());
            int decompiled = 0;
            int failed = 0;
            for (Map.Entry<String, Function> entry : owners.entrySet()) {
                if (monitor.isCancelled()) break;
                Function function = entry.getValue();
                DecompileResults result = decompiler.decompileFunction(function, 60, monitor);
                if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    functionsOut.write("\\n/* " + function.getEntryPoint() + " " + clean(function.getName()) + " */\\n");
                    functionsOut.write(result.getDecompiledFunction().getC());
                    functionsOut.write("\\n");
                    decompiled++;
                } else {
                    functionsOut.write("\\n/* DECOMPILE_FAILED " + function.getEntryPoint() + " " + clean(function.getName()) + " */\\n");
                    failed++;
                }
                if ((decompiled + failed) % 10 == 0) {
                    functionsOut.flush();
                    xrefsOut.flush();
                    matchesOut.flush();
                }
            }
            functionsOut.flush();
            xrefsOut.flush();
            matchesOut.flush();
            try (BufferedWriter summary = new BufferedWriter(new FileWriter(new File(outDir, "summary.txt"), StandardCharsets.UTF_8))) {
                summary.write("program=" + currentProgram.getName() + "\\n");
                summary.write("memory_blocks_scanned=" + scanned + "\\n");
                summary.write("unique_referencing_functions=" + owners.size() + "\\n");
                summary.write("functions_decompiled=" + decompiled + "\\n");
                summary.write("functions_failed=" + failed + "\\n");
                for (Map.Entry<String, Integer> count : counts.entrySet()) {
                    summary.write("string_match_" + count.getKey().replace(' ', '_') + "=" + count.getValue() + "\\n");
                }
            }
            println("V3_GAME_TX_EXPORT_COMPLETE functions=" + owners.size() + " decompiled=" + decompiled + " failed=" + failed);
        } finally {
            decompiler.dispose();
        }
    }
}
